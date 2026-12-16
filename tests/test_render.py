import unittest
from unittest.mock import patch

from lxml.html import document_fromstring

from wikipedia_figure_search.parse_wiki import WikiHTML
from wikipedia_figure_search.render import _figure_html, _media_url, _thumbnail_image, render_figure


HTML = """
<figure typeof="mw:File/Thumb"><img resource="./File:Photo.jpg"
  alt="&quot;Photo&quot;" src="//upload.wikimedia.org/wikipedia/base.jpg"
  srcset="//upload.wikimedia.org/wikipedia/large.jpg 2x" width="200" onerror="alert(1)">
  <figcaption><a href="javascript:alert(1)"><em>Photo</em></a> &amp;
    text <script>alert(1)</script></figcaption>
</figure>
"""


class TestRender(unittest.TestCase):
    def test_figure_html_keeps_formatting_but_not_active_markup(self):
        figure, media, _ = next(WikiHTML(HTML)._iter_thumb_figures())
        html = _figure_html(figure, media, "data:image/png;base64,test", 200)
        rendered = document_fromstring(html)
        self.assertEqual(rendered.find(".//figcaption/span/em").text, "Photo")
        self.assertEqual(rendered.find(".//img").get("alt"), '"Photo"')
        self.assertIn("border", rendered.find(".//style").text)
        self.assertNotIn("alert(1)", html)
        self.assertNotIn("upload.wikimedia.org", html)

    def test_wikimedia_urls_only(self):
        self.assertEqual(
            _media_url("//thumb.wikimedia.org/wikipedia/commons/image.png?utm_source=example"),
            "https://thumb.wikimedia.org/wikipedia/commons/image.png",
        )
        for src in (
            "http://upload.wikimedia.org/wikipedia/foo.png",
            "https://upload.wikimedia.org@other.example/wikipedia/foo.png",
            "file:///etc/passwd",
        ):
            with self.subTest(src=src), self.assertRaises(ValueError):
                _media_url(src)

    def test_uses_2x_and_can_fall_back_to_original(self):
        _, media, _ = next(WikiHTML(HTML)._iter_thumb_figures())
        src = media.get("src")
        with patch("wikipedia_figure_search.render._download_image", return_value="image") as get:
            self.assertEqual(_thumbnail_image(media, src), "image")
            get.assert_called_once_with("//upload.wikimedia.org/wikipedia/large.jpg")
        with patch("wikipedia_figure_search.render._download_image", side_effect=[OSError, "base"]) as get:
            self.assertEqual(_thumbnail_image(media, src), "base")
            self.assertEqual(get.call_args.args, (src,))

    def test_index_out_of_range_is_reported(self):
        from pathlib import Path

        with self.assertRaisesRegex(ValueError, "found 1"):
            render_figure(WikiHTML(HTML), Path("ignored.png"), index=2)
