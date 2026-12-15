from wikipedia_figure_search.parse_wiki import WikiText, WikiXML


def main() -> None:
    xml = WikiXML("wiki.xml")
    pages = xml.get_pages()
    for title, text in pages:
        wiki_text = WikiText(title, text)
        images = wiki_text.get_thumb_images()
        if images:
            print(images)
