"""Download a Wikimedia Enterprise snapshot and stream its figures to NDJSON."""

import argparse
import gzip
import io
import os
import re
import sys
import tarfile
import tempfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from wikipedia_figure_search.dataset import read_archive, write_articles

API = "https://api.enterprise.wikimedia.com"


class SnapshotRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if url.scheme != "https" or url.username is not None:
            raise ValueError("Snapshot download redirected to an unsafe URL")
        redirect = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirect is not None:
            redirect.remove_header("Authorization")
        return redirect


def download_dataset(identifier: str, output: Path, *, api: str = API,
                     token_file: Path | None = None, thumbnails_only: bool = False,
                     chunk: str | None = None, workers: int = 1) -> int:
    if workers < 1:
        raise ValueError("Worker count must be at least 1")
    if not re.fullmatch(r"[a-z0-9_-]+", identifier):
        raise ValueError("Invalid snapshot identifier")
    url = urlsplit(api)
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or url.path not in ("", "/") or url.query or url.fragment):
        raise ValueError("API base URL must be an HTTPS origin")
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite {output}")
    route = f"/v2/snapshots/{identifier}"
    if chunk is not None:
        if not re.fullmatch(rf"{identifier}_chunk_[0-9]+", chunk):
            raise ValueError("Invalid chunk identifier for this snapshot")
        route += f"/chunks/{chunk}"
    request = Request(f"{api.rstrip('/')}{route}/download")
    request.add_header("User-Agent", "WikipediaFigureSearch/0.1 (https://github.com/daveohua/wikipedia-figure-search)")
    if token_file is not None:
        if api.rstrip("/") != API:
            raise ValueError("Use either the official API with a token file or a credential-injecting proxy")
        token = token_file.read_text(encoding="utf-8").strip()
        if not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", token):
            raise ValueError("Token file must contain only a bearer token")
        request.add_unredirected_header("Authorization", f"Bearer {token}")

    def progress(articles: int, figures: int) -> None:
        if articles % 25_000 == 0:
            print(f"Processed {articles:,} articles; wrote {figures:,} figures", file=sys.stderr, flush=True)

    opener = build_opener(SnapshotRedirect())
    temp_path = None
    try:
        with opener.open(request, timeout=120) as response:
            if response.status != 200:
                raise ValueError(f"Expected complete snapshot (HTTP 200), got HTTP {response.status}")
            with gzip.GzipFile(fileobj=response) as stream, tempfile.NamedTemporaryFile(
                dir=output.parent, prefix=f".{output.name}.", suffix=".partial", delete=False,
            ) as temp:
                temp_path = Path(temp.name)
                target = gzip.open(temp, "wt", encoding="utf-8", compresslevel=3) if output.name.endswith(".gz") else None
                if target is None:
                    target = io.TextIOWrapper(temp, encoding="utf-8", newline="\n")
                with target:
                    count = write_articles(read_archive(stream, identifier), target, source=identifier,
                                           thumbnails_only=thumbnails_only, progress=progress, workers=workers)
                    # Read through the gzip trailer; tar can stop before verifying it.
                    while stream.read(1024 * 1024):
                        pass
        os.link(temp_path, output)
        return count
    except HTTPError as exc:
        exc.close()
        raise ValueError(f"Snapshot download failed (HTTP {exc.code}); check API access and integration approval") from None
    except URLError:
        raise ValueError("Could not connect to the snapshot download endpoint") from None
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("identifier", nargs="?", default="enwiki_namespace_0")
    parser.add_argument("-o", "--output", type=Path, required=True, help="New .ndjson or .ndjson.gz file")
    parser.add_argument("--api-base", default=API, help="Optional credential-injecting HTTPS proxy origin")
    parser.add_argument("--token-file", type=Path, help="Private file containing a bearer token for the official API")
    parser.add_argument("--chunk", help="Download one chunk instead of the full snapshot")
    parser.add_argument("--thumbnails-only", action="store_true")
    parser.add_argument("--workers", type=int, default=1, help="Number of parser processes")
    args = parser.parse_args()
    try:
        count = download_dataset(args.identifier, args.output, api=args.api_base,
                                 token_file=args.token_file, thumbnails_only=args.thumbnails_only,
                                 chunk=args.chunk, workers=args.workers)
    except (OSError, ValueError, EOFError, tarfile.TarError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(f"Wrote {count:,} figure records to {args.output}", file=sys.stderr)
