"""Save a Parsoid thumbnail as a PNG with Wikipedia's light Vector styling."""

import argparse
import base64
import re
from html import escape
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from lxml.html import HtmlElement

from wikipedia_figure_search._native_figures import figure_caption, is_ignored

from wikipedia_figure_search.parse_wiki import WikiHTML

MEDIA_HOSTS = {"upload.wikimedia.org", "thumb.wikimedia.org"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MEDIA_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp", "image/svg+xml", "image/avif"}

# Standalone light Vector thumbnail rules, modeled on MediaWiki's
# mediawiki.skinning/content.media-common.less and content.media-screen.less.
FIGURE_CSS = """
    body { margin: 0; background: #fff; font: 16px sans-serif; }
    figure { box-sizing: content-box; margin: 0; border: 1px solid #c8ccd1;
             background: #f8f9fa; color: #202122; }
    img { display: block; box-sizing: border-box; width: calc(100% - 6px);
          height: auto; border: 1px solid #c8ccd1; margin: 3px; background: white; }
    figcaption { font-size: 88.4%; line-height: 1.4; padding: 0 6px 6px;
                 overflow-wrap: anywhere; text-align: start; }
    .wiki-link { color: #36c; }
    .magnify { float: inline-end; margin-inline-start: 3px; }
"""


def _media_url(src: str) -> str:
    url = urlsplit(f"https:{src}" if src.startswith("//") else src)
    if url.scheme != "https" or url.netloc not in MEDIA_HOSTS or not url.path.startswith("/wikipedia/"):
        raise ValueError("Thumbnail must use a Wikimedia HTTPS media URL.")
    return url._replace(query="", fragment="").geturl()


class _WikimediaRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, _media_url(newurl))


def _download_image(src: str) -> str:
    request = Request(_media_url(src), headers={
        "User-Agent": "WikipediaFigureSearch/0.1 (https://github.com/daveohua/wikipedia-figure-search)",
    })
    with build_opener(_WikimediaRedirects()).open(request, timeout=15) as response:
        mime = response.headers.get_content_type()
        if mime not in MEDIA_TYPES:
            raise ValueError(f"Expected an image, got {mime}.")
        image = response.read(MAX_IMAGE_BYTES + 1)
    if len(image) > MAX_IMAGE_BYTES:
        raise ValueError("Thumbnail exceeds the 10 MiB download limit.")
    return f"data:{mime};base64,{base64.b64encode(image).decode('ascii')}"


def _thumbnail_image(media: HtmlElement, src: str) -> str:
    # Match the screenshot's 2x scale when Parsoid supplies a 2x rendition.
    high_res = re.search(r"(?:^|,)\s*(\S+)\s+2x(?=\s*(?:,|$))", media.get("srcset", ""))
    if high_res:
        try:
            return _download_image(high_res[1])
        except (OSError, ValueError):
            pass
    return _download_image(src)


def _caption_html(node: HtmlElement) -> str:
    """Keep common inline formatting without copying active markup or attributes."""
    parts = [escape(node.text or "")]
    for child in node:
        if not is_ignored(child):
            tag = child.tag
            if tag == "br":
                parts.append("<br>")
            else:
                content = _caption_html(child)
                if tag == "a":
                    parts.append(f'<span class="wiki-link">{content}</span>')
                elif tag in {"b", "strong", "i", "em", "sup", "sub", "small"}:
                    parts.append(f"<{tag}>{content}</{tag}>")
                else:
                    parts.append(content)
        parts.append(escape(child.tail or ""))
    return "".join(parts)


def _figure_html(figure: HtmlElement, media: HtmlElement, data_url: str, width: int) -> str:
    caption = figure_caption(figure)
    text = _caption_html(caption) if caption is not None else ""
    alt = escape(media.get("alt", ""))
    return f"""<!doctype html>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy"
      content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<style>{FIGURE_CSS}</style>
<figure typeof="mw:File/Thumb" style="width: {width + 8}px">
  <img src="{escape(data_url)}" alt="{alt}">
  <figcaption dir="auto"><svg class="magnify" width="15" height="11"
    viewBox="0 0 15 11" aria-hidden="true"><path fill="none" stroke="currentColor"
    d="M.5 2.5h10v8h-10z M4.5 1.5v-1h10v7h-3"/><path fill="currentColor"
    d="M6 4h3v3H8V6L5 9 4 8l3-3H6z"/></svg>{text}</figcaption>
</figure>"""


def render_figure(article: WikiHTML, output: Path, *, index: int = 1) -> str:
    """Render the given 1-based thumbnail index and return its File: name."""
    if index < 1:
        raise ValueError("Thumbnail index must be at least 1.")
    if output.suffix.lower() != ".png":
        raise ValueError("Output path must end in .png.")
    figures = list(article._iter_thumb_figures())
    if index > len(figures):
        raise ValueError(f"Thumbnail {index} does not exist; found {len(figures)}.")
    figure, media, file = figures[index - 1]
    src = media.get("src") if media.tag == "img" else media.get("poster")
    if not src:
        raise ValueError(f"{file} has no thumbnail image or video poster.")

    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as exc:
        raise ValueError("Install the optional render extra to use this command.") from exc

    image = _thumbnail_image(media, src)
    width_attr = media.get("width", "")
    width = min(int(width_attr), 1200) if re.fullmatch(r"[0-9]{1,5}", width_attr) else 0
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                page = browser.new_page(device_scale_factor=2, offline=True)
                page.set_content(_figure_html(figure, media, image, width or 220))
                natural_width = page.locator("img").evaluate("img => img.naturalWidth")
                if not natural_width:
                    raise ValueError(f"Chromium could not decode the thumbnail for {file}.")
                if not width:
                    page.locator("figure").evaluate(
                        "(el, width) => el.style.width = width + 'px'",
                        min(natural_width, 1200) + 8,
                    )
                page.locator("figure").screenshot(path=output, type="png", animations="disabled")
            finally:
                browser.close()
    except Error as exc:
        raise ValueError(f"Chromium could not render the figure: {exc}") from exc
    return file


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path, help="Path to the Wikipedia Parsoid article")
    parser.add_argument("--index", type=int, default=1, help="1-based thumbnail number (default: 1)")
    parser.add_argument("-o", "--output", type=Path, default=Path("figure.png"), help="PNG output path")
    args = parser.parse_args()
    try:
        file = render_figure(WikiHTML.from_file(args.html), args.output, index=args.index)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"{file} → {args.output}")
