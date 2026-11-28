"""Pass Action inputs to the CLI without shell interpolation."""
import json
import os
import sys

from prcontrol.cli import main


def run():
    try:
        extra = json.loads(os.environ.get("PR_CONTROL_ARGS_JSON", "[]"))
        if not isinstance(extra, list) or not all(isinstance(a, str) for a in extra):
            raise ValueError("args-json must be an array of strings")
        base = os.environ["PR_CONTROL_BASE"]
        head = os.environ["PR_CONTROL_HEAD"]
        if not base or not head:
            raise ValueError("base and head are required")
    except (ValueError, KeyError) as exc:
        print("pr-control action: " + str(exc), file=sys.stderr)
        return 1
    return main([
        os.environ.get("PR_CONTROL_REPOSITORY", "."),
        "--base=" + base,
        "--head=" + head,
        *extra,
    ])


if __name__ == "__main__":
    sys.exit(run())
