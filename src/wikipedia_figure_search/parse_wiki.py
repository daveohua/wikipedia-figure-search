import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from itertools import chain
from pathlib import Path
from urllib.parse import unquote, urlsplit

from lxml.html import HtmlElement

from wikipedia_figure_search._native_figures import (
    figure_caption, is_visible, iter_figure_nodes, parse_document, plain_text,
)

NS = {'': "http://www.mediawiki.org/xml/export-0.11/"}

class WikiXML():
    def __init__(self, *files):
        self.files = files
        self.trees = [ET.parse(file) for file in files]
    def get_pages(self) -> list[tuple[str, str]]:
        pages = []
        for tree in self.trees:
            for page in tree.findall(".//ns[.='0']/..", NS): #namespace 0 is top level pages (no category, user, etc)
                title = page.find("title", NS)
                text = page.find("./revision/text", NS)
                if title is None or text is None:
                    raise Exception("Invalid data")
                pages.append((title.text, text.text))
        return pages


class WikiText():
    def __init__(self, title, text):
        self.title = title
        self.text = text
    def get_thumb_images(self) -> list[dict[str, str]] | None:
        image_pattern = re.compile(r'\[\[(File:.*)\|thumb(?:\|.*)*\|(.*)\]\]')
        images = []
        for match in image_pattern.finditer(self.text):
            file, caption = match.group(1, 2)
            images.append({
                "title": self.title,
                "file": file,
                "caption": caption
            })
        if images:
            return images
        elif not images:
            return None


_FIGURE_MARKUP = re.compile(r"<(?:figure|ul)(?=[\s/>])", re.IGNORECASE)


class WikiHTML:
    """Parse one Wikipedia article in Parsoid HTML format."""

    def __init__(self, html: str, *, title: str | None = None):
        self._document = parse_document(self._decode(html))
        self._title = title

    @staticmethod
    def _decode(html: str) -> str:
        html = html.lstrip("\ufeff \t\r\n")
        if html.startswith('"'):
            html = json.loads(html)
        elif re.match(
            r'(?is)^(?:<!doctype\s+html>\\[rn]|(?:<!doctype\s+html>\s*)?<html\b[^>"\']*=\\")',
            html,
        ):
            # Some exports contain JSON-escaped HTML without the outer quotes.
            html = json.loads(f'"{html.rstrip()}"')
        return html

    @property
    def title(self) -> str | None:
        if self._title is not None:
            return self._title
        return plain_text(next(self._document.iter("title"), None))

    @classmethod
    def iter_article_figures(
        cls, html: str, *, title: str | None = None, abstract: str | None = None,
        thumbnails_only: bool = False,
    ) -> Iterator[dict[str, str | None]]:
        """Skip parsing articles that cannot contain figures or galleries."""
        html = cls._decode(html)
        if not _FIGURE_MARKUP.search(html):
            return
        article = cls.__new__(cls)
        article._document = parse_document(html)
        article._title = title
        yield from article.iter_figures(thumbnails_only=thumbnails_only, abstract=abstract)

    @classmethod
    def from_file(cls, path: str | Path) -> "WikiHTML":
        return cls(Path(path).read_text(encoding="utf-8"))

    @staticmethod
    def _file_name(value: str) -> str | None:
        if value.startswith("File:"):
            value = f"./{value}"
        try:
            name = unquote(urlsplit(value).path.rsplit("/", 1)[-1])
        except ValueError:
            return None
        if name.startswith("File:") and name != "File:":
            return name.replace("_", " ")
        return None

    def get_abstract(self) -> str | None:
        """Return the lead's prose as plain text, or None if it is absent."""
        lead = next(
            (section for section in self._document.iter("section")
             if section.get("data-mw-section-id") == "0" and is_visible(section)), None
        )
        if lead is None:
            return None
        paragraphs = (plain_text(p) for p in lead.iterchildren("p") if is_visible(p, within=lead))
        return "\n\n".join(text for text in paragraphs if text) or None

    def _iter_thumb_figures(self) -> Iterator[tuple[HtmlElement, HtmlElement, str]]:
        return self._iter_figures(thumbnails_only=True)

    def _iter_figures(self, *, thumbnails_only: bool) -> Iterator[tuple[HtmlElement, HtmlElement, str]]:
        return iter_figure_nodes(self._document, thumbnails_only=thumbnails_only, file_name=self._file_name)

    def iter_figures(
        self, *, thumbnails_only: bool = False, abstract: str | None = None
    ) -> Iterator[dict[str, str | None]]:
        """Yield records for file-backed block figures and gallery items, in article order."""
        figures = self._iter_figures(thumbnails_only=thumbnails_only)
        first = next(figures, None)
        if first is None:
            return
        abstract = abstract or self.get_abstract()
        title = self.title
        for figure, media, file in chain((first,), figures):
            yield {
                "title": title,
                "file": file,
                "caption": plain_text(figure_caption(figure)),
                "alt": media.get("alt"),
                "abstract": abstract,
            }

    def get_thumb_images(self) -> list[dict[str, str | None]] | None:
        return list(self.iter_figures(thumbnails_only=True)) or None
