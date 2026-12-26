"""HTML-to-text fallback for email bodies with no text/plain part (stdlib HTMLParser; scripts and styles dropped)."""

import re
from html.parser import HTMLParser

BLOCK_TAGS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol",
              "section", "article", "header", "footer", "blockquote", "hr"}
SKIP_TAGS = {"script", "style", "head", "title", "noscript", "template"}
MAX_HTML_CHARS = 2_000_000


class _TextCollector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.chunks, self.skipping = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self.skipping += 1
        elif tag in BLOCK_TAGS:
            self.chunks.append("\n")

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self.skipping:
            self.skipping -= 1
        elif tag in BLOCK_TAGS:
            self.chunks.append("\n")

    def handle_data(self, data):
        if not self.skipping:
            self.chunks.append(data)


def html_to_text(html):
    """Visible text of an HTML body: entities decoded, whitespace collapsed, one block per line."""
    if not html:
        return ""
    collector = _TextCollector()
    collector.feed(str(html)[:MAX_HTML_CHARS])
    collector.close()
    lines = (re.sub(r"[ \t\r\f\v ]+", " ", line).strip() for line in "".join(collector.chunks).split("\n"))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
