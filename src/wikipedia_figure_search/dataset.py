"""Stream figures from a Wikimedia Enterprise HTML snapshot into NDJSON."""

import argparse
import gzip
import json
import sys
import tarfile
from collections.abc import Iterable, Iterator
from contextlib import nullcontext
from pathlib import Path
from typing import BinaryIO, TextIO

from wikipedia_figure_search.parse_wiki import WikiHTML

RECORD_SUFFIXES = (".ndjson", ".jsonl", ".json")
ARCHIVE_SUFFIXES = (".tar.gz", ".tgz", ".tar")
HTML_SUFFIXES = (".html", ".htm")


def _read_records(
    stream: BinaryIO, source: str
) -> Iterator[tuple[str, str | None, str | None]]:
    for line_number, line in enumerate(stream, 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
            if not isinstance(record, dict):
                raise ValueError("expected an article object")
            body = record.get("article_body")
            if body is None:
                continue
            if not isinstance(body, dict):
                raise ValueError("expected an article_body object")
            html = body.get("html")
            if html is None or html == "":
                continue
            if not isinstance(html, str):
                raise ValueError("article_body.html must be a string")
            title = record.get("name")
            abstract = record.get("abstract")
            yield (
                html,
                title if isinstance(title, str) else None,
                (abstract.strip() or None) if isinstance(abstract, str) else None,
            )
        except ValueError as exc:
            raise ValueError(f"{source}:{line_number}: {exc}") from exc


def _read_articles(path: Path) -> Iterator[tuple[str, str | None, str | None]]:
    name = path.name.lower()
    if name.endswith(ARCHIVE_SUFFIXES):
        found = False
        with tarfile.open(path, "r|*", stream=True) as archive:
            for member in archive:
                if not member.isfile() or not member.name.lower().endswith(RECORD_SUFFIXES):
                    continue
                stream = archive.extractfile(member)
                if stream is not None:
                    found = True
                    with stream:
                        yield from _read_records(stream, f"{path}:{member.name}")
        if not found:
            raise ValueError(f"{path}: archive contains no NDJSON members")
    elif name.removesuffix(".gz").endswith(RECORD_SUFFIXES):
        opener = gzip.open if name.endswith(".gz") else open
        with opener(path, "rb") as stream:
            yield from _read_records(stream, str(path))
    elif name.endswith(HTML_SUFFIXES):
        yield path.read_text(encoding="utf-8"), None, None
    else:
        raise ValueError(f"{path}: expected a snapshot tarball, NDJSON shard, or HTML file")


def write_dataset(
    snapshots: Iterable[Path], output: TextIO, *, thumbnails_only: bool = False
) -> int:
    """Write one JSON object per figure and return the number of records."""
    count = 0
    for path in snapshots:
        has_html = False
        for html, title, abstract in _read_articles(path):
            has_html = True
            article = WikiHTML(html, title=title)
            for figure in article.iter_figures(thumbnails_only=thumbnails_only, abstract=abstract):
                output.write(json.dumps(figure, ensure_ascii=False) + "\n")
                count += 1
        if not has_html:
            raise ValueError(f"{path}: no records with article_body.html")
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", nargs="+", type=Path, metavar="SNAPSHOT")
    parser.add_argument("-o", "--output", type=Path, help="New NDJSON file (default: stdout)")
    parser.add_argument("--thumbnails-only", action="store_true", help="Exclude non-thumbnail figures")
    args = parser.parse_args()
    try:
        destination = (
            args.output.open("x", encoding="utf-8", newline="\n")
            if args.output is not None else nullcontext(sys.stdout)
        )
        with destination as output:
            count = write_dataset(args.snapshots, output, thumbnails_only=args.thumbnails_only)
    except (OSError, ValueError, EOFError, tarfile.TarError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(f"Wrote {count:,} figure records.", file=sys.stderr)
