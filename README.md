# Vibe Coding Flow

A focused three-step guide for turning an idea into a deployed product with Claude Code.

## The flow

1. Create a project folder and start Claude Code. First-time users find the installation of Claude Code, Git, and GitHub CLI in the same step.
2. Copy one prompt to create the project's `CLAUDE.md` working rules, or download the rules as a file.
3. Fill in the project name, type, and idea (all optional) and copy the finished prompt; Claude operates as an agile team that refines, plans, implements, tests, reviews, commits, and deploys. A second prompt runs, checks, and publishes the result.

## Run locally

```bash
python3 -m http.server 8000
```

Open `http://localhost:8000`.

## Test

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install pytest git-filter-repo
python3 -m pytest
```

`tests/test_behavior.py` runs the page in headless Chrome or Chromium and is skipped when neither is installed.

## Check external links

```bash
python3 .github/scripts/check_links.py index.html
```

## Deploy

GitHub Pages deploys automatically after a push to `main`; pull requests run the same checks without deploying:

`https://henadzipaliukhovich.github.io/vibecoding-knowledge-base/`

## Files

- `index.html` — the complete site
- `404.html`, `sitemap.xml`, `og-image.png`, `favicon.svg`, `apple-touch-icon.png` — error page, search, link preview, and icons
- `vendor/` — highlight.js 11.11.1 (BSD-3-Clause) and the fonts Fraunces and DM Sans (OFL-1.1); nothing is loaded from other sites
- `.github/scripts/check_links.py` — opens every external link and install address; runs every Monday in GitHub Actions
- `CLAUDE.md` — project rules for Claude
- `.claude/settings.json` — hooks configuration
- `.claude/hooks/` — Claude Code hooks (see below)
- `.claude/skills/` — code review, debugging, deploy, and git safety skills
- `artifacts/` — reusable prompts, a code review checklist, a `CLAUDE.md` template, and a script that strips AI attribution from git history; not part of the deployed site
- `tests/` — pytest suite for the hooks, the page and its behavior, and the history script

## Hooks

They check commands run by Claude Code, not commits made from a plain terminal.

- `prevent_dangerous_bash.py` — blocks `rm -rf` in any flag order
- `require_tests_before_commit.py` — blocks a commit that stages code or HTML without a test file
- `require_lint_and_format_before_commit.py` — blocks a commit when ESLint or Prettier fails on staged files
- `post_edit_notice.py` — reminds to run checks after an edit

For an HTML copy edit with no logic change:

```bash
CONTENT_ONLY=1 git commit -m "Fix typo in step 2"
```
