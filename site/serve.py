"""Serve a random captioned figure from a local sample index."""
import argparse
import hashlib
import html
import json
import os
import random
import re
import subprocess
import tempfile
from threading import BoundedSemaphore
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from arena_oauth import Arena, ArenaError, ID, cookie_value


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
    args = parser.parse_args()
    renderer = args.renderer.resolve()
    if not renderer.is_file():
        parser.error('Renderer executable not found')
    client_id = os.getenv('ARENA_CLIENT_ID')
    redirect_uri = os.getenv('ARENA_REDIRECT_URI')
    try:
        arena = Arena(client_id, redirect_uri or '') if client_id or redirect_uri else None
    except ValueError as exc:
        parser.error(str(exc))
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

    assets['/figure.css'] = (
        (here.parent / 'src' / 'wikipedia_figure_search' / 'figure.css').read_bytes(), 'text/css',
    )

    class Handler(BaseHTTPRequestHandler):
        def log_request(self, code='-', size='-'):
            # Never log OAuth query parameters (including authorization codes).
            self.log_message('%s %s %s', self.command, urlsplit(self.path).path, code)

        def arena_response(self, status, data=None, *, cookie=None, location=None):
            self.close_connection = True
            body = json.dumps(data).encode('utf-8') if data is not None else b''
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('X-Content-Type-Options', 'nosniff')
            if cookie:
                self.send_header('Set-Cookie', cookie)
            if location:
                self.send_header('Location', location)
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def arena_route(self, target):
            try:
                ticket = cookie_value(self.headers.get('Cookie'))
                session = arena.session(ticket) if arena else None
                route = target.path
                query = parse_qs(target.query, max_num_fields=16)
                if self.command == 'GET' and route == '/arena/status':
                    return self.arena_response(200, {'configured': bool(arena), 'connected': bool(session)})
                if not arena:
                    raise ArenaError(503, 'Direct Are.na posting is not configured.')
                if self.command == 'GET' and route == '/arena/callback':
                    location, cookie = arena.finish(ticket, query.get('state', [''])[0], query.get('code', [''])[0])
                    return self.arena_response(303, cookie=cookie, location=location)
                if self.command == 'GET' and route == '/arena/channels':
                    if not session:
                        raise ArenaError(401, 'Connect your Are.na account first.')
                    page = query.get('page', ['1'])[0]
                    if not re.fullmatch(r'[1-9][0-9]{0,2}', page) or int(page) > 200:
                        raise ArenaError(400, 'Invalid channel page.')
                    return self.arena_response(200, arena.channels(session, int(page)))
                if self.command != 'POST' or route not in ('/arena/connect', '/arena/disconnect', '/arena/blocks'):
                    raise ArenaError(404, 'Not found.')
                if self.headers.get('Origin') != arena.origin:
                    raise ArenaError(403, 'Request must come from Figure Shuffle.')
                length = int(self.headers.get('Content-Length', '0'))
                if self.headers.get_content_type() != 'application/json' or not 0 < length <= 4096:
                    raise ArenaError(400, 'Expected a small JSON request.')
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError('Invalid body')
                if route == '/arena/disconnect':
                    return self.arena_response(200, {}, cookie=arena.disconnect(ticket))
                key = body.get('key')
                if not isinstance(key, str) or key not in by_key:
                    raise ArenaError(404, 'Figure is not available.')
                if route == '/arena/connect':
                    location, cookie = arena.begin(f'/figure/{key}')
                    return self.arena_response(200, {'url': location}, cookie=cookie)
                if not session:
                    raise ArenaError(401, 'Connect your Are.na account first.')
                data, variant, channel = payload(by_key[key]), body.get('variant'), body.get('channel')
                if type(variant) is not int or not 0 <= variant < len(data['images']):
                    raise ArenaError(400, 'Invalid image selection.')
                if not isinstance(channel, str) or not ID.fullmatch(channel):
                    raise ArenaError(400, 'Select an Are.na channel.')
                return self.arena_response(201, arena.add(session, data, variant, channel))
            except ArenaError as exc:
                cookie = arena.disconnect(ticket) if arena and exc.status == 401 else None
                return self.arena_response(exc.status, {'error': exc.message}, cookie=cookie)
            except (ValueError, UnicodeError):
                return self.arena_response(400, {'error': 'Invalid Are.na request.'})

        def do_POST(self):
            target = urlsplit(self.path)
            if target.path.startswith('/arena/'):
                return self.arena_route(target)
            self.send_error(404)

        def do_GET(self):
            target = urlsplit(self.path)
            path = target.path
            if path.startswith('/arena/'):
                return self.arena_route(target)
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
