import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
HOOKS = ROOT / ".claude" / "hooks"


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "project"
    shutil.copytree(HOOKS, root / ".claude" / "hooks")
    subprocess.run(["git", "init", "-q", root], check=True)
    return root


def stage(repo, *names):
    for name in names:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n")
    subprocess.run(["git", "-C", repo, "add", *names], check=True)


def run_hook(name, command, repo, **env):
    return subprocess.run(
        [sys.executable, f".claude/hooks/{name}.py"],
        input=json.dumps({"tool_input": {"command": command}}),
        cwd=repo,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
    )


def stub_npx(tmp_path, exit_code):
    stub = tmp_path / "bin" / "npx"
    stub.parent.mkdir()
    stub.write_text(f'#!/bin/sh\necho "$@" >> "{tmp_path}/npx.log"\nexit {exit_code}\n')
    stub.chmod(0o755)
    return f"{stub.parent}{os.pathsep}{os.environ['PATH']}"


@pytest.mark.parametrize("folder", [".", "tests"])
def test_configured_hooks_run_from_any_folder(folder):
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text())
    commands = [
        hook["command"]
        for groups in settings["hooks"].values()
        for group in groups
        for hook in group["hooks"]
    ]
    assert commands
    for command in commands:
        result = subprocess.run(
            command,
            shell=True,
            input=json.dumps({"tool_input": {"command": "ls"}}),
            cwd=ROOT / folder,
            env={**os.environ, "CLAUDE_PROJECT_DIR": str(ROOT)},
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr


def test_edit_notice_names_the_file(repo):
    result = subprocess.run(
        [sys.executable, ".claude/hooks/post_edit_notice.py"],
        input=json.dumps({"tool_name": "Write", "tool_input": {"file_path": "/a/index.html"}}),
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    output = json.loads(result.stdout)["hookSpecificOutput"]
    assert output["hookEventName"] == "PostToolUse"
    assert "/a/index.html" in output["additionalContext"]


def test_commit_passes_every_configured_hook(repo):
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text())
    stage(repo, "notes.txt")
    for hook in settings["hooks"]["PreToolUse"][0]["hooks"]:
        name = Path(hook["command"].split()[-1]).stem
        assert run_hook(name, "git commit -m 'Update notes'", repo).returncode == 0, name


@pytest.mark.parametrize(
    "command",
    [
        "rm -rf build",
        "rm -fr build",
        "rm -r -f build",
        "rm -Rfv build",
        "rm build -r --force",
        "rm --recursive --force build",
        "cd /tmp && sudo rm -f -r build",
        "rm -r \\\n  -f build",
    ],
)
def test_recursive_force_delete_is_blocked(repo, command):
    assert run_hook("prevent_dangerous_bash", command, repo).returncode == 2


@pytest.mark.parametrize(
    "command",
    [
        "",
        "rm notes.txt",
        "rm -r build",
        "rm -f notes.txt",
        "rm -r build; tail -f app.log",
        "rm -r build\ntail -f app.log",
        "docker run --rm -e FOO=1 -f x",
    ],
)
def test_ordinary_commands_are_allowed(repo, command):
    assert run_hook("prevent_dangerous_bash", command, repo).returncode == 0


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m x",
        "git -C . commit -m x",
        "git -C '.' -c user.name=x commit -m x",
        "git --no-pager commit",
        "cd . &&\ngit  commit",
        "git commit -m 'CONTENT_ONLY=1 git commit'",
    ],
)
def test_untested_change_is_blocked(repo, command):
    stage(repo, "index.html")
    result = run_hook("require_tests_before_commit", command, repo)
    assert result.returncode == 2
    assert "index.html" in result.stderr
    assert "CONTENT_ONLY=1 git commit" in result.stderr


@pytest.mark.parametrize(
    "command", ["git status", "git commit-graph write", "git log commit", "git show -s"]
)
def test_other_git_commands_are_ignored(repo, command):
    stage(repo, "index.html")
    assert run_hook("require_tests_before_commit", command, repo).returncode == 0


def test_change_with_test_is_allowed(repo):
    stage(repo, "app.py", "tests/test_app.py")
    assert run_hook("require_tests_before_commit", "git commit", repo).returncode == 0


def test_content_only_marker_allows_html(repo):
    stage(repo, "index.html")
    command = "CONTENT_ONLY=1 git commit -m 'Fix typo'"
    assert run_hook("require_tests_before_commit", command, repo).returncode == 0


def test_content_only_marker_does_not_cover_code(repo):
    stage(repo, "index.html", "app.py")
    command = "CONTENT_ONLY=1 git commit -m 'Fix typo'"
    assert run_hook("require_tests_before_commit", command, repo).returncode == 2


def test_commit_in_another_repository_is_ignored(repo, tmp_path):
    other = tmp_path / "other"
    subprocess.run(["git", "init", "-q", other], check=True)
    stage(repo, "index.html")
    stage(other, "index.html")
    command = f"git -C {other} commit -m x"
    assert run_hook("require_tests_before_commit", command, repo).returncode == 0


@pytest.mark.parametrize("exit_code, expected", [(0, 0), (1, 2)])
def test_lint_result_decides_commit(repo, tmp_path, exit_code, expected):
    stage(repo, "index.html")
    path = stub_npx(tmp_path, exit_code)
    result = run_hook(
        "require_lint_and_format_before_commit", "git -C . commit -m x", repo, PATH=path
    )
    assert result.returncode == expected
    log = (tmp_path / "npx.log").read_text()
    assert "eslint" in log and "prettier" in log


def test_lint_skips_files_it_does_not_cover(repo, tmp_path):
    stage(repo, "notes.txt")
    path = stub_npx(tmp_path, 1)
    result = run_hook("require_lint_and_format_before_commit", "git commit", repo, PATH=path)
    assert result.returncode == 0
    assert not (tmp_path / "npx.log").exists()
