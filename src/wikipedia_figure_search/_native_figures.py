"""Native DOM extraction for snapshot articles that already include metadata."""

from collections.abc import Callable, Iterator

from lxml import etree, html as lxml_html


def _class_test(name: str) -> str:
    return f"contains(concat(' ', normalize-space(@class), ' '), ' {name} ')"


_FIGURES = etree.XPath(f"//figure | //ul[{_class_test('gallery')}]/li[{_class_test('gallerybox')}]")
_THUMB_TYPES = {"mw:File/Thumb", "mw:Image/Thumb"}
_THUMB_CONTAINER = etree.XPath(f".//div[{_class_test('thumb')}]")
_GALLERY_CAPTION = etree.XPath(f".//*[{_class_test('gallerytext')}]")


def _ignored(node: lxml_html.HtmlElement) -> bool:
    classes = node.get("class", "").split()
    return (
        node.tag in ("script", "style")
        or "mw-ref" in classes
        or (node.tag == "sup" and "reference" in classes)
        or "mw:Extension/ref" in node.get("typeof", "").split()
    )


def _visible(node: lxml_html.HtmlElement, *, within: lxml_html.HtmlElement | None = None) -> bool:
    while node is not None and node is not within:
        if _ignored(node):
            return False
        node = node.getparent()
    return True


def _text_parts(node: lxml_html.HtmlElement) -> Iterator[str]:
    if node.text:
        yield node.text
    for child in node:
        if isinstance(child.tag, str) and not _ignored(child):
            yield from _text_parts(child)
        if child.tail:
            yield child.tail


def iter_native_figures(
    html: str, *, title: str, abstract: str, thumbnails_only: bool,
    file_name: Callable[[str], str | None],
) -> Iterator[dict[str, str | None]]:
    # Keep comment tails but not their text, matching BeautifulSoup's get_text().
    parser = lxml_html.HTMLParser(no_network=True, remove_comments=True, huge_tree=True)
    try:
        document = lxml_html.document_fromstring(html, parser=parser)
    except etree.ParserError:
        return
    candidates = document.iter("figure") if thumbnails_only else _FIGURES(document)
    for figure in candidates:
        gallery = figure.tag == "li"
        if thumbnails_only and _THUMB_TYPES.isdisjoint(figure.get("typeof", "").split()):
            continue
        if not thumbnails_only and not gallery and any(
            "gallerybox" in node.get("class", "").split() for node in figure.iterancestors("li")
        ):
            continue  # The gallery item represents this figure.
        if not _visible(figure):
            continue
        container = figure
        if gallery:
            container = next(
                (node for node in _THUMB_CONTAINER(figure) if _visible(node, within=figure)), None
            )
        if container is None:
            continue
        media = next(
            (node for node in container.iterdescendants("img", "video", "audio")
             if _visible(node, within=container)), None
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
        if file is None:
            continue
        captions = _GALLERY_CAPTION(figure) if gallery else figure.iterchildren("figcaption")
        caption = next((node for node in captions if _visible(node, within=figure)), None)
        yield {
            "title": title,
            "file": file,
            "caption": " ".join("".join(_text_parts(caption)).split()) if caption is not None else None,
            "alt": media.get("alt"),
            "abstract": abstract,
        }
