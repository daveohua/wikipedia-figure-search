import unittest
from pathlib import Path

from serve import feature_page, figure_page


class FeatureFlagTests(unittest.TestCase):
    def setUp(self):
        self.template = (Path(__file__).parent / 'index.html').read_bytes()

    def test_placeholders_hidden_by_default(self):
        page = feature_page(self.template)
        self.assertIn(b'data-feature="feedback" hidden', page)
        self.assertIn(b'data-feature="topic" hidden', page)

    def test_flags_are_independent(self):
        for feedback in (False, True):
            for topic in (False, True):
                page = feature_page(self.template, feedback=feedback, topic=topic)
                for name, enabled in (('feedback', feedback), ('topic', topic)):
                    marker = f'data-feature="{name}"'.encode()
                    self.assertIn(marker, page)
                    self.assertEqual(marker + b' hidden' not in page, enabled)
                linked = figure_page(page, {'title': 'A', 'filename': 'a.jpg', 'caption': 'B',
                                            'images': [['https://example.org/a.jpg', '']]})
                self.assertIn(b'data-feature="feedback"' + (b'' if feedback else b' hidden'), linked)
                self.assertIn(b'data-feature="topic"' + (b'' if topic else b' hidden'), linked)

    def test_invalid_template_fails_closed(self):
        with self.assertRaises(ValueError):
            feature_page(b'no feature markers')


if __name__ == '__main__':
    unittest.main()
