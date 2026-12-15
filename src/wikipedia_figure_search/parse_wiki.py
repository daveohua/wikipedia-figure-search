import xml.etree.ElementTree as ET
import re

NS = {'': "http://www.mediawiki.org/xml/export-0.11/"}

class WikiXML():
    def __init__(self, *files):
        self.files = files
        self.trees = [ET.parse(file) for file in files]
    def get_pages(self) -> list[tuple[str, str]]:
        pages = []
        for tree in self.trees:
            for page in tree.findall(".//ns[.='0']/..", NS): #namespace 0 is top level pages (no category, user, etc)
                title = page.find("title", NS)
                text = page.find("./revision/text", NS)
                if title is None or text is None:
                    raise Exception("Invalid data")
                pages.append((title.text, text.text))
        return pages


class WikiText():
    def __init__(self, title, text):
        self.title = title
        self.text = text
    def get_thumb_images(self) -> list[dict[str, str]] | None:
        image_pattern = re.compile(r'\[\[(File:.*)\|thumb(?:\|.*)*\|(.*)\]\]')
        images = []
        for match in image_pattern.finditer(self.text):
            file, caption = match.group(1, 2)
            images.append({
                "title": self.title,
                "file": file,
                "caption": caption
            })
        if images:
            return images
        elif not images:
            return None