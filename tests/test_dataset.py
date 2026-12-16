import gzip
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from wikipedia_figure_search.dataset import write_dataset
from wikipedia_figure_search.parse_wiki import WikiHTML

ARTICLE = """
<title>HTML title</title>
<section data-mw-section-id="0"><p>A lead paragraph.</p></section>
<figure typeof="mw:File/Thumb">
  <img resource="./File:Café.jpg" alt="Café">
  <figcaption>First line.<br>Second line.</figcaption>
</figure>
<img resource="./File:Inline.jpg">
<figure typeof="mw:File/Frame">
  <img resource="./File:Frame.jpg">
</figure>
<ul class="gallery">
  <li class="gallerybox">
    <div class="thumb"><figure typeof="mw:File/Frameless">
      <img resource="./File:Gallery.jpg" alt="">
    </figure></div>
    <div class="gallerytext">Gallery caption.</div>
  </li>
</ul>
"""


def article_line(**kwargs):
    return json.dumps({"article_body": {"html": ARTICLE}, **kwargs}).encode() + b"\n"


def add_member(archive, name, data):
    member = tarfile.TarInfo(name)
    member.size = len(data)
    archive.addfile(member, io.BytesIO(data))


class TestDataset(unittest.TestCase):
    def test_tarball_streams_multiple_shards_and_uses_snapshot_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            archive_path = Path(temp) / "snapshot.tar.gz"
            with tarfile.open(archive_path, "w:gz") as archive:
                add_member(archive, "README.txt", b"ignore me")
                add_member(archive, "shards/first.ndjson", article_line(name="Cafés", abstract="Snapshot abstract."))
                add_member(archive, "shards/second.json", b"{}\n\n" + article_line())

            output = io.StringIO()
            self.assertEqual(write_dataset([archive_path], output), 6)

        rows = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([row["file"] for row in rows], ["File:Café.jpg", "File:Frame.jpg", "File:Gallery.jpg"] * 2)
        self.assertEqual(rows[0]["title"], "Cafés")
        self.assertEqual(rows[0]["alt"], "Café")
        self.assertEqual(rows[0]["abstract"], "Snapshot abstract.")
        self.assertIsNone(rows[1]["caption"])
        self.assertEqual(rows[2]["caption"], "Gallery caption.")
        self.assertEqual(rows[2]["alt"], "")
        self.assertEqual(rows[3]["title"], "HTML title")
        self.assertEqual(rows[3]["abstract"], "A lead paragraph.")

    def test_gzipped_shard_and_html_inputs_can_be_combined(self):
        with tempfile.TemporaryDirectory() as temp:
            shard = Path(temp) / "shard.jsonl.gz"
            html = Path(temp) / "article.html"
            shard.write_bytes(gzip.compress(article_line(name="Snapshot article")))
            html.write_text(ARTICLE, encoding="utf-8")
            output = io.StringIO()
            self.assertEqual(write_dataset([shard, html], output, thumbnails_only=True), 2)
        rows = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([row["title"] for row in rows], ["Snapshot article", "HTML title"])
        self.assertTrue(all(row["file"] == "File:Café.jpg" for row in rows))

    def test_snapshot_export_matches_article_parser(self):
        # Include inline caption markup, refs, and a gallery with a nested figure.
        html = ARTICLE.replace(
            "Gallery caption.", '<i>Gallery</i> caption.<sup class="reference">[1]</sup>'
        )
        for raw in (html, json.dumps(html)):
            for thumbnails_only in (False, True):
                with self.subTest(escaped=raw != html, thumbnails_only=thumbnails_only):
                    expected = list(WikiHTML(raw, title="Snapshot").iter_figures(
                        abstract="From snapshot.", thumbnails_only=thumbnails_only
                    ))
                    self.assertEqual(list(WikiHTML.iter_article_figures(
                        raw, title="Snapshot", abstract="From snapshot.",
                        thumbnails_only=thumbnails_only,
                    )), expected)

    def test_article_without_candidates_skips_dom_parse(self):
        with patch("wikipedia_figure_search.parse_wiki.parse_document") as parse:
            self.assertEqual(list(WikiHTML.iter_article_figures("<p>Just prose</p>")), [])
            parse.assert_not_called()

    def test_parallel_rows_match_serial_and_keep_article_order(self):
        with tempfile.TemporaryDirectory() as temp:
            shard = Path(temp) / "shard.ndjson"
            shard.write_bytes(b"".join(
                article_line(name=f"Article {i}", abstract="Snapshot lead" if i % 2 else None)
                for i in range(40)
            ))
            serial, parallel = io.StringIO(), io.StringIO()
            self.assertEqual(write_dataset([shard], serial), 120)
            self.assertEqual(write_dataset([shard], parallel, workers=2), 120)
            self.assertEqual(parallel.getvalue(), serial.getvalue())

    def test_invalid_record_reports_member_and_line(self):
        with tempfile.TemporaryDirectory() as temp:
            archive_path = Path(temp) / "bad.tar.gz"
            with tarfile.open(archive_path, "w:gz") as archive:
                add_member(archive, "broken.ndjson", b"\nnot json\n")
            with self.assertRaisesRegex(ValueError, r"bad\.tar\.gz:broken\.ndjson:2:"):
                write_dataset([archive_path], io.StringIO())
