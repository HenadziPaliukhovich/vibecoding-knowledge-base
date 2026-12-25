import re
import shlex
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

ARGUMENT = r"""(?:"[^"]*"|'[^']*'|[^\s"'])+"""
COMMIT = re.compile(
    r"(?P<content_only>\bCONTENT_ONLY=1\s+)?"
    rf"\bgit(?P<options>(?:\s+(?:-[Cc]\s+{ARGUMENT}|-{ARGUMENT}))*)"
    r"\s+commit(?![\w-])"
)


def find_commit(command):
    return COMMIT.search(command)


def staged_files(commit):
    """Return files staged in this repository; commits aimed at another one yield none."""
    git = ["git", *shlex.split(commit["options"])]
    try:
        root = subprocess.run(
            [*git, "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=5
        ).stdout.strip()
        if not root or Path(root).resolve() != REPO:
            return []
        return subprocess.run(
            [*git, "diff", "--cached", "--name-only", "--diff-filter=d"],
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout.splitlines()
    except (OSError, subprocess.TimeoutExpired):
        return []
