"""Serve a random captioned figure from a local sample index."""
import argparse
import hashlib
import html
import json
import random
import re
import subprocess
import tempfile
from threading import BoundedSemaphore
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlsplit


def feature_page(template, *, feedback=False, topic=False):
    """Reveal opted-in placeholder controls; keep unfinished features hidden by default."""
    for name, enabled in (('feedback', feedback), ('topic', topic)):
        marker = f'data-feature="{name}" hidden'.encode()
        if template.count(marker) != 1:
            raise ValueError(f'Missing or duplicate feature marker: {name}')
        if enabled:
            template = template.replace(marker, f'data-feature="{name}"'.encode(), 1)
    return template


def figure_key(row):
    # Content IDs keep permalinks intact when index rows are reordered.
    content = json.dumps(row, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(content).hexdigest()[:24]


def figure_page(template, data):
    title = html.escape(data['title'] or data['filename'])
    caption = html.escape(data['caption'])
    image = html.escape(data['images'][0][0])
    metadata = (
        f'<title>{title} · Figure Shuffle</title>\n'
        f'<meta property="og:title" content="{title}">\n'
        f'<meta property="og:description" content="{caption}">\n'
        f'<meta property="og:image" content="{image}">'
    )
    return template.replace(b'<title>Figure Shuffle</title>', metadata.encode('utf-8'), 1)


def figure_payload(row, index, key):
    title, filename, caption, alt = row
    name = filename.replace(' ', '_')
    slug = quote(name, safe='')
    digest = hashlib.md5(name.encode(), usedforsecurity=False).hexdigest()
    path = f'{digest[0]}/{digest[:2]}/{slug}'
    urls = []
    for project in ('commons', 'en'):
        base = f'https://upload.wikimedia.org/wikipedia/{project}'
        wiki = 'commons.wikimedia.org' if project == 'commons' else 'en.wikipedia.org'
        suffix = '.png' if name.lower().endswith(('.svg', '.tiff', '.tif')) else ''
        file_url = f'https://{wiki}/wiki/File:{slug}'
        urls.append([f'{base}/thumb/{path}/500px-{slug}{suffix}', file_url])
        if not suffix:
            urls.append([f'{base}/{path}', file_url])
    return dict(id=index, permalink=f'/figure/{key}', title=title, filename=filename, caption=caption, alt=alt,
                article='https://en.wikipedia.org/wiki/' + quote(title.replace(' ', '_'), safe='') if title else None,
                images=urls)


def render_png(renderer, index, data, variant):
    image, _ = data['images'][variant]
    resource = './File:' + quote(data['filename'].replace(' ', '_'), safe='')
    fragment = (
        '<meta charset="utf-8"><figure typeof="mw:File/Thumb">'
        f'<img resource="{resource}" src="{html.escape(image)}" width="330"'
        f' alt="{html.escape(data["alt"] or "")}">'
        f'<figcaption>{html.escape(data["caption"])}</figcaption></figure>'
    )
    with tempfile.TemporaryDirectory(prefix='figure-shuffle-') as directory:
        source = Path(directory) / 'figure.html'
        output = Path(directory) / f'wikipedia-figure-{index}.png'
        source.write_text(fragment, encoding='utf-8')
        subprocess.run([renderer, source, '-o', output], check=True, timeout=35,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return output.read_bytes(), output.name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('index', type=Path)
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--renderer', type=Path, required=True, help='Path to wikipedia-figure-render')
    parser.add_argument('--show-feedback-controls', action='store_true',
                        help='Show unfinished more/less feedback buttons')
    parser.add_argument('--show-topic-controls', action='store_true',
                        help='Show unfinished topic search controls')
    args = parser.parse_args()
    renderer = args.renderer.resolve()
    if not renderer.is_file():
        parser.error('Renderer executable not found')
    render_slots = BoundedSemaphore(2)
    rows = json.loads(args.index.read_text(encoding='utf-8'))
    if not rows:
        parser.error('The figure index is empty')
    keys = [figure_key(row) for row in rows]
    by_key = {key: i for i, key in enumerate(keys)}

    def payload(index):
        data = figure_payload(rows[index], index, keys[index])
        data['count'] = len(rows)
        return data

    here = Path(__file__).parent
    assets = {route: ((here / name).read_bytes(), mime) for route, name, mime in (
        ('/', 'index.html', 'text/html'), ('/site.css', 'site.css', 'text/css'),
        ('/site.js', 'site.js', 'text/javascript'),
    )}

    assets['/'] = (feature_page(assets['/'][0], feedback=args.show_feedback_controls,
                               topic=args.show_topic_controls), 'text/html')
    assets['/figure.css'] = (
        (here.parent / 'src' / 'wikipedia_figure_search' / 'figure.css').read_bytes(), 'text/css',
    )

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path).path
            download = re.fullmatch(r'/download/([0-9]{1,8})/([0-9])', path)
            figure = re.fullmatch(r'(/api)?/figure/([a-f0-9]{24})', path)
            attachment = None
            if download:
                index, variant = map(int, download.groups())
                if index >= len(rows):
                    return self.send_error(404)
                data = payload(index)
                if variant >= len(data['images']):
                    return self.send_error(404)
                if not render_slots.acquire(blocking=False):
                    return self.send_error(503, 'Renderer busy; please retry')
                try:
                    body, attachment = render_png(renderer, index, data, variant)
                except (OSError, subprocess.SubprocessError):
                    return self.send_error(502, 'Could not render this figure')
                finally:
                    render_slots.release()
                mime = 'image/png'
            elif path == '/api/random':
                index = random.randrange(len(rows))
                body, mime = json.dumps(payload(index)).encode(), 'application/json'
            elif figure:
                index = by_key.get(figure[2])
                if index is None:
                    return self.send_error(404)
                data = payload(index)
                if figure[1]:
                    body, mime = json.dumps(data).encode(), 'application/json'
                else:
                    body, mime = figure_page(assets['/'][0], data), 'text/html'
            elif path in assets:
                body, mime = assets[path]
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type', mime if attachment else f'{mime}; charset=utf-8')
            if attachment:
                self.send_header('Content-Disposition', f'attachment; filename="{attachment}"')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', "default-src 'self'; img-src https://upload.wikimedia.org; object-src 'none'; base-uri 'none'")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    ThreadingHTTPServer(('0.0.0.0', args.port), Handler).serve_forever()


if __name__ == '__main__':
    main()
