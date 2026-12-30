import csv
import hashlib
import re
from urllib.parse import urljoin
from lxml import html
from index_sources import cache, clean, norm, obj, page_count, rows
from sources_fetch import feeds, crossref

def tree(key):
    path = cache / (key + ".html")
    if path.exists():
        return html.fromstring(path.read_bytes(), parser=html.HTMLParser(encoding="utf8"))
    return html.fromstring("<html></html>")

def unparen(s):
    for i in range(5):
        s = re.sub(r"\([^()]*\)", "", s)
    return [clean(a).strip(" *") for a in re.split(r";|, | & |\s+and\s+", s) if clean(a).strip(" *")]

def cross_records(path):
    if not path.exists():
        return []
    result = obj(path)
    return result.get("message",result).get("items",[])

def cross_paper(item, venue, year):
    doi = item.get("DOI","")
    auth = [clean(a.get("given","")+" "+a.get("family","")) for a in item.get("author",[])]
    return dict(title=clean(re.sub(r"<[^>]+>","",item.get("title",[""])[0])), authors=auth, venue=venue, year=year, doi=doi, url="https://doi.org/"+doi, track="Conference")

def doi_index(prefix):
    idx = {}
    for path in sorted(cache.glob(prefix+"*.json")):
        for item in cross_records(path):
            if not item.get("title") or (item.get("container-title") or [""])[0] != crossref[path.stem][0]:
                continue
            title = norm(item["title"][0])
            if title:
                idx[title] = item["DOI"]
    return idx

def cross_list(r):
    for key in ("dac24","dac25","dac26"):
        year = int("20"+key[-2:])
        for item in cross_records(cache/(key+".json")):
            if not item.get("title") or (item.get("container-title") or [""])[0] != crossref[key][0]:
                continue
            paper = cross_paper(item, "DAC", year)
            paper["source"] = feeds[key + ".json"]
            yield paper, "" if page_count(item.get("page")) >= 6 else "Short or incomplete"
    for item in cross_records(r/"ccf_addconf/mobicom26.json"):
        if not item.get("title") or not item.get("DOI","").startswith("10.1145/3795866."):
            continue
        p = cross_paper(item,"MobiCom",2026)
        p["source"] = "https://dl.acm.org/doi/proceedings/10.1145/3795866"
        yield p, "" if page_count(item.get("page")) >= 8 else "Short or incomplete"

def program_matches(r):
    options = {"imwut": [(year,f"u{year-2000}") for year in (2024,2025,2026)], "pacmmod": [(year,f"sigmod{year-2000}") for year in (2024,2025,2026,2027)]}
    programs = {}
    for years in options.values():
        for _,key in years:
            doc = tree(key)
            text = doc.text_content()
            programs[key] = (norm(text), {s.lower() for s in re.findall(r"10\.1145/\d{6,10}",text + " " + " ".join(doc.xpath("//a/@href")))})
    volumes = []
    for x in rows(r / "ccf_journal_audit/sweep_full.jsonl"):
        if x["journal"] in options:
            volumes.append(x)
    with (r / "ccf_journal_audit/late.csv").open(encoding="utf-8-sig") as f:
        for x in csv.DictReader(f):
            volumes.append(dict(journal=x["venue"].lower(), year="2026", volume=x["volume"],number=x["issue"], title=clean(re.sub("<[^>]+>","",x["title"])),authors=x["authors"],doi=x["doi"]))
    for x in volumes:
        y = int(x["year"])
        issue = int(x["number"])
        journal = x["journal"]
        v = "SIGMOD" if journal == "pacmmod" else "UbiComp"
        if v == "SIGMOD" and (y >= 2024 and issue in (2,5) or y == 2023 and issue not in (3,4)):
            continue
        if v == "UbiComp" and y == 2023 and issue != 4:
            continue
        title = norm(x["title"])
        doi = x.get("doi","")
        for year,key in options[journal]:
            if year < y or year > y+1:
                continue
            program,dois = programs[key]
            if not (doi and doi.lower() in dois or len(title) >= 16 and title in program):
                continue
            acronym = "PACMMOD" if v == "SIGMOD" else "IMWUT"
            paper = dict(venue=v,year=year,title=x["title"],authors=x["authors"],doi=doi,url="https://doi.org/"+doi,source=feeds[key+".html"],track=acronym,publication_year=y,volume=x["volume"],issue=x["number"],public_version=acronym+" article")
            if "key" in x:
                paper["dblp"] = "https://dblp.org/rec/journals/" + journal + "/" + x["key"]
            yield paper,""
            break

def cvf_lookup():
    result = {}
    for a in tree("cvpr26index").xpath('//div[@id="title"]/a'):
        pdf = a.get("href","").replace("thecvf.com//content/","thecvf.com/content/")
        if not pdf.startswith("https://openaccess.thecvf.com/content/CVPR2026/papers/") or not pdf.endswith("_paper.pdf"):
            continue
        title = a.getparent()
        auth = title.getprevious()
        body = title.getnext()
        if auth is None or body is None or auth.get("id") != "author" or body.get("id") != "abs":
            continue
        first = clean(auth.text_content()).removeprefix("Authors: ").split(",")[0]
        abstract = body.xpath('.//span[@id="abs"]')
        if not first or not abstract:
            continue
        pub = pdf.replace("/papers/","/html/").removesuffix(".pdf")+".html"
        entry = (first,dict(url=pub,pdf=pdf,abstract=clean(abstract[0].text_content()),abstract_source=feeds["cvpr26index.html"]))
        result["CVPR2026",norm(a.text_content())] = entry
        result["CVPR2026",pub] = entry
    for key,tag in (("cvf24","CVPR2024"),("cvf25","ICCV2025"),("cvpr25","CVPR2025")):
        path = cache / (key+".json")
        if not path.is_file():
            continue
        prefix = f"https://openaccess.thecvf.com/content/{tag}/"
        for x in obj(path):
            pdf = x.get("pdf") or ""
            pub = x.get("oa") or ""
            if x.get("track") != "main" or not pdf.startswith(prefix+"papers/") or not pub.startswith(prefix+"html/"):
                continue
            if not pdf.endswith("_paper.pdf") or not pub.endswith("_paper.html"):
                continue
            first = clean((x.get("author") or "").split(";")[0])
            site = x.get("site","")
            if not site.startswith(("https://cvpr.thecvf.com/virtual/", "https://iccv.thecvf.com/virtual/")):
                continue
            result[tag,norm(x["title"])] = (first,dict(url=pub,pdf=pdf,forum=x.get("openreview",""),virtual=site,abstract=x.get("abstract",""),match_index=feeds[path.name]))
    return result

def usenix_lookup():
    data = {}
    for path in sorted(cache.glob("usenix-*.html")):
        url = feeds[path.name]
        for node in tree(path.stem).xpath('//article[contains(@class,"node-paper")]'):
            header = node.xpath(".//h2/a[@href]")
            if not header:
                continue
            src = urljoin(url,header[0].get("href"))
            abstract = node.xpath('.//div[contains(@class,"field-name-field-paper-description-long")]')
            if abstract:
                data[src] = clean(abstract[0].text_content())
    return data

def article_links(p):
    src = p["source"]
    if not src.startswith(("https://www.usenix.org/conference/", "https://www.ndss-symposium.org/ndss-paper/")):
        return
    key = hashlib.sha256(src.encode()).hexdigest()[:20]
    if not (cache / "article" / (key+".html")).exists():
        return
    doc = tree("article/"+key)
    for a in doc.xpath("//a[@href]"):
        href = urljoin(src,a.get("href")).split("#")[0].split("?")[0]
        if not href.startswith(("https://www.usenix.org/system/files/","https://www.ndss-symposium.org/wp-content/uploads/")) or not href.endswith(".pdf"):
            continue
        if re.search(r"slides?|poster|presentation|appendix|supplement|errata|artifacts?|proceedings|polic(y|ies)|copyright|instructions?",href+clean(a.text_content()),re.I):
            continue
        if "usenix.org" in href and not re.search(r"/(?:atc|nsdi|sec|usenixsecurity|osdi|fast)(?:20)?2[456][-_.]",href,re.I):
            continue
        if href not in p["pdfs"]:
            p["pdfs"].insert(0,href)
        return

def sc_program():
    url = feeds["sc26index.html"]
    for node in tree("sc26index").xpath('//li[a[starts-with(@href,"paper_pages/")]]'):
        a = node.find("a")
        authors = node.xpath('.//span[@class="var-all_contributor_names_affs_short"]')
        if not authors:
            continue
        auth = unparen(re.sub(r"(^|;\s*|,\s+)and ",r"\1",authors[0].text_content()))
        reason = "" if a.get("href").startswith("paper_pages/pap") else "Prize track"
        yield dict(title=a.text_content(),authors=auth,venue="SC",year=2026,source=url,url=urljoin(url,a.get("href")),track="Technical Papers"),reason

def software_papers():
    index = {}
    for item in cross_records(cache/"pacmse.json"):
        venue = item.get("issue")
        if venue not in {"FSE","ISSTA"} or not item.get("title"):
            continue
        y = int(item["published"]["date-parts"][0][0])
        paper = cross_paper(item,venue,y)
        paper["abstract"] = clean(re.sub(r"<[^>]+>", " ", item.get("abstract","")))
        index[venue,y,norm(paper["title"])] = paper
    return index

def researchr():
    software = software_papers()
    official = {p["doi"]:p for (v,y,k),p in software.items() if (v,y)==("ISSTA",2026)}
    changed = {
        "Do Large Language Models Understand Code like Humans?": "10.1145/3832202",
        "Code-MUE: Measuring Code LLM' Uncertainty through Execution-based Semantic Interaction Graphs": "10.1145/3832276",
        "You are deceived in the pocket: Intrusive Advertisements in Mobile Applications: An Exploratory Study": "10.1145/3832186",
    }
    for key,venue in [("ase26","ASE"),("issta26","ISSTA"),("oops26","OOPSLA")]:
        url = feeds[key+".html"]
        for node in tree(key).xpath('//td[div[@class="prog-track"]]'):
            labels = node.xpath('./div[@class="prog-track"]/text()')
            if not labels or labels[0].lower() not in ("research papers","oopsla"):
                continue
            el = node.xpath('.//a[@data-event-modal]')
            if not el:
                continue
            title = clean(" ".join(el[0].xpath("./text()"))) or clean(el[0].text_content())
            authors = [a.text_content() for a in node.xpath('./div[@class="performers"]/a')]
            links = node.xpath("./a/@href")
            doi = next((u.split("doi.org/")[1] for u in links if u.startswith("https://doi.org/")), "")
            pdfs = [u.replace("arxiv.org/abs/","arxiv.org/pdf/") for u in links if u.startswith("https://arxiv.org/abs/")]
            page = next((u for u in links if "/details/" in u),url)
            extra = software.get((venue,2026,norm(title)),{})
            if venue == "ISSTA" and title in changed:
                extra = official.get(changed[title],{})
            if extra and any(norm(a) in {norm(b) for b in authors} for a in extra["authors"]):
                doi = doi or extra["doi"]
                title = extra["title"]
                authors = extra["authors"]
            yield dict(title=title,authors=authors,venue=venue,year=2026,source=url,url="https://doi.org/"+doi if doi else page,doi=doi,track=labels[0],pdfs=pdfs),""

def system_lists():
    for key,venue in [("atc26","ACM SIGOPS ATC"),("ccs26","CCS"),("rtss26","RTSS"),("focs26","FOCS"),("micro26","MICRO")]:
        url = feeds[key+".html"]
        doc = tree(key)
        entries = []
        if key == "atc26":
            for li in doc.xpath("//li[strong and em]"):
                entries.append((li.find("strong").text_content(),unparen(li.find("em").text_content())))
        if key == "ccs26":
            for tr in doc.xpath('//table[@class="accepted-papers-table"]//tr[td]'):
                cols = tr.findall("td")
                if len(cols) == 2:
                    entries.append((cols[0].text_content(),[a.split("(")[0].strip() for a in cols[1].itertext() if a.strip()]))
        if key == "rtss26":
            for li in doc.xpath('//li[@class="mb-2 ps-3"]'):
                auth = li.xpath('./small[@class="fw-light text-muted"]/text()')
                if auth:
                    entries.append((" ".join(li.xpath("./text()")),unparen(auth[0])))
        if key in ("focs26","micro26"):
            for t in doc.xpath('//*[@class="paper-title"]'):
                auth = t.getparent().xpath('./*[@class="paper-authors"]')
                if auth:
                    entries.append((t.text_content(),unparen(auth[0].text_content())))
        lookup = doi_index("ccs26") if key == "ccs26" else {}
        for title,authors in entries:
            doi = lookup.get(norm(title),"")
            yield dict(title=title,authors=authors,venue=venue,year=2026,source=url,url="https://doi.org/"+doi if doi else url,doi=doi,track="Conference"),""

def vis_records():
    for page in sorted((cache/"vis24").glob("session_*.html")):
        url = urljoin(feeds["vis24.html"],page.name)
        for h in tree("vis24/"+page.stem).xpath('//h3[@class="session-list-title"]'):
            a = h.find("a")
            names = h.xpath('following-sibling::h5[@class="session-list-presenter"][1]')
            if a is None or not a.get("href","").startswith("paper_v-full") or not names:
                continue
            authors = clean(names[0].text_content()).removeprefix("Authors:").strip()
            yield dict(venue="IEEE VIS",year=2024,title=clean(a.text),authors=authors,track="Full VIS Paper",source=url,url=urljoin(url,a.get("href"))),""
    url = feeds["vis26.html"]
    for el in tree("vis26").xpath('//article[@data-type="full"]'):
        a = el.xpath('.//a[@class="program-card__title-link"]')
        if a:
            auth = el.xpath('.//a[@class="program-card__person-link"]/text()')
            yield dict(venue="IEEE VIS",year=2026,title=a[0].text_content(),authors=auth,track="Full VIS Paper",source=url,url=urljoin(url,a[0].get("href"))),""
    url = feeds["vis25.html"]
    for p in tree("vis25").xpath("//article/p[strong]"):
        headings = p.xpath("preceding-sibling::*[self::h3 or self::h4][1]")
        if not headings:
            continue
        heading = headings[0].text_content()
        b = p.find("strong")
        title = re.sub(r"\s+\[(?:TVCG|Honorable Mention|Best Paper|Best Paper Award)\]\s*$","",clean(b.text_content()),flags=re.I)
        author = clean(p.text_content().split("by ",1)[-1])
        if not title or author.startswith(title):
            continue
        reason = "" if ("Full Papers" in heading or heading == "Best Papers") and "short paper" not in heading.lower() else "Unconfirmed track"
        yield dict(venue="IEEE VIS",year=2025,title=title,authors=unparen(author),track="Full Papers",source=url,url=url),reason

def sigir_index():
    by_doi = {}
    for key in ("sigir24","sigir25"):
        doc = tree(key)
        for el in doc.xpath('//a[@class="DLtitleLink"]'):
            match = re.search(r"10\.1145/\d+\.\d+",el.get("href",""))
            if not match:
                continue
            header = el.getparent()
            text = header.xpath('following-sibling::*[@class="DLabstract"][1]')
            track = header.xpath('preceding-sibling::h2[1]')
            by_doi[match[0]] = (clean(text[0].text_content()) if text else "",clean(track[0].text_content()).split(": ")[-1] if track else "",feeds[key+".html"])
    for block in tree("sigir26").xpath('//div[@class="paper"]'):
        url = block.xpath('.//a[@class="ptitle"]/@href')
        if not url or "doi.org/" not in url[0]:
            continue
        abstract = block.xpath('.//*[@class="abstxt"]')
        badge = block.xpath('.//span[starts-with(@class,"badge")]')
        by_doi[url[0].split("doi.org/")[1]] = (clean(abstract[0].text_content()) if abstract else "",clean(badge[0].text_content()) if badge else "",feeds["sigir26.html"])
    return by_doi

def supplements(r):
    from sources_early import early,vldb
    yield from early(r)
    yield from vldb(r)
    yield from cross_list(r)
    yield from program_matches(r)
    yield from researchr()
    yield from system_lists()
    yield from vis_records()
    yield from sc_program()

