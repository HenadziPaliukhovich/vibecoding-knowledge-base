import html
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SOURCE = (Path(__file__).parents[1] / "index.html").read_text(encoding="utf-8")
CHROME = next(
    filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser", "chrome"))),
    None,
)

pytestmark = pytest.mark.skipif(
    not CHROME and not os.environ.get("CI"), reason="Chrome is not installed"
)

# Runs before the page script: records errors and replaces the clipboard and file APIs.
SETUP = """
window.errors=[];window.copied=[];window.files=[];
window.addEventListener('error',function(e){errors.push(e.message)});
Object.defineProperty(navigator,'clipboard',{value:{writeText:function(text){copied.push(text);return Promise.resolve()}}});
URL.createObjectURL=function(blob){window.lastBlob=blob;return 'blob:test'};
HTMLAnchorElement.prototype.click=function(){files.push({name:this.download,blob:lastBlob})};
function el(selector){return document.querySelector(selector)}
"""


@pytest.fixture
def run(tmp_path):
    def run_page(script, before=""):
        page = re.sub(r'<script src="https:[^>]*></script>|<link [^>]*https:[^>]*>', "", SOURCE)
        page = page.replace("<head>", f"<head><script>{SETUP}{before}</script>", 1)
        page = page.replace(
            "</body>",
            "<script>(async function(){let result;"
            f"try{{result=await (async function(){{{script}}})()}}catch(e){{errors.push(String(e))}}"
            "const out=document.createElement('pre');out.id='test-result';"
            "out.textContent=JSON.stringify({result,errors});document.body.appendChild(out)})()"
            "</script></body>",
        )
        target = tmp_path / "page.html"
        target.write_text(page, encoding="utf-8")
        dom = subprocess.run(
            [
                CHROME, "--headless", "--no-sandbox", "--disable-gpu", "--disable-background-networking",
                f"--user-data-dir={tmp_path / 'profile'}",
                "--virtual-time-budget=3000", "--dump-dom", target.as_uri(),
            ],
            capture_output=True, text=True, encoding="utf-8", timeout=60, check=True,
        ).stdout
        output = json.loads(html.unescape(re.search(r'id="test-result">(.*?)</pre>', dom, re.S)[1]))
        assert output["errors"] == []
        return output["result"]

    return run_page


def test_download_saves_the_rules_without_the_setup_instructions(run):
    result = run(
        "el('#download-rules').click();"
        "return {name:files[0].name,text:await files[0].blob.text(),prompt:el('#rules-prompt code').textContent}"
    )
    assert result["name"] == "CLAUDE.md"
    rules = [line for line in result["prompt"].splitlines() if re.match(r"- |\d+\. |You are", line)]
    saved = result["text"].splitlines()
    assert len(rules) == 20
    assert [line for line in saved if line and not line.startswith("#")] == rules
    assert [line for line in saved if line.startswith("#")] == [
        "# Working rules",
        "## Agile team operating model",
        "## Delivery rules",
    ]


def test_download_button_does_not_change_the_copied_prompt(run):
    result = run(
        "el('#rules-prompt .copy-btn:not(.download-btn)').click();"
        "return {copied,files:files.length,prompt:el('#rules-prompt code').textContent}"
    )
    assert result["copied"] == [result["prompt"]]
    assert result["files"] == 0
