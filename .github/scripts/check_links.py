"""Open every external address of the site and fail if one is gone."""

import re
import sys
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path

HEADERS = {"User-Agent": "Mozilla/5.0 (link check)"}
# The site exists but does not answer to scripts
UNCLEAR = {401, 403, 429}


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        value = attrs.get("content") if attrs.get("property") == "og:image" else attrs.get("href")
        if value and value.startswith(("http://", "https://")) and value not in self.found:
            self.found.append(value)

    def handle_data(self, data):
        for value in re.findall(r"https?://[^\s'\"<>|)]+", data):
            if value not in self.found:
                self.found.append(value)


def external_links(source):
    links = Links()
    links.feed(source)
    return links.found


def check(url, attempts=3, pause=5):
    """Return ok, unclear or broken, and the reason."""
    for attempt in range(attempts):
        if attempt:
            time.sleep(pause)
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, headers=HEADERS), timeout=20
            ) as response:
                return "ok", str(response.status)
        except urllib.error.HTTPError as error:
            result = ("unclear" if error.code in UNCLEAR else "broken"), str(error.code)
            if error.code in UNCLEAR | {404, 410}:
                return result
        except (OSError, HTTPException) as error:
            result = "broken", str(error)
    return result


def main(pages):
    broken = False
    for url in external_links("".join(Path(page).read_text(encoding="utf-8") for page in pages)):
        state, reason = check(url)
        broken = broken or state == "broken"
        print(f"{state:8}{url} ({reason})")
    return int(broken)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
