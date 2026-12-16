import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from itertools import chain
from pathlib import Path
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup, SoupStrainer
from bs4.element import Tag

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
_EXPORT_TAGS = SoupStrainer(["figure", "ul"])


class WikiHTML:
    """Parse one Wikipedia article in Parsoid HTML format."""

    def __init__(self, html: str, *, title: str | None = None):
        self._parse(self._decode(html), title=title, parser="html.parser")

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

    def _parse(self, html: str, *, title: str | None, parser: str,
               parse_only: SoupStrainer | None = None) -> None:
        self._document = BeautifulSoup(html, parser, parse_only=parse_only)
        for node in self._document.select(
            'script, style, sup.reference, [typeof~="mw:Extension/ref"], .mw-ref'
        ):
            node.decompose()
        self.title = title if title is not None else self._text(self._document.title)

    @classmethod
    def iter_article_figures(
        cls, html: str, *, title: str | None = None, abstract: str | None = None,
        thumbnails_only: bool = False,
    ) -> Iterator[dict[str, str | None]]:
        """Export figure records without building the full tree when metadata is supplied."""
        html = cls._decode(html)
        if not _FIGURE_MARKUP.search(html):
            return
        if title is not None and abstract:
            article = cls.__new__(cls)
            # Keep the complete list markup: gallery items need their UL context.
            article._parse(html, title=title, parser="lxml", parse_only=_EXPORT_TAGS)
        else:
            article = cls(html, title=title)
        yield from article.iter_figures(thumbnails_only=thumbnails_only, abstract=abstract)

    @classmethod
    def from_file(cls, path: str | Path) -> "WikiHTML":
        return cls(Path(path).read_text(encoding="utf-8"))

    @staticmethod
    def _text(node: Tag | None) -> str | None:
        return " ".join(node.get_text().split()) if node is not None else None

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
        lead = self._document.select_one('section[data-mw-section-id="0"]')
        if lead is None:
            return None
        paragraphs = [self._text(p) for p in lead.find_all("p", recursive=False)]
        return "\n\n".join(text for text in paragraphs if text) or None

    def _iter_thumb_figures(self) -> Iterator[tuple[Tag, Tag, str]]:
        return self._iter_figures(thumbnails_only=True)

    def _iter_figures(self, *, thumbnails_only: bool) -> Iterator[tuple[Tag, Tag, str]]:
        selector = 'figure[typeof~="mw:File/Thumb"], figure[typeof~="mw:Image/Thumb"]'
        if not thumbnails_only:
            selector = "figure, ul.gallery > li.gallerybox"
        for figure in self._document.select(selector):
            if not thumbnails_only and figure.name == "figure" and figure.find_parent("li", class_="gallerybox"):
                continue  # The gallery item represents this figure.
            container = figure if figure.name == "figure" else figure.find("div", class_="thumb")
            media = container.find(["img", "video", "audio"]) if container is not None else None
            if media is None:
                continue
            file = self._file_name(media.get("resource", ""))
            if file is None:
                link = media.find_parent("a", class_="mw-file-description", href=True)
                file = self._file_name(link["href"]) if link is not None else None
            if file is not None:
                yield figure, media, file

    def iter_figures(
        self, *, thumbnails_only: bool = False, abstract: str | None = None
    ) -> Iterator[dict[str, str | None]]:
        """Yield records for file-backed block figures and gallery items, in article order."""
        figures = self._iter_figures(thumbnails_only=thumbnails_only)
        first = next(figures, None)
        if first is None:
            return
        abstract = abstract or self.get_abstract()
        for figure, media, file in chain((first,), figures):
            caption = (
                figure.find("figcaption", recursive=False) if figure.name == "figure"
                else figure.select_one(".gallerytext")
            )
            yield {
                "title": self.title,
                "file": file,
                "caption": self._text(caption),
                "alt": media.get("alt"),
                "abstract": abstract,
            }

    def get_thumb_images(self) -> list[dict[str, str | None]] | None:
        return list(self.iter_figures(thumbnails_only=True)) or None
