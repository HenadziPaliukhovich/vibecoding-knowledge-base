import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "artifacts" / "prompts" / "clean-ai-traces-from-history.sh"

MESSAGE = """Add login

Explain why it was needed.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
Co-Authored-By: Claude <noreply@anthropic.com>
Co-authored-by: Ann Lee <ann@gmail.com>
"""
CLEAN = """Add login

Explain why it was needed.

Co-authored-by: Ann Lee <ann@gmail.com>"""


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", repo, *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture(params=["filter-repo", "filter-branch"])
def env(request, tmp_path):
    if request.param == "filter-repo":
        if not shutil.which("git-filter-repo"):
            pytest.skip("git-filter-repo is not installed")
        return dict(os.environ)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for folder in reversed(os.environ["PATH"].split(os.pathsep)):
        for tool in Path(folder).glob("*"):
            if tool.name != "git-filter-repo":
                link = bin_dir / tool.name
                link.unlink(missing_ok=True)
                link.symlink_to(tool)
    return {**os.environ, "PATH": str(bin_dir)}


@pytest.fixture
def repo(tmp_path):
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    subprocess.run(["git", "init", "-q", "--bare", origin], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", work], check=True)
    git(work, "config", "user.name", "Test")
    git(work, "config", "user.email", "test@example.com")
    git(work, "commit", "-q", "--allow-empty", "-m", "Start")
    git(work, "commit", "-q", "--allow-empty", "-m", MESSAGE)
    git(work, "tag", "-a", "v1", "-m", "First release")
    git(work, "checkout", "-q", "-b", "feature")
    git(work, "commit", "-q", "--allow-empty", "-m", "Feature\n\nAs an AI, I wrote this.")
    git(work, "checkout", "-q", "main")
    git(work, "remote", "add", "origin", origin)
    git(work, "push", "-q", "origin", "main", "feature", "v1")
    return work


def clean(repo, env, *args):
    return subprocess.run(
        ["bash", SCRIPT, *args], cwd=repo, env=env, capture_output=True, text=True
    )


def message(repo, ref):
    return git(repo, "log", "-1", "--format=%B", ref)


def backup(repo, branch):
    return git(repo, "for-each-ref", "--format=%(refname)", f"refs/heads/backup/**/{branch}")


def run_printed_pushes(repo, output):
    pushes = [line.strip() for line in output.splitlines() if line.startswith("  git push")]
    assert pushes
    for command in pushes:
        subprocess.run(command, shell=True, cwd=repo, check=True, capture_output=True)


def test_current_branch_is_cleaned_and_pushed(repo, env):
    original, feature = git(repo, "rev-parse", "main"), git(repo, "rev-parse", "feature")
    result = clean(repo, env)
    assert result.returncode == 0, result.stderr
    assert message(repo, "main") == CLEAN
    assert git(repo, "rev-parse", "feature") == feature
    assert git(repo, "rev-parse", backup(repo, "main")) == original
    run_printed_pushes(repo, result.stdout)
    assert git(repo, "ls-remote", "origin", "refs/heads/main").split()[0] == git(
        repo, "rev-parse", "main"
    )


def test_all_cleans_branches_and_tags_but_not_backups(repo, env):
    original = git(repo, "rev-parse", "feature")
    result = clean(repo, env, "--all")
    assert result.returncode == 0, result.stderr
    assert message(repo, "main") == message(repo, "v1^{commit}") == CLEAN
    assert message(repo, "feature") == "Feature"
    assert git(repo, "rev-parse", backup(repo, "feature")) == original
    run_printed_pushes(repo, result.stdout)
    assert "backup/" not in git(repo, "ls-remote", "origin")
    assert git(repo, "ls-remote", "origin", "refs/tags/v1").split()[0] == git(
        repo, "rev-parse", "v1"
    )


def test_dirty_tree_is_refused(repo, env):
    (repo / "draft.txt").write_text("wip")
    result = clean(repo, env)
    assert result.returncode == 1
    assert "not clean" in result.stderr
    assert message(repo, "main") == MESSAGE.strip()
