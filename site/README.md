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

## Direct Are.na posting

Register a public OAuth client in [Are.na applications](https://www.are.na/oauth/applications).
Set the callback to `https://YOUR-FIGURE-SHUFFLE-HOST/arena/callback` and set
`ARENA_CLIENT_ID` and `ARENA_REDIRECT_URI` in the server's environment. No
client secret is needed. The deployed callback is
`https://wikipedia-figure-dev.exe.xyz/arena/callback`.

Users authorize their own account with the Are.na `write` scope. Figure
Shuffle keeps tokens in server memory for up to eight hours and discards the
local connection on disconnect or server restart. Users can revoke the app's
permission in Are.na. With no OAuth app configured, users can still copy the
image URL for manual posting. See the [Are.na API documentation](https://www.are.na/developers/explore/authentication/post-token).
