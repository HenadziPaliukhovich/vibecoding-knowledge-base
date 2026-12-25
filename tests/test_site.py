import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).parents[1]
SOURCE = (ROOT / "index.html").read_text(encoding="utf-8")
WORKFLOW = (ROOT / ".github" / "workflows" / "deploy-pages.yml").read_text(encoding="utf-8")

VOID = {"br", "circle", "img", "input", "link", "meta", "path"}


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
    boxes = [attrs["data-step-checkbox"] for attrs in attributes("input")]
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
