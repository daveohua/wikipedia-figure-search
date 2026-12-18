# Figure Shuffle

A small browser for random captioned figures from an NDJSON export. It uses a
sample index rather than loading the full snapshot into memory. Images are
loaded from Wikimedia; the app links to the article and image credit page.

```sh
python3 site/build_index.py figures.ndjson.gz figures.json
uv sync --extra render
uv run --extra render playwright install chromium
python3 site/serve.py figures.json --port 8000 --renderer .venv/bin/wikipedia-figure-render
```

Figure links are content-based and stay stable when the catalog is reordered,
as long as the figure and its metadata are still present.

## Unfinished controls

The feedback buttons and topic form are hidden by default. To preview their
placeholder UI, add `--show-feedback-controls` and/or `--show-topic-controls`
to the server command. These flags only reveal the controls; they do not make
feedback or topic search functional.
