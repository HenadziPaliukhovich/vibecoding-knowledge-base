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


FILL = """
function fill(name,value){const field=el('[data-idea='+name+']');field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}))}
function prompt(){return el('#idea-prompt code').textContent}
"""
DEFAULT_PROMPT = (
    "Here is my idea: [describe it in your own words].\n\n"
    "Follow the working rules. Start by asking only the questions you need."
    " Do not change any files yet."
)


def test_next_step_appears_only_after_all_three_steps(run):
    result = run(
        "const seen=[];const shown=function(){seen.push(getComputedStyle(el('#completion')).display!=='none')};"
        "shown();for(const box of document.querySelectorAll('[data-step-checkbox]')){box.click();shown()}"
        "document.querySelector('[data-step-checkbox]').click();shown();return seen"
    )
    assert result == [False, False, False, True, False]


def test_every_command_and_prompt_can_be_copied(run):
    result = run(
        "const blocks=Array.from(document.querySelectorAll('pre'));"
        "for(const block of blocks)block.querySelector('.copy-btn:not(.download-btn)').click();"
        "return {copied,texts:blocks.map(function(block){return block.querySelector('code').textContent})}"
    )
    assert len(result["texts"]) == 8
    assert result["copied"] == result["texts"]
    assert all(text.strip() and "Copy" not in text for text in result["texts"])


def test_empty_fields_keep_the_generic_prompt(run):
    result = run(
        FILL + "const start=prompt();fill('name','  ');fill('idea','\\n');"
        "el('#idea-prompt .copy-btn').click();return {start,copied}"
    )
    assert result == {"start": DEFAULT_PROMPT, "copied": [DEFAULT_PROMPT]}


def test_filled_fields_update_the_copied_prompt_and_are_saved(run):
    result = run(
        FILL + "fill('name','Recipe box');fill('type','CLI');fill('idea','Save recipes for $& people.');"
        "el('#idea-prompt .copy-btn').click();"
        "return {copied,saved:JSON.parse(localStorage.getItem('vibe_flow_idea'))}"
    )
    assert result["copied"] == [
        "Project name: Recipe box\nProject type: CLI\n"
        + DEFAULT_PROMPT.replace(
            "[describe it in your own words].", "Save recipes for $& people."
        )
    ]
    assert result["saved"] == {
        "name": "Recipe box",
        "type": "CLI",
        "idea": "Save recipes for $& people.",
    }


def test_markup_in_the_idea_stays_text(run):
    idea = "<img src=x onerror=errors.push('injected')>"
    result = run(
        FILL + f"fill('idea',{json.dumps(idea)});"
        "await new Promise(function(done){setTimeout(done,200)});"
        "return {text:prompt(),children:el('#idea-prompt code').children.length}"
    )
    assert idea in result["text"]
    assert result["children"] == 0


def test_saved_idea_is_restored_and_reset_clears_everything(run):
    result = run(
        FILL + "const restored=prompt(),steps=el('#progress-count').textContent;"
        "el('#reset-progress').click();"
        "return {restored,steps,after:prompt(),name:el('[data-idea=name]').value,"
        "left:el('#progress-count').textContent,theme:document.documentElement.dataset.theme,"
        "keys:Object.keys(localStorage)}",
        before="localStorage.setItem('vibe_flow_idea',JSON.stringify({name:'Recipe box',type:'Bot'}));"
        "localStorage.setItem('vibe_flow_progress','{\"1\":true}');"
        "localStorage.setItem('vibe_flow_theme','dark');",
    )
    assert result == {
        "restored": "Project name: Recipe box\nProject type: Bot\n" + DEFAULT_PROMPT,
        "steps": "1",
        "after": DEFAULT_PROMPT,
        "name": "",
        "left": "0",
        "theme": "dark",
        "keys": ["vibe_flow_theme"],
    }


@pytest.mark.parametrize("saved", ["{broken", "null", "7"])
def test_unreadable_saved_values_are_ignored(run, saved):
    result = run(
        FILL + "return {text:prompt(),steps:el('#progress-count').textContent}",
        before=f"localStorage.setItem('vibe_flow_idea','{saved}');"
        f"localStorage.setItem('vibe_flow_progress','{saved}');",
    )
    assert result == {"text": DEFAULT_PROMPT, "steps": "0"}


def test_prompt_works_without_storage(run):
    result = run(
        FILL + "fill('name','Recipe box');fill('type','API');const filled=prompt();"
        "el('#reset-progress').click();return {filled,after:prompt()}",
        before="Object.defineProperty(window,'localStorage',{get:function(){throw new Error('blocked')}});",
    )
    assert result["filled"].startswith("Project name: Recipe box\nProject type: API\n")
    assert result["after"] == DEFAULT_PROMPT
