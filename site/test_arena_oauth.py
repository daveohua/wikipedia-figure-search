import base64
import hashlib
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from arena_oauth import Arena, ArenaError, cookie_value


class ArenaTests(unittest.TestCase):
    def setUp(self):
        self.arena = Arena('public-id', 'https://example.test/arena/callback')

    def begin(self):
        url, cookie = self.arena.begin('/figure/example')
        return parse_qs(urlsplit(url).query), cookie_value(cookie), cookie

    @patch('arena_oauth.request_api')
    def test_pkce_session_and_replay_protection(self, api):
        args, ticket, cookie = self.begin()
        self.assertIn('Secure; HttpOnly; SameSite=Lax', cookie)
        self.assertEqual(args['code_challenge_method'], ['S256'])
        api.side_effect = [{'access_token': 'private-token'}, {'id': 100}]
        redirect, cookie = self.arena.finish(ticket, args['state'][0], 'one-time-code')
        self.assertEqual(redirect, '/figure/example?arena=connected')
        form = api.call_args_list[0].kwargs['form']
        digest = hashlib.sha256(form['code_verifier'].encode()).digest()
        self.assertEqual(args['code_challenge'], [base64.urlsafe_b64encode(digest).decode().rstrip('=')])
        self.assertNotIn('client_secret', form)
        self.assertNotIn('private-token', cookie)
        session = cookie_value(cookie)
        self.assertEqual(self.arena.session(session), ('private-token', '100'))
        self.arena.disconnect(session)
        self.assertIsNone(self.arena.session(session))
        with self.assertRaises(ArenaError):
            self.arena.finish(ticket, args['state'][0], 'one-time-code')

    @patch('arena_oauth.request_api')
    def test_invalid_state_and_denied_authorization_do_not_exchange(self, api):
        _, ticket, _ = self.begin()
        with self.assertRaises(ArenaError):
            self.arena.finish(ticket, 'wrong', 'code')
        args, ticket, _ = self.begin()
        self.assertEqual(self.arena.finish(ticket, args['state'][0], '')[0], '/figure/example?arena=cancelled')
        api.assert_not_called()

    @patch('arena_oauth.request_api')
    def test_channel_listing_and_image_block_arguments(self, api):
        api.return_value = {'data': [
            {'id': 123, 'title': 'Images', 'type': 'Channel'},
            {'id': 124, 'title': 'Read only', 'type': 'Channel', 'can': {'add_to': False}},
        ], 'meta': {'next_page': 2}}
        session = ('token', '100')
        self.assertEqual(self.arena.channels(session, 1), {'channels': [{'id': 123, 'title': 'Images'}], 'nextPage': 2})
        api.return_value = {'id': 222}
        result = self.arena.add(session, {
            'images': [['https://upload.wikimedia.org/image.jpg', 'https://commons.wikimedia.org/wiki/File:image.jpg']],
            'title': 'Article', 'filename': 'image.jpg', 'caption': 'Caption', 'alt': 'Alt',
        }, 0, '123')
        body = api.call_args.kwargs['body']
        self.assertEqual(body['value'], 'https://upload.wikimedia.org/image.jpg')
        self.assertEqual(body['description'], 'Caption')
        self.assertEqual(body['channels'], [{'id': 123}])
        self.assertEqual(result['url'], 'https://www.are.na/block/222')
