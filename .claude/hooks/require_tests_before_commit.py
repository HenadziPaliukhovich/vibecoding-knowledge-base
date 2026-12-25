#!/usr/bin/env python3
import json
import re
import sys

from git_commit import find_commit, staged_files

payload = json.load(sys.stdin)
command = payload.get("tool_input", {}).get("command", "")
commit = find_commit(command)

if not commit:
    sys.exit(0)

staged = staged_files(commit)

# Files that count as "logic" changes and should be backed by tests.
logic_pattern = re.compile(r"\.(js|ts|py|jsx|tsx)$", re.IGNORECASE)
html_pattern = re.compile(r"\.html?$", re.IGNORECASE)

# Files that count as evidence that tests were written or updated.
test_pattern = re.compile(r"(^tests?/|[._-](test|spec)s?\.[a-z]+$)", re.IGNORECASE)

logic_changed = [f for f in staged if logic_pattern.search(f)]
html_changed = [f for f in staged if html_pattern.search(f)]
if commit["content_only"]:
    html_changed = []
tests_changed = any(test_pattern.search(f) for f in staged)

if (logic_changed or html_changed) and not tests_changed:
    changed = ", ".join(logic_changed + html_changed)
    print(
        "STOP: Staged changes touch behavior-carrying file(s) "
        f"({changed}) but no test file is staged in this commit.\n"
        "Per CLAUDE.md, every new/changed function or flow needs a test "
        "covering happy path, one edge case, and one failure case.\n"
        "Before committing, either:\n"
        "  1) add/update the corresponding test(s) and stage them, or\n"
        "  2) if every HTML change is logic-free content/copy, say so in the command:\n"
        "     CONTENT_ONLY=1 git commit ...\n"
        "     (HTML only; staged code files still need a test)",
        file=sys.stderr,
    )
    sys.exit(2)

sys.exit(0)
