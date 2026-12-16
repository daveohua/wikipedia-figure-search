"""Stream figures from a Wikimedia Enterprise HTML snapshot into NDJSON."""

import argparse
import gzip
import json
import sys
import tarfile
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from itertools import islice
from multiprocessing import get_context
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


def read_archive(stream: BinaryIO, source: str) -> Iterator[tuple[str, str | None, str | None]]:
    """Read article records from a tar stream without extracting files."""
    found = False
    with tarfile.open(fileobj=stream, mode="r|*", stream=True) as archive:
        for member in archive:
            if not member.isfile() or not member.name.lower().endswith(RECORD_SUFFIXES):
                continue
            member_stream = archive.extractfile(member)
            if member_stream is not None:
                found = True
                with member_stream:
                    yield from _read_records(member_stream, f"{source}:{member.name}")
    if not found:
        raise ValueError(f"{source}: archive contains no NDJSON members")


def _read_articles(path: Path) -> Iterator[tuple[str, str | None, str | None]]:
    name = path.name.lower()
    if name.endswith(ARCHIVE_SUFFIXES):
        with path.open("rb") as stream:
            yield from read_archive(stream, str(path))
    elif name.removesuffix(".gz").endswith(RECORD_SUFFIXES):
        opener = gzip.open if name.endswith(".gz") else open
        with opener(path, "rb") as stream:
            yield from _read_records(stream, str(path))
    elif name.endswith(HTML_SUFFIXES):
        yield path.read_text(encoding="utf-8"), None, None
    else:
        raise ValueError(f"{path}: expected a snapshot tarball, NDJSON shard, or HTML file")


Article = tuple[str, str | None, str | None]


def _encode_article(article: Article, thumbnails_only: bool) -> list[str]:
    html, title, abstract = article
    return [
        json.dumps(figure, ensure_ascii=False) + "\n"
        for figure in WikiHTML.iter_article_figures(
            html, title=title, abstract=abstract, thumbnails_only=thumbnails_only
        )
    ]


def _encode_batch(batch: list[Article], thumbnails_only: bool) -> list[list[str]]:
    return [_encode_article(article, thumbnails_only) for article in batch]


def _encoded_articles(
    articles: Iterable[Article], thumbnails_only: bool, workers: int
) -> Iterator[list[str]]:
    if workers < 1:
        raise ValueError("Worker count must be at least 1")
    if workers == 1:
        for article in articles:
            yield _encode_article(article, thumbnails_only)
        return
    # Submit bounded batches and consume them in order, even if workers finish out of order.
    with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
        remaining = iter(articles)
        pending = deque()
        try:
            while batch := list(islice(remaining, 16)):
                pending.append(pool.submit(_encode_batch, batch, thumbnails_only))
                if len(pending) >= 2 * workers:
                    yield from pending.popleft().result()
            while pending:
                yield from pending.popleft().result()
        finally:
            for future in pending:
                future.cancel()


def write_articles(
    articles: Iterable[Article],
    output: TextIO,
    *,
    source: str,
    thumbnails_only: bool = False,
    progress: Callable[[int, int], None] | None = None,
    workers: int = 1,
) -> int:
    count = article_count = 0
    for article_count, lines in enumerate(_encoded_articles(articles, thumbnails_only, workers), 1):
        output.writelines(lines)
        count += len(lines)
        if progress is not None:
            progress(article_count, count)
    if not article_count:
        raise ValueError(f"{source}: no records with article_body.html")
    return count


def write_dataset(
    snapshots: Iterable[Path], output: TextIO, *, thumbnails_only: bool = False, workers: int = 1
) -> int:
    """Write one JSON object per figure and return the number of records."""
    return sum(
        write_articles(_read_articles(path), output, source=str(path),
                       thumbnails_only=thumbnails_only, workers=workers)
        for path in snapshots
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", nargs="+", type=Path, metavar="SNAPSHOT")
    parser.add_argument("-o", "--output", type=Path, help="New NDJSON file (default: stdout)")
    parser.add_argument("--thumbnails-only", action="store_true", help="Exclude non-thumbnail figures")
    parser.add_argument("--workers", type=int, default=1, help="Number of parser processes")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    try:
        destination = (
            args.output.open("x", encoding="utf-8", newline="\n")
            if args.output is not None else nullcontext(sys.stdout)
        )
        with destination as output:
            count = write_dataset(args.snapshots, output, thumbnails_only=args.thumbnails_only, workers=args.workers)
    except (OSError, ValueError, EOFError, tarfile.TarError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(f"Wrote {count:,} figure records.", file=sys.stderr)
