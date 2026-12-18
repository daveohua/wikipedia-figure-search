"""Serve a random captioned figure from a local sample index."""
import argparse
import hashlib
import json
import random
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlsplit


def figure_payload(row, index):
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
    return dict(id=index, title=title, filename=filename, caption=caption, alt=alt,
                article='https://en.wikipedia.org/wiki/' + quote(title.replace(' ', '_'), safe='') if title else None,
                images=urls)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('index', type=Path)
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    rows = json.loads(args.index.read_text(encoding='utf-8'))
    if not rows:
        parser.error('The figure index is empty')
    here = Path(__file__).parent
    assets = {route: ((here / name).read_bytes(), mime) for route, name, mime in (
        ('/', 'index.html', 'text/html'), ('/site.css', 'site.css', 'text/css'),
        ('/site.js', 'site.js', 'text/javascript'),
    )}

    assets['/figure.css'] = (
        (here.parent / 'src' / 'wikipedia_figure_search' / 'figure.css').read_bytes(), 'text/css',
    )

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path).path
            if path == '/api/random':
                index = random.randrange(len(rows))
                data = figure_payload(rows[index], index)
                data['count'] = len(rows)
                body, mime = json.dumps(data).encode(), 'application/json'
            elif path in assets:
                body, mime = assets[path]
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type', f'{mime}; charset=utf-8')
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
