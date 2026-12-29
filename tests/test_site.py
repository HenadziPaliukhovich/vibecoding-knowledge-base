import base64
import hashlib
import re
import subprocess
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
SOURCE = (ROOT / "index.html").read_text(encoding="utf-8")
WORKFLOW = (ROOT / ".github" / "workflows" / "deploy-pages.yml").read_text(encoding="utf-8")

VOID = {"base", "br", "circle", "img", "input", "link", "meta", "path"}


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.open = []
        self.mismatched = []
        self.elements = []

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))
        if tag not in VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))

    def handle_endtag(self, tag):
        if self.open and self.open[-1] == tag:
            self.open.pop()
        else:
            self.mismatched.append((tag, self.getpos()[0]))


def parse(source):
    page = Page()
    page.feed(source)
    return page


PAGE = parse(SOURCE)


def attributes(tag):
    return [attrs for name, attrs in PAGE.elements if name == tag]


def test_tags_are_balanced():
    assert PAGE.mismatched == []
    assert PAGE.open == []


def test_stray_closing_tag_is_detected():
    assert parse("<main><div></div></div></main>").mismatched == [("div", 1)]


def test_page_metadata():
    assert attributes("html")[0]["lang"] == "en"
    assert len(attributes("h1")) == 1


def test_ids_are_unique_and_anchors_resolve():
    ids = [attrs["id"] for _, attrs in PAGE.elements if "id" in attrs]
    assert len(ids) == len(set(ids))
    anchors = [attrs["href"][1:] for attrs in attributes("a") if attrs["href"].startswith("#")]
    assert anchors
    assert set(anchors) <= set(ids)


def test_each_of_three_steps_has_a_checkbox():
    steps = [attrs["data-step"] for attrs in attributes("div") if "data-step" in attrs]
    boxes = [
        attrs["data-step-checkbox"]
        for attrs in attributes("input")
        if attrs.get("type") == "checkbox"
    ]
    assert steps == boxes == ["1", "2", "3"]


def test_decorative_icons_are_hidden_from_screen_readers():
    assert all(attrs.get("aria-hidden") == "true" for attrs in attributes("svg"))


def test_visually_hidden_checkbox_shows_keyboard_focus():
    assert re.search(r"\.done-toggle input:focus-visible\+svg\{outline:", SOURCE)


def test_every_local_asset_is_published():
    published = re.search(r"cp (.+) _site/", WORKFLOW)[1].split()
    assert "index.html" in published
    references = [
        attrs.get("href") or attrs.get("src")
        for tag, attrs in PAGE.elements
        if tag in {"a", "img", "link", "script"}
    ]
    local = [ref for ref in references if ref and not re.match(r"https?:|#", ref)]
    assert local
    for ref in local:
        assert ref.removeprefix("./") in published


def test_collected_site_has_every_local_asset(tmp_path):
    command = re.search(r"cp .+ _site/", WORKFLOW)[0].replace("_site/", str(tmp_path))
    subprocess.run(command, shell=True, cwd=ROOT, check=True)
    for tag, attrs in PAGE.elements:
        ref = attrs.get("href") or attrs.get("src") or "#"
        if tag in {"link", "script"} and not re.match(r"https?:|#", ref):
            assert (tmp_path / ref).is_file()


def loaded_urls(source):
    """Addresses the browser requests on its own, unlike links and metadata."""
    urls = re.findall(r"url\(([^)]+)\)", source)
    for tag, attrs in parse(source).elements:
        if tag in {"script", "img", "source", "iframe"} and "src" in attrs:
            urls.append(attrs["src"])
        if tag == "link" and attrs["rel"] != "canonical":
            urls.append(attrs["href"])
    return urls


@pytest.mark.parametrize("page", ["index.html", "404.html"])
def test_nothing_is_loaded_from_other_sites(page, tmp_path):
    urls = loaded_urls((ROOT / page).read_text(encoding="utf-8"))
    assert any(url.endswith(".woff2") for url in urls)
    command = re.search(r"cp .+ _site/", WORKFLOW)[0].replace("_site/", str(tmp_path))
    subprocess.run(command, shell=True, cwd=ROOT, check=True)
    for url in urls:
        assert url.startswith("./")
        assert (tmp_path / url).is_file()


def test_external_resource_is_detected():
    source = '<link rel="icon" href="https://a.example/i.svg"><style>a{src:url(//b.example/f)}</style>'
    assert loaded_urls(source) == ["//b.example/f", "https://a.example/i.svg"]


@pytest.mark.parametrize("page", ["index.html", "404.html"])
def test_security_policy_allows_exactly_the_inline_scripts(page):
    source = (ROOT / page).read_text(encoding="utf-8")
    policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', source)[1]
    scripts = re.findall(r"<script>(.*?)</script>", source, re.S)
    hashes = [
        "sha256-" + base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        for script in scripts
    ]
    assert hashes
    # After editing an inline script put the new hash into the policy.
    assert re.findall(r"'(sha256-[^']+)'", policy) == hashes
    assert "default-src 'none'" in policy
    assert "unsafe-inline" not in policy.split("script-src")[1].split(";")[0]
    assert not re.search(r"<[^>]+\son\w+=", re.sub(r"<script>.*?</script>", "", source, flags=re.S))


def test_search_and_social_metadata():
    meta = {a.get("property") or a.get("name"): a.get("content") for a in attributes("meta")}
    canonical = [a["href"] for a in attributes("link") if a["rel"] == "canonical"]
    site = "https://henadzipaliukhovich.github.io/vibecoding-knowledge-base/"
    assert canonical == [meta["og:url"]] == [site]
    assert 50 <= len(meta["description"]) <= 160
    assert meta["twitter:card"] == "summary_large_image"
    image = ROOT / meta["og:image"].removeprefix(site)
    header = image.read_bytes()[:24]
    size = [int.from_bytes(header[start : start + 4], "big") for start in (16, 20)]
    assert size == [1200, 630] == [int(meta["og:image:width"]), int(meta["og:image:height"])]
    published = re.search(r"cp (.+) _site/", WORKFLOW)[1].split()
    assert {image.name, "sitemap.xml", "404.html"} <= set(published)
    locations = [e.text for e in ET.parse(ROOT / "sitemap.xml").getroot().iter() if "loc" in e.tag]
    assert locations == [site]


def test_not_found_page_works_at_any_address():
    source = (ROOT / "404.html").read_text(encoding="utf-8")
    page = parse(source)
    assert page.mismatched == page.open == []
    assert ("base", {"href": "/vibecoding-knowledge-base/"}) in page.elements
    assert ("a", {"href": "./"}) in page.elements
    assert ("meta", {"name": "robots", "content": "noindex"}) in page.elements


def test_older_run_cannot_replace_a_newer_deployment():
    # A limit on the deploy job alone lets a slow older run publish last.
    top_level = WORKFLOW.split("\njobs:")[0]
    assert "\nconcurrency:\n  group: ${{ github.workflow }}-${{ github.ref }}\n" in top_level


def test_external_links_open_safely():
    links = [attrs for attrs in attributes("a") if attrs["href"].startswith("http")]
    assert links
    for attrs in links:
        assert attrs["target"] == "_blank"
        assert attrs["rel"] == "noopener noreferrer"


def test_commands_work_in_every_shell():
    commands = re.findall(r'<code class="language-bash">(.*?)</code>', SOURCE, re.S)
    assert any("git init" in command for command in commands)
    # Windows PowerShell 5 does not know this separator.
    assert not any("&&" in command or "&amp;&amp;" in command for command in commands)


def test_placeholders_in_commands_are_explained():
    step = re.search(r"<li>((?:(?!<li>).)*?)<span class=\"code-label\">Terminal</span><pre>.{0,90}git config", SOURCE, re.S)[1]
    assert "your own name and email" in step


def test_rules_ask_for_one_approval():
    rules = re.search(r'id="rules-prompt">.*?<code[^>]*>(.*?)</code>', SOURCE, re.S)[1]
    assert rules.count("Wait for my approval") == 1
    assert "Ask me for one scope approval" in rules


def tokens(theme):
    block = re.search(r'\[data-theme="%s"\]\{(.*?)\n\}' % theme, SOURCE, re.S)[1]
    return dict(re.findall(r"--([\w-]+):(#[0-9a-f]{6});", block))


def luminance(color):
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    red, green, blue = (
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first, second):
    dark, light = sorted((luminance(first), luminance(second)))
    return (light + 0.05) / (dark + 0.05)


def test_contrast_formula_matches_wcag_reference_values():
    assert contrast("#ffffff", "#000000") == pytest.approx(21)
    assert contrast("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize(
    ("text", "background"),
    [
        ("ink-2", "bg"),
        ("ink-2", "surface-2"),
        ("ink-3", "bg"),
        ("ink-3", "surface"),
        ("accent", "bg"),
        ("accent", "surface"),
        ("accent", "surface-2"),
        ("accent", "accent-soft"),
        ("inverse", "accent"),
        ("inverse", "accent-hover"),
        ("sage", "surface"),
        ("sage", "sage-soft"),
    ],
)
def test_text_tokens_meet_wcag_aa(theme, text, background):
    colors = tokens(theme)
    assert contrast(colors[text], colors[background]) >= 4.5


def test_text_on_accent_follows_the_theme():
    rules = re.findall(r"\{([^{}]*background:var\(--accent\)[^{}]*)\}", SOURCE)
    colors = [match[1] for rule in rules if (match := re.search(r"(?<!-)color:([^;}]+)", rule))]
    assert len(colors) == 4
    assert set(colors) == {"var(--inverse)"}
