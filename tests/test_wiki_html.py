import json
import unittest

from wikipedia_figure_search.parse_wiki import WikiHTML


ARTICLE = """<!DOCTYPE html>
<html lang="en">
<head><title>Example &amp; friends</title></head>
<body>
<section data-mw-section-id="0">
  <div class="hatnote"><p>Not lead prose.</p></div>
  <p><style>.hidden { color: red; }</style></p>
  <p><b>Examples</b> are <a href="./Illustration">illustrations</a>.<sup
    typeof="mw:Extension/ref">[1]</sup></p>
  <p>They can contain &quot;quotes&quot; &amp; Unicode.</p>
  <figure typeof="mw:File/Frameless">
    <img resource="./File:Not_a_thumb.jpg">
  </figure>
</section>
<section data-mw-section-id="1">
  <p>This is not part of the lead.</p>
  <figure typeof="mw:File/Thumb mw:ExpandedAttrs">
    <a href="./Somewhere_else"><img resource="./File:Caf%C3%A9_view.jpg"
       src="//example.org/220px-preview.jpg" alt="View &amp; skyline"></a>
    <figcaption>A <i>café</i>, at night.<sup class="reference">[2]</sup></figcaption>
  </figure>
  <figure typeof="mw:Image/Thumb">
    <a class="mw-file-description" href="File:Second.jpg"><img alt=""></a>
  </figure>
  <figure typeof="mw:File/Thumb">
    <span><video resource="./File:Clip.webm"></video></span>
    <figcaption>A clip.</figcaption>
  </figure>
  <figure typeof="mw:File/Thumb"><img src="//example.org/unknown.jpg"></figure>
</section>
</body>
</html>"""


class TestWikiHTML(unittest.TestCase):
    def test_extracts_thumbnails_and_lead(self):
        abstract = 'Examples are illustrations.\n\nThey can contain "quotes" & Unicode.'
        self.assertEqual(WikiHTML(ARTICLE).get_thumb_images(), [
            {
                "title": "Example & friends",
                "file": "File:Café view.jpg",
                "caption": "A café, at night.",
                "alt": "View & skyline",
                "abstract": abstract,
            },
            {
                "title": "Example & friends",
                "file": "File:Second.jpg",
                "caption": None,
                "alt": "",
                "abstract": abstract,
            },
            {
                "title": "Example & friends",
                "file": "File:Clip.webm",
                "caption": "A clip.",
                "alt": None,
                "abstract": abstract,
            },
        ])

    def test_json_escaped_html(self):
        expected = WikiHTML(ARTICLE).get_thumb_images()
        quoted = json.dumps(ARTICLE)
        escaped = quoted[1:-1]
        for html in (quoted, escaped, escaped.replace(r"html>\n<html", "html><html", 1)):
            with self.subTest(quoted=html.startswith('"')):
                self.assertEqual(WikiHTML(html).get_thumb_images(), expected)

    def test_absent_lead_does_not_use_other_sections(self):
        html = """
        <section data-mw-section-id="1"><p>Not the lead.</p>
          <figure typeof="mw:File/Thumb"><img resource="./File:Image.png"></figure>
        </section>
        """
        self.assertIsNone(WikiHTML(html).get_thumb_images()[0]["abstract"])

    def test_empty_document(self):
        article = WikiHTML("\n")
        self.assertIsNone(article.title)
        self.assertIsNone(article.get_abstract())
        self.assertIsNone(article.get_thumb_images())

    def test_string_input_preserves_unicode_despite_declared_encoding(self):
        article = WikiHTML('<meta charset="windows-1252"><title>Café 鹿</title>')
        self.assertEqual(article.title, "Café 鹿")

    def test_no_thumbnails_returns_none(self):
        self.assertIsNone(WikiHTML('<p><img resource="./File:Inline.jpg"></p>').get_thumb_images())
