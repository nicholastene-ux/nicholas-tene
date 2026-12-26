"""Read-only validation for the static portfolio; requires Python 3 and Node.js."""
import argparse
import json
import subprocess
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class Portfolio(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.references = set()
        self.errors = []
        self.tabs = []
        self.preview_links = []
        self.ambient = []
        self.scripts = []
        self.current_script = None

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if "id" in data:
            if data["id"] in self.ids:
                self.errors.append(f"Duplicate ID: {data['id']}")
            self.ids.add(data["id"])
        for attr in ("src", "href", "poster", "data-src", "data-poster", "data-loop", "data-full"):
            value = data.get(attr) or ""
            if value.startswith("media/"):
                self.references.add(value)
        if tag == "img" and "alt" not in data:
            self.errors.append(f"Image missing alt: {data.get('src')}")
        if tag == "video" and "data-lazy" in data:
            self.ambient.append(data)
            if "autoplay" in data or data.get("preload") != "none":
                self.errors.append("Ambient videos must defer loading and autoplay")
        if tag == "a" and "data-preview-link" in data:
            self.preview_links.append(data)
            if not data.get("href") or not data.get("aria-label"):
                self.errors.append("Preview link missing destination or accessible name")
        if data.get("role") == "tab":
            self.tabs.append(data)
        if tag == "script" and "src" not in data:
            self.current_script = []

    def handle_data(self, data):
        if self.current_script is not None:
            self.current_script.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.current_script is not None:
            self.scripts.append("".join(self.current_script))
            self.current_script = None

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--file-list", type=Path, help="Optional verified tree path list, for offline source review")
    args = parser.parse_args()
    page = Portfolio()
    page.feed((ROOT / "index.html").read_text(encoding="utf-8"))
    if not page.ambient or not page.preview_links or not page.tabs:
        page.errors.append("Expected portfolio controls are missing")
    if sum(t.get("tabindex") == "0" for t in page.tabs) != 1:
        page.errors.append("Film channels must have exactly one tab stop")
    for tab in page.tabs:
        if tab.get("aria-controls") not in page.ids:
            page.errors.append(f"Invalid tab panel reference: {tab.get('id')}")
    verified_paths = set(json.loads(args.file_list.read_text())) if args.file_list else None
    for ref in sorted(page.references):
        exists = ref in verified_paths if verified_paths is not None else (ROOT / ref).is_file()
        if not exists:
            page.errors.append(f"Missing local asset: {ref}")
    for i, script in enumerate(page.scripts, 1):
        result = subprocess.run(["node", "--check"], input=script, text=True, capture_output=True)
        if result.returncode:
            page.errors.append(f"Inline script {i}: {result.stderr}")
    if page.errors:
        raise SystemExit("\n".join(page.errors))
    print(f"PASS: {len(page.scripts)} scripts, {len(page.references)} media references, "
          f"{len(page.ambient)} deferred videos, {len(page.preview_links)} preview links, {len(page.tabs)} channel tabs.")

if __name__ == "__main__":
    main()
