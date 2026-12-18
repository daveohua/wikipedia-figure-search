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

**Share to X** uses a direct link to the displayed figure. Permalinks are
content-based and stay stable when the catalog is reordered, as long as the
figure and its metadata are still present. If hosted behind authentication,
recipients need access and social crawlers cannot fetch the preview.
