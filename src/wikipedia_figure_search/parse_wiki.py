import xml.etree.ElementTree as ET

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