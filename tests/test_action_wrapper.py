"""Input handling for the composite Action's Python entry point."""
import importlib.util
from pathlib import Path

import pytest


@pytest.fixture
def wrapper(monkeypatch):
    path = Path(__file__).parents[1] / "action" / "run.py"
    spec = importlib.util.spec_from_file_location("action_run", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("PR_CONTROL_BASE", "base")
    monkeypatch.setenv("PR_CONTROL_HEAD", "head")
    return module


def test_literal_arguments_and_exit_code(wrapper, monkeypatch):
    calls = []
    monkeypatch.setenv("PR_CONTROL_REPOSITORY", "repo with spaces")
    monkeypatch.setenv("PR_CONTROL_BASE", "$(touch unwanted)")
    monkeypatch.setenv("PR_CONTROL_ARGS_JSON", '["--targets", "tests/test a.py", "--fail-on", "no-control"]')
    def main(args):
        calls.append(args)
        return 2
    monkeypatch.setattr(wrapper, "main", main)
    assert wrapper.run() == 2
    assert calls == [["repo with spaces", "--base=$(touch unwanted)", "--head=head", "--targets", "tests/test a.py", "--fail-on", "no-control"]]


@pytest.mark.parametrize("value", ["{", "{}", '"text"', "[1]", "null"])
def test_invalid_json_input(wrapper, monkeypatch, value):
    monkeypatch.setenv("PR_CONTROL_ARGS_JSON", value)
    monkeypatch.setattr(wrapper, "main", lambda args: pytest.fail("CLI must not run"))
    assert wrapper.run() == 1


def test_required_ref(wrapper, monkeypatch):
    monkeypatch.setenv("PR_CONTROL_BASE", "")
    monkeypatch.setattr(wrapper, "main", lambda args: pytest.fail("CLI must not run"))
    assert wrapper.run() == 1
