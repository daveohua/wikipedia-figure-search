import gzip
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request

from wikipedia_figure_search.download_snapshot import SnapshotRedirect, download_dataset


class Response(io.BytesIO):
    status = 200


def snapshot():
    html = '<figure><img resource="./File:Sample.jpg" alt="Sample"></figure>'
    line = json.dumps({"name": "Sample", "article_body": {"html": html}}).encode() + b"\n"
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w:gz") as tar:
        member = tarfile.TarInfo("articles.ndjson")
        member.size = len(line)
        tar.addfile(member, io.BytesIO(line))
    return archive.getvalue()


class TestDownloadSnapshot(unittest.TestCase):
    def test_download_streams_into_gzip_dataset(self):
        with tempfile.TemporaryDirectory() as directory, patch(
            "wikipedia_figure_search.download_snapshot.build_opener"
        ) as opener:
            output = Path(directory) / "figures.ndjson.gz"
            opener.return_value.open.return_value = Response(snapshot())
            self.assertEqual(download_dataset("enwiki_namespace_0", output), 1)
            request = opener.return_value.open.call_args.args[0]
            self.assertTrue(request.full_url.endswith("/v2/snapshots/enwiki_namespace_0/download"))
            self.assertEqual(json.loads(gzip.decompress(output.read_bytes()))["file"], "File:Sample.jpg")
            self.assertEqual(list(Path(directory).iterdir()), [output])

    def test_truncated_download_never_publishes_partial_file(self):
        with tempfile.TemporaryDirectory() as directory, patch(
            "wikipedia_figure_search.download_snapshot.build_opener"
        ) as opener:
            opener.return_value.open.return_value = Response(snapshot()[:-5])
            with self.assertRaises(EOFError):
                download_dataset("enwiki_namespace_0", Path(directory) / "out.ndjson")
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_redirect_does_not_forward_bearer_token(self):
        request = Request("https://api.enterprise.wikimedia.com/download")
        request.add_header("Authorization", "Bearer test")
        handler = SnapshotRedirect()
        redirected = handler.redirect_request(request, None, 307, "", {}, "https://example.com/asset")
        self.assertIsNone(redirected.get_header("Authorization"))
        with self.assertRaises(ValueError):
            handler.redirect_request(request, None, 307, "", {}, "http://example.com/asset")
