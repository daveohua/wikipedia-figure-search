import unittest
from wikipedia_figure_search.parse_wiki import WikiXML

class TestWikiXML(unittest.TestCase):

    def test_get_pages_title(self):
        wiki_xml = WikiXML("sample_data/enwiki.xml")
        pages = wiki_xml.get_pages()
        self.assertEqual(pages[0][0], 'Mr. X (1957 film)')


if __name__ == '__main__':
    unittest.main()