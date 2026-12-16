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
