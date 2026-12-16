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
