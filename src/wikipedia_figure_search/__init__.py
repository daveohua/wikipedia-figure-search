import argparse

from wikipedia_figure_search.parse_wiki import WikiHTML, WikiText, WikiXML


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--html", metavar="PATH", help="Read one Wikipedia Parsoid HTML article")
    args = parser.parse_args()
    if args.html:
        images = WikiHTML.from_file(args.html).get_thumb_images()
        if images:
            print(images)
        return

    xml = WikiXML("wiki.xml")
    pages = xml.get_pages()
    for title, text in pages:
        wiki_text = WikiText(title, text)
        images = wiki_text.get_thumb_images()
        if images:
            print(images)
