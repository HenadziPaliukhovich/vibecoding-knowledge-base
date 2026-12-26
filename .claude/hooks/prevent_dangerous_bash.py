#!/usr/bin/env python3
import json
import re
import sys

payload = json.load(sys.stdin)
command = payload.get("tool_input", {}).get("command", "").replace("\\\n", " ")

for arguments in re.findall(r"(?<![\w-])rm\s+([^;&|\n]*)", command):
    short_flags = "".join(re.findall(r"(?<!\S)-([a-zA-Z]+)", arguments)).lower()
    recursive = "r" in short_flags or "--recursive" in arguments
    force = "f" in short_flags or "--force" in arguments
    if recursive and force:
        print(
            "rm -rf is blocked. Move files to Trash or inspect the target first.",
            file=sys.stderr,
        )
        sys.exit(2)

sys.exit(0)
