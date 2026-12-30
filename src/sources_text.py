import gzip
import json
import re
from lxml import html
from index_sources import clean, names, norm, web

labels = {
    "JMLR":"JMLR",
    "ICDE":"ICDE",
    "IEEE Transactions on Pattern Analysis and Machine Intelligence":"TPAMI",
    "IEEE Transactions on Knowledge and Data Engineering":"TKDE",
    "ACM Transactions on Database Systems":"TODS",
    "PACMMOD":"SIGMOD",
    "PVLDB":"VLDB",
    "VLDB Journal":"VLDBJ",
    "WWW":"WWW",
}

def stream(path):
    decode = json.JSONDecoder()
    buf = ""
    with gzip.open(path,"rt",encoding="utf8") as src:
        while part := src.read(524288):
            buf += part
            position = 0
            while True:
                try:
                    _,key = decode.raw_decode(buf,position+1)
                    row,end = decode.raw_decode(buf,key+1)
                except json.JSONDecodeError:
                    break
                position=end
                yield row
            buf = buf[position:]
            if len(buf) > 2000000:
                raise ValueError("Unsupported metadata archive")
    if buf.strip() != "}":
        raise ValueError("Partial metadata archive")

def source_index(r):
    from sources_extra import software_papers
    entries = {}
    for (venue,year,title),paper in software_papers().items():
        entries[venue,title] = (paper["doi"].lower(),{norm(a) for a in paper["authors"]},paper["abstract"],paper["url"])
    path = r/"abstractaudit/cache/cache.gz"
    if path.exists():
        for row in stream(path):
            venue = labels.get(row.get("venue"))
            if not venue or not row.get("abstract"):
                continue
            key = venue,norm(row["title"])
            source = row.get("source","")
            if not web(source):
                source = row.get("url","")
            if not web(source):
                continue
            authors = {norm(a) for a in names(row.get("authors") or [])}
            entries[key] = (str(row.get("doi") or "").lower(),authors,clean(row["abstract"]),source)
    for path in sorted((r/"fieldcheck").glob("*.html")):
        venue = path.stem[:-4]
        if venue not in {"TIFS","TPAMI","TVCG","TMM","TIP","TKDE"}:
            continue
        page = html.fromstring(path.read_bytes(),parser=html.HTMLParser(encoding="utf8"))
        for a in page.xpath('//div[@id="title"]/a[starts-with(@href,"https://doi.org/")]'):
            box = a.getparent().getnext()
            if box is None or box.get("id") != "abs":
                continue
            title = norm(a.text_content())
            text = box.xpath('.//span[@id="abs"]')
            if title and text:
                entries[venue,title] = (a.get("href").split("doi.org/")[-1].lower(),set(),clean(text[0].text_content()),f"https://hongsong-wang.github.io/{path.stem}/")
    return entries

def attach_text(entries,row,title):
    if row.get("abstract"):
        return
    found = entries.get((row["venue"],norm(title)))
    if not found:
        return
    doi,authors,text,source = found
    direct = (row.get("doi") or "").lower()
    if direct and doi:
        if direct != doi:
            return
    elif not authors.intersection(norm(a) for a in names(row.get("authors") or [])):
        return
    if len(text) < 35 or not re.search("[A-Za-z]{4}",text):
        return
    row["abstract"] = text
    row["abstract_source"] = source

