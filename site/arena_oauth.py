"""Server-side Are.na OAuth sessions. Tokens never go to the browser or disk."""
import base64
import hashlib
import json
import re
import secrets
import time
from collections import OrderedDict
from http.cookies import SimpleCookie, CookieError
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = 'https://api.are.na/v3'
AUTHORIZE = 'https://www.are.na/oauth/authorize'
COOKIE = '__Host-figure-arena'
PENDING_TTL = 600
SESSION_TTL = 8 * 3600
ID = re.compile(r'[1-9][0-9]{0,14}')


class ArenaError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request_api(path, *, token=None, form=None, body=None):
    req = Request(API + path, headers={'Accept': 'application/json'})
    if token:
        req.add_unredirected_header('Authorization', f'Bearer {token}')
    if form is not None:
        req.data = urlencode(form).encode('ascii')
        req.add_header('Content-Type', 'application/x-www-form-urlencoded')
    if body is not None:
        req.data = json.dumps(body).encode('utf-8')
        req.add_header('Content-Type', 'application/json')
    try:
        with build_opener(NoRedirect()).open(req, timeout=15) as response:
            data = response.read(3_000_001)
        if len(data) > 3_000_000:
            raise ValueError('Oversized API response')
        result = json.loads(data)
        if not isinstance(result, dict):
            raise ValueError('Invalid API response')
        return result
    except HTTPError as exc:
        exc.close()
        status = exc.code
        if status == 401:
            raise ArenaError(401, 'Reconnect your Are.na account and try again.') from None
        if status in (403, 404, 422):
            raise ArenaError(422, 'Are.na rejected the request. Check channel permissions and try again.') from None
        if status == 429:
            raise ArenaError(429, 'Are.na is rate limiting requests. Try again in a moment.') from None
        raise ArenaError(502, 'Are.na could not complete the request.') from None
    except (OSError, ValueError, URLError):
        raise ArenaError(502, 'Are.na could not complete the request.') from None


def cookie_header(value, age):
    return f'{COOKIE}={value}; Path=/; Max-Age={age}; Secure; HttpOnly; SameSite=Lax'


def cookie_value(header):
    try:
        item = SimpleCookie(header or '').get(COOKIE)
        return item.value if item else ''
    except CookieError:
        return ''


class Arena:
    def __init__(self, client_id, redirect_uri):
        url = urlsplit(redirect_uri)
        if (not client_id or url.scheme != 'https' or not url.hostname or url.username is not None
                or url.path != '/arena/callback' or url.query or url.fragment):
            raise ValueError('Set ARENA_CLIENT_ID and an HTTPS ARENA_REDIRECT_URI ending in /arena/callback')
        self.client_id = client_id
        self.redirect_uri = redirect_uri
        self.origin = f'{url.scheme}://{url.netloc}'
        self.pending, self.sessions = OrderedDict(), OrderedDict()
        self.lock = Lock()

    def _put(self, store, key, payload, age):
        with self.lock:
            while store and (len(store) >= 1024 or next(iter(store.values()))[0] <= time.monotonic()):
                store.popitem(last=False)
            store[key] = (time.monotonic() + age, payload)

    def _get(self, store, key, consume=False):
        with self.lock:
            expiry, payload = store.get(key, (0, None))
            if consume or (payload and expiry <= time.monotonic()):
                store.pop(key, None)
            return payload if expiry > time.monotonic() else None

    def begin(self, figure_path):
        ticket = secrets.token_urlsafe(32)
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest()).rstrip(b'=').decode('ascii')
        self._put(self.pending, ticket, (state, verifier, figure_path), PENDING_TTL)
        query = urlencode(dict(client_id=self.client_id, redirect_uri=self.redirect_uri,
                               response_type='code', scope='write', state=state,
                               code_challenge=challenge, code_challenge_method='S256'))
        return AUTHORIZE + '?' + query, cookie_header(ticket, PENDING_TTL)

    def finish(self, ticket, state, code):
        pending = self._get(self.pending, ticket, consume=True)
        if not pending or not state.isascii() or not secrets.compare_digest(pending[0], state):
            raise ArenaError(400, 'Invalid or expired Are.na sign-in. Open Figure Shuffle and try again.')
        _, verifier, figure_path = pending
        if not code:
            return figure_path + '?arena=cancelled', cookie_header('', 0)
        try:
            grant = request_api('/oauth/token', form=dict(grant_type='authorization_code',
                                code=code, code_verifier=verifier, client_id=self.client_id,
                                redirect_uri=self.redirect_uri))
            token = grant.get('access_token')
            if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9._~+/=-]+', token):
                raise ArenaError(502, 'Are.na did not provide an access token.')
            me = request_api('/me', token=token)
            user_id = str(me.get('id'))
            if not ID.fullmatch(user_id):
                raise ArenaError(502, 'Are.na did not return a valid account.')
        except ArenaError:
            return figure_path + '?arena=failed', cookie_header('', 0)
        session = secrets.token_urlsafe(32)
        self._put(self.sessions, session, (token, user_id), SESSION_TTL)
        return figure_path + '?arena=connected', cookie_header(session, SESSION_TTL)

    def session(self, ticket):
        return self._get(self.sessions, ticket)

    def disconnect(self, ticket):
        self._get(self.sessions, ticket, consume=True)
        return cookie_header('', 0)

    def channels(self, session, page):
        token, user_id = session
        data = request_api(f'/users/{user_id}/contents?type=Channel&per=50&page={page}', token=token)
        results = data.get('data', [])
        channels = [{'id': c['id'], 'title': c['title']} for c in results
                    if c.get('type') == 'Channel' and (c.get('can') or {}).get('add_to', True)
                    and c.get('state') != 'deleted' and isinstance(c.get('title'), str)
                    and ID.fullmatch(str(c.get('id')))]
        next_page = (data.get('meta') or {}).get('next_page')
        return {'channels': channels, 'nextPage': next_page if type(next_page) is int and page < next_page <= 200 else None}

    def add(self, session, figure, variant, channel):
        token, _ = session
        image, credit = figure['images'][variant]
        data = request_api('/blocks', token=token, body={
            'value': image, 'channels': [{'id': int(channel)}],
            'title': figure['title'] or figure['filename'], 'description': figure['caption'],
            'original_source_url': credit, 'original_source_title': figure['filename'],
            **({'alt_text': figure['alt']} if figure['alt'] else {}),
        })
        block_id = str(data.get('id'))
        return {'url': f'https://www.are.na/block/{block_id}' if ID.fullmatch(block_id) else None}
