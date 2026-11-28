# pr-control

A negative control for pull requests.

Code review answers "does this change look right?" pr-control answers a
stricter question: **do the PR's own tests fail on base and pass on head?** It
runs the head ref's tests twice - once against the base ref's code, once
against the head ref's code - and reports the observed outcome transition.

## Why

A fix PR usually adds a test that passes on the PR branch. That alone proves
nothing: a test that also passes on the base ref is toothless as evidence of a
fix. The evidence is the *difference*: fails on base, passes on head. Doing
that by hand for every PR is tedious, so reviews skip it and useful evidence is missed.

Historical fail-before/pass-after testing is an existing technique, not an
invention of this project. Related tools include:

- [mustfail](https://github.com/greenlitbooks/mustfail), which keeps tests and
  reverts changed source in a worktree, runs positive and negative controls,
  and heuristically distinguishes load failures from other detections. It
  supports arbitrary check commands and file-level localization.
- [pytest-fixed-by](https://ruachtov.ai/blog/fixed-by.html), whose published
  protocol links individual tests to fix commits and replays today's tests
  against pre-fix and post-fix source.
- [verify-regression-tests](https://github.com/aiopshwang/verify-regression-tests),
  an agent skill for checking that a frozen test fails at the intended defect
  witness, rather than an unrelated gate or exception.
- [greenproof](https://github.com/zxyasfas/greenproof), which checks original
  test snapshots against changed code to investigate test-dependent greens.
- [pytest-drift](https://pypi.org/project/pytest-drift/), which compares values
  returned by tests across branches rather than ordinary assertion outcomes.

pr-control's scope is a Python/pytest command that runs head tests against both
source refs, records per-node transitions and bounded failure evidence, checks
observed local import origins, and flags incomplete or incomparable suites.
These are implementation choices, not a claim that this combination is unique.
A failure-to-pass transition still needs inspection of the intended behavior.
The comparisons above were checked against the projects' own descriptions on
2026-10-31; they are not a benchmark or an independent audit of those tools.

## Install

```bash
pip install .
```

## Usage

```bash
cd /path/to/clone
pr-control . --base <base-sha> --head <head-sha>
```

With no `--targets`, pr-control runs Python test paths added, modified or renamed by the PR
(the head destinations from `git diff --name-only -z --diff-filter=AMR base...head`).
NUL-delimited discovery preserves literal Unicode, whitespace and newline names;
deleted tests and `conftest.py` are not automatic targets. A rename is test
selection, not proof that the test binds to the fix. To check a fixed suite instead:

```bash
pr-control . --base main --head feature --targets tests/test_utils.py
```

Both refs run the **head version** of the tests; only the code under test
changes. The base run is the negative control: the package resolves from a
worktree of the base ref (via `PYTHONPATH`, cwd, and pytest's
`--import-mode=importlib`, which stops pytest from prepending the head tree to
`sys.path`). No project dependencies are installed by the verification command; refs run in
temporary `git worktree`s that are removed afterwards.

Subprocess stdout and stderr are drained through pipes with bounded diagnostic
buffers. Only the last 16 KiB of each stream is retained (existing error messages
show a shorter suffix). Completion includes pipe EOF, so ordinary child processes
that inherit output remain inside the timeout and process-group cleanup. This
limits parent stream memory, not report size or tested-process memory. Detached
processes can escape cleanup; this is not a sandbox.

### Shared test helpers without head-source precedence

Some suites import `helpers`, `conftest`, or sibling test modules directly.
Pytest's default `importlib` mode does not add their directory to the import
path. If collection fails for that reason, opt into explicit head test support:

```bash
pr-control . --base BASE --head HEAD --targets tests/test_utils.py \
  --test-support tests --test-support tests/shared
```

Each directory is resolved inside the detached head worktree and appended
**after** the selected ref's root and `src` paths. This makes shared head test
helpers available without placing them before base source. Missing directories
and paths or symlinks escaping head are errors. There is no automatic retry or
switch to `prepend`; default behavior is unchanged. JSON and Markdown record
these directories so the comparison can be reproduced.

This only changes import search paths. Head helpers still execute head code;
they are not sandboxed or treated as base source. If a head helper path provides
a package absent on base, the observed wrong-worktree import still makes the
comparison inconclusive. `--import-mode prepend` can still shadow source, and
observed shadowing is rejected. Dynamically rewritten paths and subprocess-only
imports remain outside the provenance guarantee. In particular, pr-control's
own subprocess-driven tests can run with `--test-support tests`, but their
outcome transitions stay `transition_unverified_source` rather than being
upgraded to `fix_confirmed`.

### Failure and skip precedence

A test-call assertion failure remains a failure when teardown also skips.
Setup/teardown errors still take precedence, and a passing call with a skip
still reports a skip. Runtime skip evidence is retained separately even when
a call failure wins the aggregate outcome, so `--require-no-skips` still fails
that run. A failed-to-passed transition with a recorded runtime skip is
`transition_with_skips`, never `fix_confirmed`, so `--fail-on no-control` still
rejects it. This prevents a teardown skip from hiding a new assertion failure
from `--fail-on regression`; it does not prove that an assertion caused a fix.

## Tests inside the source package

Some projects put tests and fixtures under the importable source package, such
as `src/calc/tests`. Pytest may import the head package while collecting those
tests even when the selected code is base. The default mode keeps rejecting
those mismatched imports; changing `--import-mode` does not always fix them.

For trusted repositories, an explicit alternative copies the selected head
test files into each disposable selected-code worktree before running pytest:

```bash
pr-control ./repo --base BASE --head HEAD --overlay-tests \
  --targets src/calc/tests/test_value.py::test_value \
  --json-out result.json --md-out result.md
```

This mode requires explicit Python test-file paths, not directory targets.
Without `--targets`, the usual changed-test-file discovery supplies those paths.
Only selected test files are copied. If an ancestor `conftest.py` differs between
refs, the command rejects it unless you name that fixture explicitly:

```bash
pr-control ./repo --base BASE --head HEAD --overlay-tests \
  --overlay-fixture src/calc/conftest.py \
  --targets src/calc/tests/test_value.py
```

There is no automatic fixture or helper copying. Production package
`__init__.py` files and other source modules stay on their selected refs. Test
package initializers and helpers must already exist where the tests need them;
missing imports fail closed rather than falling back to head source.

Candidate pytest config files (`pytest.toml`, `.pytest.toml`, `pytest.ini`,
`.pytest.ini`, `pyproject.toml`, `tox.ini`, `setup.cfg`) along the selected tests' ancestor paths must have
identical bytes or be absent on both refs. Symlink paths, paths escaping the
worktrees, differing implicit fixtures, and changed files detected before the
write are errors. `--test-support` cannot be combined with this mode.

JSON and Markdown identify the overlay and retain SHA256 hashes of every copied
head file and the selected tree's previous bytes (or `null` when absent).
JSON also records checked config/fixture hashes. The baseline is explicitly a
selected-code tree with head tests/approved fixtures overlaid, not an untouched
checkout. Import-origin verification is unchanged and still rejects observed
production imports from another worktree. An explicit fixture can change test
behavior; its manifest is evidence to inspect, not proof that production changes
caused a result. Repeated runs share the overlaid worktree without resetting
files between attempts, as in the default mode.

The copy process checks trusted local worktrees, not concurrent hostile edits;
it is not an atomic filesystem transaction or a sandbox. A failed write aborts
and discards the disposable worktrees. Tests still have ordinary process access
and can alter paths or falsify reports. Per-ref dependencies and external pytest
configuration are not managed.

## Parallel pytest suites with xdist

If the environment has `pytest-xdist`, existing `PYTEST_ADDOPTS` such as
`-n 2 --dist load` can run the selected head tests in workers on both refs.
The controller writes the final report; workers return their observed local
import paths instead of racing to overwrite the shared JSON report. Worker
collection is counted once, not once per worker. The same completeness,
assertion classification and wrong-worktree checks still apply.

The executed CPU coverage includes one/two workers, `load`, `loadscope`,
`loadfile` and `worksteal` scheduling, duplicate node IDs, early stop, worker
crash, collection mismatch and missing worker evidence. A crashed or incomplete
worker run fails closed. Tests that import no local source still produce
`transition_unverified_source`, never `fix_confirmed`. xdist is optional and
is not installed by pr-control. Remote workers, subprocess-only imports,
custom schedulers and plugins that rewrite reports remain outside this
coverage. This is not a sandbox or tamper-proof worker attestation.

## Verdicts

Per changed test:

| verdict | base | head | meaning |
| --- | --- | --- | --- |
| `fix_confirmed` | failed | passed | evidence the test binds to the change *in this environment*: it fails on base and passes on head. Not proof the fix is correct in general |
| `passes_both` | passed | passed | toothless as a fix control (fine as coverage) |
| `regression_introduced` | passed | failed | the PR breaks it |
| `fails_both` | failed | failed | fix incomplete, or the test is broken |
| `inconclusive` | varies | varies | collection, dependency or import-provenance check failed |
| `unrunnable` | error | varies | setup/teardown failed; not evidence of a fix |
| `transition_unverified_source` | failed | passed | outcome changed, but local-package source origin was not observed |
| `missing_on_head` | - | - | test collected on base but not head |

Plus a same-suite diff: failures that appeared on head, and failures that
disappeared. Malformed or incompatible probe report shapes fail closed as incomplete runs
before outcomes or import paths are used. Repeated decoded JSON member names
at any object depth (even equal values) and excessively nested unreadable JSON
are rejected before shape checks. Required report fields, phase/status values, absolute import paths, and consumed optional evidence fields are
checked. Finished tests must have outcome records; outcomes must belong to
the collected suite. A successful session must have exactly the finished test
identities, and optional per-test source and failure detail keys must refer to
recorded outcomes. Nonzero exits may retain unfinished partial phase records
so worker-crash and interruption diagnostics remain available. Unknown extra
fields remain compatible. These checks cover readability and consistency, not
authenticity: tests and plugins can still fabricate a well-shaped report.

A nonzero pytest session exit without recorded failures, or a zero exit despite recorded failures, is incomplete. An incomplete run, execution error or different collected test set is labeled
and exits 1 even with `--fail-on never`. Same-suite completeness requires every selected test to finish in each run,
and both runs to produce the same test IDs with the same occurrence counts,
without execution errors. A collection hook that repeats a test on just one
ref makes the comparison inconclusive, even when both runs finish cleanly.
JSON and Markdown reports list the differing per-node occurrence counts. Matching early
stops from `-x` or `--maxfail` are incomplete even when their observed node sets match. Per-test rows still
show observed transitions; a complete suite is required for a successful exit.

## Output

Markdown to stdout by default; `--json-out report.json` and
`--md-out report.md` write files. Every report carries the environment
fingerprint (python/pytest/platform) and the exact refs. Failed tests include
phase, classification and a bounded traceback for manual interpretation.
Markdown wraps traceback and incomplete-run diagnostics in adaptive fences longer
than their literal backtick runs. Diagnostic text is preserved rather than
rewritten, and embedded fences cannot become report headings. This is report
formatting, not a sandbox or validation of diagnostic contents.
Non-text bytes written by tests to stdout/stderr are decoded with replacement
characters for diagnostics. They cannot change the structured pytest verdict;
a missing report or timeout remains incomplete.
Reports can contain absolute paths and exception text from the tested project;
review and redact them before sharing. Do not run tests with secrets in scope.

Exit codes: `0` ran clean, `1` input/environment error (same commit, missing
ref, nothing to run), `2` with `--fail-on regression` (new failures on head)
or `--fail-on no-control` (no test shows `fix_confirmed`).

## Requirements

- Python >= 3.9, pytest (run pr-control with the interpreter whose
  environment can run the repo's tests)
- git with worktree support

## Security

**Running a PR's tests executes that PR's code on your machine.** Untrusted
test code can read files, make network calls, or try to escape - pr-control
does not sandbox anything. Run it in a disposable VM or container with no
tokens, credentials, SSH keys, or secrets, and never on a CI runner that
holds privileged credentials.

## Strict XPASS is not a negative control

A pytest strict XPASS means the test body passed but an obsolete expected-failure
mark made its report fail. pr-control classifies call-phase failures without an
underlying exception as execution errors, not `fix_confirmed` or
`regression_introduced`. The suite is incomplete and the CLI exits 1. An inactive
xfail mark still allows a genuine assertion failure to serve as a control.
Ordinary expected failures remain skipped, not proof of a fix.

For dependency-complete CI, add `--require-no-skips` to reject any selected
test skipped on either ref, including collection-time `pytest.importorskip`
and module-level skips. This returns 1 even if another test supplies a valid
negative control; it is independent of `--fail-on`. Reports are still written,
and include collection skips and the enabled policy. Without the flag, skips
remain permitted and reported. The flag also rejects expected-failure skips,
so use it only when the selected suite is expected to run without skips.
With xdist, worker collection skips are aggregated once in the controller.


## unittest lifecycle failures

Assertions from standard `unittest` setup, teardown or cleanup are execution
errors, not fix evidence, even when pytest reports them in its call phase.
The same rule covers `IsolatedAsyncioTestCase` lifecycle methods. Test-body
assertions still count as ordinary negative controls. Classification uses the
standard unittest lifecycle traceback frames; custom runners that remove or
rewrite tracebacks can hide this distinction. Always inspect failure evidence.

## Limitations

- Python/pytest only.
- Both runs share one interpreter environment (the one you invoke pr-control
  with); only the repository source differs between refs. If base and head
  need different dependency versions, the mismatch shows up in the outcomes
  as-is - pr-control reports it (per-ref `collection_errors` and
  `inconclusive` verdicts) rather than hiding it, but it does not
  manage environments.
- Isolation is limited to the source tree: temporary git worktrees mean your
  checkout source files are not edited. Git worktree metadata is temporarily
  changed. Worktrees do not contain test side effects - see Security.
- The default importlib mode avoids common path-shadowing mistakes. The
  report records loaded local-package file paths and rejects observed
  imports from the wrong worktree. This is diagnostic evidence, not
  tamper-proof attestation: tests can change paths or falsify reports.
  Native extensions, editable installs, namespace packages and custom import
  hooks may need manual inspection. A failure-to-pass transition without
  observed local-package imports in the session is `transition_unverified_source`, never
  `fix_confirmed`.
- Environment-dependent failures (GPUs, network, optional deps) show up as
  they are; pr-control reports outcomes, it does not judge them.
- On pytest versions emitting separate subtest reports, failed subtests sharing a parent nodeid are conservatively execution errors;
  a later parent pass cannot erase them. Detailed subtest attribution is not
  supported.
- Unexpected call exceptions (including unittest setup errors) are classified
  as execution errors, not assertion failures. This is conservative: a real
  regression that raises an unexpected exception needs manual investigation.
  Explicit `pytest.fail()` and missing `pytest.raises(...)` failures count as
  assertion evidence alongside `AssertionError`. This classifies the failure,
  not its cause; the bounded traceback still needs manual inspection.
  An AssertionError inside unittest setup cannot be separated from its test
  body by this diagnostic; inspect the failure before drawing conclusions.
- Default source verification is session-wide: one test can import local source
  while another only reads files. It does not prove each test executed that
  source. Use the optional per-test call evidence below for a narrower gate.
- `fix_confirmed` is an outcome transition in one environment, not a global
  verdict on the PR.

## License

MIT. Built with AI assistance. Tests cover documented scenarios, not all possible environments.

Duplicate test IDs are aggregated conservatively by worst phase outcome. Equal
occurrence counts make the selected suite comparable; they do not attribute
a separate result to each duplicate occurrence.

## Repeat stability checks

```bash
pr-control . --base BASE --head HEAD --repeats 3 --fail-on no-control \
  --require-no-skips --json-out evidence.json --md-out evidence.md
```

`--repeats N` (1-20, default 1) runs each ref's selected head tests in N fresh
pytest subprocesses. Every attempt must be complete. Observed changes in test
outcomes, collection occurrence counts, skip sets or source-verification status make all
verdicts inconclusive and exit 1, even with `--fail-on never`. A stable
fail-on-base/pass-on-head transition still needs manual failure inspection;
repetition does not prove the source change caused it or detect every flake.

Attempts share their ref's worktree; files written by tests are not reset.
This can reveal state-sensitive tests, but is not hermetic repeated execution.
The worst-case pytest budget is `2 * N * --timeout`, plus process/reporting
work. Each attempt has its own timeout. Dependencies are not installed.
JSON retains each attempt's outcomes, counts, imports, skips, exit status,
collection errors and bounded failure evidence. The top-level run uses the
first attempt's outcomes for compatibility, and rejects instability rather
than averaging or voting. Markdown lists each attempt's outcomes. Skip policy
aggregates all attempts, including collection and runtime skips seen only
later. Repeated success is selected-test evidence, not a reliability guarantee.

## Optional base-failure witness policy

A failed-to-passed transition can come from the wrong assertion. To require a
specific diagnostic on named control tests, supply a JSON object whose keys are
exact pytest node IDs and values are nonempty literal exception-message fragments:

```json
{"tests/test_calc.py::test_add": "addition must preserve both operands"}
```

```bash
pr-control . --base BASE --head HEAD --targets tests/test_calc.py \
  --base-failure-witness witnesses.json --fail-on no-control
```

Every named test must have a `fix_confirmed` transition, and every collected
occurrence in every base attempt must contain the literal fragment in its call
assertion exception message. Explicit `pytest.fail` messages are supported.
Only the first 8,000 characters of each exception message are retained; a
fragment outside that bound cannot match. Regex syntax has no special meaning. Matching a test's source line, comment or
traceback context alone is insufficient. Missing/unselected nodes, skipped tests,
execution errors, missing message evidence and any mismatched attempt fail the
policy with exit 1, including with `--fail-on never`. JSON and Markdown retain the
expectations, match results and reasons. Invalid or duplicate-key policy files
fail before creating worktrees. No witness policy is applied by default; ordinary
verdicts and `--fail-on` behavior are unchanged.

This gates on observed diagnostic text, not on causality or a security guarantee.
Pytest assertion rewriting can include observed values in an exception message;
choose a distinctive explicit assertion message and inspect the failure evidence.
Tests/plugins can fabricate messages or reports. Repeats still share worktrees and
do not prove absence of flakes. The policy does not interpret expected behavior,
validate a patch, or make untrusted tests safe to execute.

If the controller is interrupted while waiting for pytest, it stops and reaps
that pytest process before propagating the interruption and removing worktrees.
On POSIX this uses the same process-group cleanup as a timeout. This covers
ordinary children that stay in the group, not detached or hostile processes;
Windows cleanup still only stops the direct pytest process.

On POSIX, output capture joins pipe readers before waiting for and reaping the
child. An exited child stays unreaped while pipe readers finish. This keeps its process-group
identity owned until exception cleanup can no longer need to signal it. Cleanup
does not signal a group after the subprocess has already been reaped. This is
ordinary child cleanup, not protection against another thread reaping the child,
a custom SIGCHLD handler, detached processes, or hostile test code.

## Optional deselection policy

Pytest `-k`, `-m` and selection plugins can exclude collected tests while a
remaining control still shows a failed-to-passed transition. Reported deselected
node IDs are now retained separately from skips in JSON and Markdown, including
each repeat attempt and xdist worker evidence. Add `--require-no-deselections`
to exit 1 when either side reports any deselection, even with `--fail-on never`.
The default still permits filtered suites and compares the tests that ran.
Changes in reported deselection between repeats make the result inconclusive.

This records pytest's `pytest_deselected` hook, not all potential tests in a
repository. An explicit node target, ignored file, collection path exclusion or
plugin that removes items without reporting that hook can exclude tests without
appearing here. It is not proof of whole-project coverage, nor a way to make
untrusted tests safe. `--require-no-skips` remains a separate policy.

Overlay context checks include native `pytest.toml` and `.pytest.toml` files,
including empty files, at the repository root and selected-test ancestors.
These files have higher configuration priority in pytest9. A different file
on either ref is rejected before tests are copied, rather than allowing a
configuration-only difference to look like a source fix. The same conservative
byte comparison applies even when an older pytest version would ignore them.

## Optional per-test Python call evidence

The default import-origin check is session-wide. A sibling test's import can
therefore accompany a fail-to-pass transition that only reads a changed file.
For trusted Python repositories, opt into a narrower additional gate:

```sh
pr-control . --base BASE --head HEAD --per-test-source --fail-on no-control
```

This profiles Python calls during each test's **call phase** and records paths
whose module names match a detected local package/module. A transition becomes
`fix_confirmed` only if both refs have ordinary session import verification
and that test called at least one observed local production Python frame.
Selected test files, conventional test directories/files, conftest, and
pseudo-filenames such as `<string>` are excluded. Calls made only by pytest
fixture setup/teardown do not count. `unittest.TestCase.setUp` and `tearDown`
execute inside pytest's call phase and DO count, including when the test body
itself makes no production call. This gate does not distinguish those unittest
lifecycle calls from test-body calls. Existing outcome categories
and the default behavior are unchanged. No source evidence means
`transition_unverified_source`, not a failed test or a claim the test is useless.

JSON records per-node paths under `runs[ref].test_source` and each repeated
attempt. Duplicate occurrences all need evidence; an unobserved occurrence
cannot borrow an earlier occurrence's calls. Repeats must retain matching path
evidence. xdist sends call observations with test reports, not shared files.
Markdown states when this gate is enabled. Root-level helper packages added
with `--test-support` may also match detected local package names. Calls into
head-only helpers outside the selected code worktree can conservatively abort
the base run as a provenance mismatch; this is not proof of a production bug.

This is deliberately conservative and adds profiling overhead. A constant read
from an already imported module may execute no local function. Native extension
calls, other threads and subprocess-only calls are not observed. An existing
profiler is left alone; a replaced profiler discards the observation. Neither
case can supply confirmation. Module names and filenames are diagnostic data,
not an execution sandbox or tamper-proof proof: tests/plugins can fabricate
reports, and a local call can still be irrelevant to the assertion. Inspect
the failure witness and actual call paths before interpreting causality.

The per-test profiler caches at most 4,096 candidate (code-object identity,
module-name) pairs during a single test call to avoid resolving the same
filename for every repeated function call. Candidate pairs include origins
subsequently excluded from evidence, such as pseudo-filenames and test files.
It retains those code
objects until that call ends, then discards the cache. Beyond the cap, new
frames are still checked without caching, so saturation does not erase source
evidence. This bounds cache entries, not total profiler/report memory, and
profiling overhead still depends on the workload. Cache lookup and setup can
cost time on cold or unique-call workloads; repeated-call improvements are not
a guarantee that every workload becomes faster.

### Optional tracked-worktree integrity policy

`--require-clean-worktrees` snapshots tracked files in both selected source and
head-test worktrees before and after each pytest attempt. Persistent content,
symlink-target, executable-mode, deletion or staged-path changes make the run
incomplete and discard its outcomes/source evidence. Untracked scratch files
are allowed. The baseline is taken after an explicit test overlay, so that
approved setup is not called test-time mutation. JSON and Markdown record the
policy. A snapshot I/O or Git-listing failure also makes the attempt incomplete,
discards outcomes/source evidence, and records a generic error without exception
text or filenames. This does not redact other report fields or pytest output.
Default off preserves experiments that intentionally rewrite fixtures.

Only paths listed in each tree's Git index are guarded. An overlaid head test
or fixture that did not exist in the base index remains untracked on base, so
its base-side copy is **not guarded**. The original tracked head-side file is
checked only when that tree participates in the attempt; with overlay, the
base attempt checks only the base tree. Use the separate explicit-input
policy below to check copied inputs and original head inputs during base, or
ordinary (non-overlay) mode for the tracked original head-test tree.

This is trusted-code before/after checking, not tamper-proof tracing. A change
restored before the final snapshot is invisible; Git index metadata and nested
submodule contents are not fully verified. It adds file hashing proportional
to tracked content on every attempt and is not a sandbox. A reported transition
still needs inspection of its intended defect witness.

### Literal Git filenames

Git path reads now decode raw output with the filesystem codec instead of
text-mode newline translation. On supported filesystems, carriage returns and
CRLF inside a tracked filename stay distinct from LF, so automatic test
discovery and optional tracked-worktree snapshots use the actual path. Earlier
versions preserved LF and Unicode names but could silently rewrite CR/CRLF.
POSIX non-UTF-8 filename bytes also survive the Git discovery/snapshot APIs via
filesystem decoding rather than raising a strict UTF-8 decode error.

This does not promise every downstream pytest, terminal or report consumer can
execute/display arbitrary byte filenames. Real CLI regression checks cover
CR/CRLF test paths and tracked-file integrity; non-UTF-8 checks cover the local
Git discovery/snapshot APIs only. Ordinary ref output and Git error handling
remain text. Filenames are input data, not commands; existing subprocess
argument lists and path checks remain unchanged. This is trusted-code local
testing, not a security sandbox or proof of provenance.


### Pytest retry reports

When pytest-rerunfailures emits a `rerun` report, pr-control retains it as an
execution error and saves its failure detail. A later passing report cannot
erase that retry or establish a clean control. The comparison remains
incomplete, whether retries eventually pass or exhaust their limit. Tests
marked for retries that pass on their first attempt keep their normal outcome.

This prevents retry reports from crashing the probe; it is not general retry
plugin support or a replacement for `--repeats`. In particular, custom plugin
exit statuses such as pytest-rerunfailures' `--fail-on-flaky` exit 7 remain
unsupported and fail closed.


### Explicit overlay-input integrity (opt-in)

Use `--overlay-tests --require-clean-overlays` to check the explicitly copied
Python tests and `--overlay-fixture` inputs, including newly added files that
are not tracked in the base Git index. This is separate from
`--require-clean-worktrees`; use both when both policies matter.

Each base attempt checks both the copied base inputs and their original head
inputs. Each head attempt checks the head inputs. SHA256 contents, regular-file
type and the owner executable bit must remain unchanged. Missing, unreadable
or symlinked inputs fail closed. Other untracked scratch files remain allowed.

After-snapshots also run after timeout cleanup; timeout does not bypass the
input integrity check. Both diagnostics are retained when applicable.

An observed integrity failure discards that attempt's outcomes and source
evidence and stops further attempts on that side. If the base input check
fails, head is not run against potentially changed inputs. JSON and Markdown
remain available with incomplete-suite diagnostics. The requested repeat count
is recorded separately from the actual attempts retained in the report.

This is before/after checking for trusted code, not a sandbox, atomic snapshot,
concurrent-edit guarantee or security attestation. A change restored before
the after-snapshot is invisible. Implicit fixtures, configuration, dependencies
and arbitrary untracked paths are not added to this explicit-input policy.

## GitHub Action

The composite Action is tested on Linux with Python 3.9+ provided by the
caller. macOS has not been runner-tested. Check out the tool at a reviewed commit and use its
local path, or use a pinned commit of this repository. The clone being checked
must already contain both refs; the Action never fetches refs or uses a token.
Install any dependencies of the tested project before this step.

```yaml
permissions:
  contents: read
steps:
  - uses: actions/checkout@v5
    with:
      fetch-depth: 0
      persist-credentials: false
  - uses: actions/setup-python@v6
    with:
      python-version: '3.12'
  # Replace REVIEWED_COMMIT with a full commit SHA you have reviewed.
  - uses: anishpentyala/pr-control@REVIEWED_COMMIT
    with:
      base: ${{ github.event.pull_request.base.sha }}
      head: ${{ github.event.pull_request.head.sha }}
      args-json: '["--fail-on", "no-control", "--json-out", "control.json"]'
```

Inputs are passed as arguments, never shell-evaluated. `args-json` is a JSON
array of CLI arguments; the CLI's exit code is preserved. The Action installs
the tool and its dependencies with pip in a temporary virtual environment.
It makes no API calls and does not post comments or upload reports. The tested
code still runs arbitrary Python with the runner's access, environment and
network: this is not a sandbox. Use only trusted code on disposable runners,
never `pull_request_target` with untrusted head code or a runner holding secrets.
