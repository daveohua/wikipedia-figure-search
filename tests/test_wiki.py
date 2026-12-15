import unittest
from wikipedia_figure_search.parse_wiki import WikiText, WikiXML

class TestWikiXML(unittest.TestCase):

    def test_get_pages_title(self):
        wiki_xml = WikiXML("sample_data/enwiki.xml")
        pages = wiki_xml.get_pages()
        self.assertEqual(pages[0][0], 'Mr. X (1957 film)')

    def test_get_images(self):
        wiki_text = WikiText("cookie","[[File:Chocolate chip cookies.jpg|thumb|The welcome may be belated, but the cookies are still warm!]]")
        images = wiki_text.get_thumb_images()
        self.assertEqual(images[0]["file"], "File:Chocolate chip cookies.jpg")
        self.assertEqual(images[0]["caption"], "The welcome may be belated, but the cookies are still warm!")

    def test_get_images_caption_not_last(self):
        wiki_text = WikiText("Giant Leeches","[[File:Anelações secundárias sanguessuga.jpg|thumb|A normal leech.|center|300x300px]]")
        images = wiki_text.get_thumb_images()
        self.assertEqual(images[0]["file"], "File:Anelações secundárias sanguessuga.jpg")
        self.assertEqual(images[0]["caption"], "A normal leech.")


if __name__ == '__main__':
    unittest.main()