"""Shared lxml helpers for extracting and rendering Parsoid figures."""

from collections.abc import Callable, Iterator

from lxml import etree, html as lxml_html
from lxml.html import HtmlElement


def _class_test(name: str) -> str:
    return f"contains(concat(' ', normalize-space(@class), ' '), ' {name} ')"


_FIGURES = etree.XPath(f"//figure | //ul[{_class_test('gallery')}]/li[{_class_test('gallerybox')}]")
_THUMB_TYPES = {"mw:File/Thumb", "mw:Image/Thumb"}
_THUMB_CONTAINER = etree.XPath(f".//div[{_class_test('thumb')}]")
_GALLERY_CAPTION = etree.XPath(f".//*[{_class_test('gallerytext')}]")


def parse_document(html: str) -> HtmlElement:
    parser = lxml_html.HTMLParser(no_network=True, remove_comments=True, huge_tree=True, encoding="utf-8")
    try:
        return lxml_html.document_fromstring(html.encode("utf-8"), parser=parser)
    except etree.ParserError:
        return lxml_html.Element("html")


def is_ignored(node: HtmlElement) -> bool:
    classes = node.get("class", "").split()
    return (
        not isinstance(node.tag, str)
        or node.tag in ("script", "style")
        or "mw-ref" in classes
        or (node.tag == "sup" and "reference" in classes)
        or "mw:Extension/ref" in node.get("typeof", "").split()
    )


def is_visible(node: HtmlElement, *, within: HtmlElement | None = None) -> bool:
    while node is not None and node is not within:
        if is_ignored(node):
            return False
        node = node.getparent()
    return True


def _text_parts(node: HtmlElement) -> Iterator[str]:
    if node.text:
        yield node.text
    for child in node:
        if not is_ignored(child):
            yield from _text_parts(child)
        if child.tail:
            yield child.tail


def plain_text(node: HtmlElement | None) -> str | None:
    return " ".join("".join(_text_parts(node)).split()) if node is not None else None


def figure_caption(figure: HtmlElement) -> HtmlElement | None:
    captions = _GALLERY_CAPTION(figure) if figure.tag == "li" else figure.iterchildren("figcaption")
    return next((node for node in captions if is_visible(node, within=figure)), None)


def iter_figure_nodes(
    document: HtmlElement, *, thumbnails_only: bool, file_name: Callable[[str], str | None],
) -> Iterator[tuple[HtmlElement, HtmlElement, str]]:
    candidates = document.iter("figure") if thumbnails_only else _FIGURES(document)
    for figure in candidates:
        gallery = figure.tag == "li"
        if thumbnails_only and _THUMB_TYPES.isdisjoint(figure.get("typeof", "").split()):
            continue
        if not thumbnails_only and not gallery and any(
            "gallerybox" in node.get("class", "").split() for node in figure.iterancestors("li")
        ):
            continue  # The gallery item represents this figure.
        if not is_visible(figure):
            continue
        container = figure
        if gallery:
            container = next(
                (node for node in _THUMB_CONTAINER(figure) if is_visible(node, within=figure)), None
            )
        if container is None:
            continue
        media = next(
            (node for node in container.iterdescendants("img", "video", "audio")
             if is_visible(node, within=container)), None
        )
        if media is None:
            continue
        file = file_name(media.get("resource", ""))
        if file is None:
            link = next(
                (node for node in media.iterancestors("a")
                 if "mw-file-description" in node.get("class", "").split() and "href" in node.attrib),
                None,
            )
            file = file_name(link.get("href")) if link is not None else None
        if file is not None:
            yield figure, media, file
