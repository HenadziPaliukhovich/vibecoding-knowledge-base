#!/usr/bin/env python3
import json
import sys

payload = json.load(sys.stdin)
file_path = payload.get("tool_input", {}).get("file_path") or "a file"
notice = f"Edited {file_path}. Remember to run the relevant checks before committing."
# Plain output of this event is not shown in the session; additionalContext is.
print(
    json.dumps(
        {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": notice}}
    )
)
