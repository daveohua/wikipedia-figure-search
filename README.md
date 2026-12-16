# Wikipedia figure search

Extract thumbnail figures from a Wikipedia Parsoid HTML article:

```sh
uv run wikipedia-figure-search --html article.html
```

Use `WikiHTML.from_file("article.html")` or `WikiHTML(html_string)` from Python,
then call `get_thumb_images()`. The parser accepts raw HTML and JSON-escaped HTML
(with or without enclosing quotes). Each thumbnail record has `title`, `file`
(the `File:` page name, not the thumbnail URL), `caption`, `alt`, and `abstract`.
The abstract is the plain text of the article's lead paragraphs, with citation
markers removed. Missing fields are `None`; an explicitly empty `alt` stays
empty. Articles with no identifiable thumbnails return `None`.

Without `--html`, the command still reads Wikitext from `wiki.xml`.

## Save a figure as a PNG

```sh
uv run --extra render playwright install chromium
uv run --extra render wikipedia-figure-render article.html --index 1 -o figure.png
```

`--index` selects the thumbnail in article order (starting at 1), and defaults
to the first. The script uses the thumbnail or video poster referenced by the
article, so it needs access to Wikimedia's media servers. Chromium captures
just the figure and caption, with a light Wikipedia Vector-style frame.

## Export a Wikipedia HTML snapshot to NDJSON

Download a Wikimedia Enterprise **HTML** snapshot (not an XML/Wikitext dump),
then run:

```sh
uv run wikipedia-figure-dataset enwiki_namespace_0.tar.gz -o figures.ndjson
```

You can pass multiple snapshot chunks, extracted article NDJSON shards (plain
or gzipped), or individual Parsoid `.html` files. The command reads one article
at a time without unpacking the tarball to disk. It writes one UTF-8 JSON object
per file-backed block figure or gallery item, including `title`, `file`,
`caption`, `alt`, and `abstract`. The snapshot abstract takes precedence over
the article lead when present. Inline images are excluded. Use
`--thumbnails-only` to match `get_thumb_images()`.

Without `-o`, data goes to stdout and the record count goes to stderr. `-o`
creates a new file; the script won't overwrite an existing one. If a run
fails, the output may contain records written before the error.

### Download and export in one step

```sh
uv run wikipedia-figure-download enwiki_namespace_0 \
  --api-base https://YOUR-WIKIMEDIA-PROXY \
  -o enwiki-figures.ndjson.gz
```

Use a credential-injecting proxy with `--api-base`, or omit that option and
use `--token-file /path/to/private-token` with the official API. The command
streams the archive without storing a copy, reports progress on stderr, and
only publishes the output path after a successful run. Choose `.ndjson` for
plain output or `.ndjson.gz` for compressed output. To process a smaller unit
or retry it independently, pass a chunk identifier such as
`--chunk enwiki_namespace_0_chunk_0`.

Both dataset commands accept `--workers N` to run figure extraction in `N`
processes. Output remains in article order, and the reader keeps only a bounded
number of batches in flight. The default is one worker; try two or more and
measure on a representative input, since the archive reader still runs serially.
