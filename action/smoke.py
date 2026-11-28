"""Create a local toy repository for the hosted Action smoke test."""
import pathlib
import subprocess

repo = pathlib.Path("action-fixture").resolve()
repo.mkdir()
def git(*args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()
git("init", "-b", "main")
git("config", "user.name", "Action smoke test")
git("config", "user.email", "smoke@example.invalid")
(repo / "calc.py").write_text("def add(a, b):\n    return a - b\n")
git("add", ".")
git("commit", "-m", "base")
git("tag", "base")
(repo / "calc.py").write_text("def add(a, b):\n    return a + b\n")
(repo / "test_calc.py").write_text("from calc import add\ndef test_add():\n    assert add(2, 3) == 5\n")
git("add", ".")
git("commit", "-m", "fix and regression test")
git("tag", "head")
