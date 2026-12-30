import argparse
import csv
import gzip
import html
import json
import re
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urljoin

root = Path(__file__).resolve().parents[1]
out = root / "data" / "sources"
cache = root / "cache" / "sources"
strong = re.compile(r"\b(?:[\w-]{0,22}llms?\d*|[\w-]{0,20}gpt(?:s|[\s-]?[2345](?:\.5|o|turbo)?)?|gpt4v|chatbots? powered by|large (?:multi[- ]?modal |vision[- ](?:and[- ])?language |vision[- ]|audio[- ]|video[- ]|speech[- ]|code |reasoning |pre[- ]?trained |generative |scale |natural |instruction[- ]tuned |vision and )?(?:language|multimodal|multi-modal|reasoning) models?|multimodal large models?|reinforcement learning (?:from (?:human|ai) feedback|with verifiable rewards)|(?:rlhf|rlvr|rlaif|grpo|dpo|orpo|simpo|kto|mllm|lvlm|vlm)s?|(?:in)?direct preference optimi[sz]ation|retrieval[- ]augmented (?:language models?|generation)|chain[- ]of[- ]thought|speculative decoding|reasoning (?:language )?models?|in[- ]context learning|jailbreak(?:ing|s|er)?|prompt injection|kv[- ]cache(?:s|ing)?|tool[- ]calling|agentic (?:rag|reasoning|search|workflows?|memory|retrieval|ai|agents?)|test[- ]time scaling|language (?:model |based )?agents?|deepseek[\w-]*|qwen[\w.-]*|llama[-. 0-9]*\d[\w.-]*|llama|chatglm[\w-]*|llava[\w.-]*|internvl[\w.-]*|o1[- ]like|claude[- ]?[234]|gemma[- ]?[123]|chatgpt|(?:graph|self[- ]|kg[- ]?)?rag|llm[\w-]*|gemini[- ]?[123][.\d]*|mixtral[\w.-]*|mistral[- ]?7b|palm[- ]?2|(?:instruct|chat)gpt|swe[- ]?bench|diffusion language models?|autoregressive language models?|code language models?|(?:vision[- ]language|video[- ]language|multimodal|multi-modal) (?:large )?language models?|reasoning llms?|large generative models?|large vision[- ]language models?|language model agents?)\b", re.I)
support = re.compile(r"\b(?:language model(?:ling|ing|s)?|large multimodal|vision[- ]language|language[- ]vision|multimodal reasoning|textual reasoning|visual reasoning|language understanding|reasoning traces?|long[- ](?:context|chain[- ]of[- ]thought)|text[- ]to[- ]sql|tool[- ](?:use|learning|invocation)|reasoning agents?|multi[- ]agent (?:system|planning|reasoning)|generative language models?|multimodal chatbots?|agentic (?:system|workflow|planning|alignment)|language model (?:serving|evaluation|compression)|token[- ]level reasoning|large[- ]scale language models?|generative (?:ai|chatbot)|(?:language|vision-language) foundation models?|prompt (?:engineering|compression|optimi[sz]ation|attack|defen[cs]e)|agents? (?:for |with )?(?:the )?(?:web|language|tool|coding|software|research|browser|computer)|(?:web|chat|gui|coding|mobile|software|computer[- ]use|embodied|autonomous|research) agents?|swe[- ]bench|code generation|code models?|reasoning benchmarks?|agent benchmarks?|instruction[- ](?:following|tuning|alignment|fine[- ]?tuning)|(?:self|preference|human preference|instruction) alignment|rejection sampling for reasoning|reward (?:models?|modelling|modeling|hacking)|reasoning (?:chains?|traces?|models?|tokens?|effort)|model editing|model merging|reasoning (?:in|with) (?:large|small)|multimodal assistants?|(?:model|machine|ai) unlearning|thinking tokens?|transformer inference|prompt (?:injection|attacks?)|(?:agentic|verifiable) reinforcement learning|tokenizer[- ]free|hallucinations?(?: in| of| detection| mitigation)|parameter[- ]efficient fine[- ]?tuning|instruction data|post[- ]training|mixture[- ]of[- ]experts?|chatbot[s]?|multi[- ]turn dialogue|multi[- ]agent (?:collaboration|debate|framework)|vision[- ]language[- ]action models?|language[- ]guided planning|(?:lora|cot|peft|sft|moe|vla|vlm|rlhf|rlvr|lrms?|slms?)s?)\b", re.I)
foreign = re.compile(r"\b(?:dna|rna|genom(?:ic|e)|protein|chemical|molecular|biological sequence|peptide|music|graph|time[- ]series|trajectory|genetic|brain signal) (?:large |small |pretrained )?language models?\b", re.I)
nonpaper = re.compile(r"^(?:editorial(?:\s|:)|call for papers|guest editors?'|index to |authors?'? (?:correction|reply)|errata?\b|erratum\b|corrections? to\b|corrigendum\b|(?:notice of )?retraction\b|retracted\b|front matter\b|proceedings of the|workshop on |(?:[0-9]+(?:st|nd|rd|th) |the )[^\n]{0,80}\bworkshop (?:on|for|at)|tutorial:|demo:|demonstration:|poster:|extended abstract:|doctoral consortium|keynote:)", re.I)
textspace = re.compile(r"\s+")

def clean(s):
    return textspace.sub(" ", unicodedata.normalize("NFKC", html.unescape(str(s or ""))).replace("\u200b", "").replace("\u00ad", "")).strip()

def norm(s):
    return re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKD", str(s).lower()))

def snapshot(p, binary=False):
    p=Path(p)
    options={} if binary else {"encoding":"utf-8-sig"}
    mode="rb" if binary else "rt"
    if not p.exists() and p.parent==cache/"stage" and p.suffix==".jsonl" and p.with_suffix(".jsonl.gz").is_file():
        return gzip.open(p.with_suffix(".jsonl.gz"),mode,**options)
    if not p.exists() and p.parent==root/"data" and re.fullmatch(r"work(?:_v\d+)?\.jsonl",p.name):
        archive=root/"logs"/"queue_backups"/(p.name+".gz")
        if archive.is_file():return gzip.open(archive,mode,**options)
    return p.open(mode,**options)

def rows(p):
    with snapshot(p) as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)

def obj(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))

def emit(p, data):
    temp = p.with_suffix(p.suffix + ".part")
    with temp.open("w", encoding="utf8") as f:
        for item in data:
            f.write(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n")
    temp.replace(p)

def write_csv(p, records):
    temp = p.with_suffix(p.suffix + ".part")
    with temp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(records[0]))
        w.writeheader()
        w.writerows(records)
    temp.replace(p)

def classify(title, abstract, topic=""):
    direct = strong.search(title)
    hints = support.search(title)
    if ("LoRa" in title or "LoRaWAN" in title) and not direct and not strong.search(abstract) and re.search(r"wireless|satellite|propagation|sensor|backscatter|chirp|radio|wifi|wi-fi|physical.layer|collision|lora (?:gateway|networks?)|transmission|localization|signal|channel|LPWAN|communication|interference|waveform|receiver|packet|downlink|uplink",title,re.I):
        return ""
    if foreign.search(title) and len(strong.findall(title)) <= 1:
        return "review"
    if direct and not abstract:
        return "high"
    mentions = len(strong.findall(abstract)) if abstract else 0
    if direct and re.fullmatch(r"(?:rag|dpo|kto|vlms?|grpo|llama|simpo|[a-z]{1,6}llms?|(?:[a-z0-9-]+)?gpt)", direct.group(), re.I) and abstract and not mentions:
        return "review"
    if direct:
        return "high"
    if re.search(r"(?:Large Language Models?|Large Multimodal Models?|LLM|Language Agents?)", topic, re.I):
        return "high" if mentions else "medium"
    if mentions >= 3 or mentions >= 1 and hints:
        return "high" if mentions >= 3 and hints else "medium"
    if mentions >= 1 and strong.search(abstract[:300]):
        return "medium"
    if hints or mentions:
        return "review"
    return ""

def page_count(s):
    if isinstance(s, list):
        return int(s[2]) if len(s) > 2 else 0
    if re.fullmatch(r"(?:\d+:)?\d+",str(s)):
        return 1
    m = re.search(r"(\d+)[-–—](?:\d+:)?(\d+)$", str(s))
    return int(m[2]) - int(m[1]) + 1 if m else 0

def names(authors):
    if isinstance(authors, str):
        authors = re.split(r",\s+|\s+·\s+", authors)
    return [re.sub(r"\s+0\d{3}$", "", clean(x)) for x in authors if clean(x)]

def web(s):
    return isinstance(s, str) and s.startswith(("https://", "http://"))

def pdfs(*urls):
    return list(dict.fromkeys(u for u in urls if web(u)))

def acl_records(year):
    xml = cache / f"acl{year}.xml"
    if not xml.exists():
        return
    vol = ET.parse(xml).find("./volume[@id='long']")
    if vol is None:
        return
    for item in vol.findall("paper"):
        if item.get("id") == "0" or item.get("type") in ("frontmatter", "withdrawn") or item.find("withdrawn") is not None:
            continue
        def text(key):
            node = item.find(key)
            return "".join(node.itertext()) if node is not None else ""
        code = f"{year}.acl-long.{item.get('id')}"
        url = "https://aclanthology.org/" + code
        auth = [" ".join(a.findtext(k, "") for k in ("first","last")) for a in item.findall("author")]
        yield dict(venue="ACL", year=year, title=text("title"), authors=auth, doi=text("doi"), url=url+"/", source=f"https://aclanthology.org/{year}.acl-long/", pdf=url+".pdf", abstract=text("abstract"), track="Long Papers")

def cvf_index():
    result = {}
    from lxml import html as parser
    for path in sorted(cache.glob("*[0-9].html")):
        if not path.name.startswith(("ICCV","CVPR")):
            continue
        page = parser.fromstring(path.read_bytes(), parser=parser.HTMLParser(encoding="utf8"))
        for a in page.xpath("//dt[@class='ptitle']/a"):
            ref = urljoin("https://openaccess.thecvf.com/", a.get("href",""))
            block = a.getparent()
            pdf = block.xpath("following-sibling::dd[2]//a[normalize-space()='pdf']/@href")
            auth = block.xpath("following-sibling::dd[1]//a/text()")
            if not pdf or not auth:
                continue
            title = clean(a.text_content())
            result[(path.stem, norm(title))] = dict(title=title, authors=auth, venue=path.stem[:-4], year=int(path.stem[-4:]), source=f"https://openaccess.thecvf.com/{path.stem}?day=all", track="Conference", url=ref, pdf=urljoin(ref, pdf[0]))
    return result

def convert(x):
    v = x["venue"]
    y = int(x["year"])
    title = clean(x["title"]).rstrip(".")
    source = x.get("url","")
    doi = x.get("doi","") or (source.split("doi.org/")[-1] if "doi.org/" in source else "")
    evidence = x.get("source","")
    if not web(source):
        source = "https://doi.org/" + doi if doi else evidence
    forum = x.get("forum","")
    if "openreview.net/forum?id=" not in forum:
        forum = ""
    alt = forum.replace("/forum?", "/pdf?") if forum else ""
    acm = "https://dl.acm.org/doi/pdf/" + doi if doi.startswith("10.1145/") else ""
    direct = x.get("pdf","")
    if "openaccess.thecvf.com" in source and not direct:
        direct = source.replace("/html/", "/papers/").replace(".html",".pdf")
    related = x.get("pdfs", [])
    links = pdfs(direct,*related,alt,acm)
    paper = dict(title=title, authors=names(x["authors"]), venue=v, year=y, source=source, pdfs=links, doi=doi, abstract=clean(x.get("abstract","")), track=x.get("track","") or "Journal")
    for field in ("virtual","repo","topic","publication_year","public_version","arxiv","book","dblp","volume","issue","match_index","abstract_source"):
        if x.get(field):
            paper[field] = x[field]
    if forum:
        paper["forum"] = forum
    if web(evidence) and source != evidence:
        paper["evidence"] = evidence
    return paper

def programs(r):
    for x in obj(r / "mlfound/full.json").values():
        yield x, ""
    for x in rows(r / "ml/catalog.jsonl"):
        if x["venue"] == "JMLR":
            yield x, ""
    for year in range(2024,2027):
        for x in acl_records(year):
            yield x, ""
    abstracts = {norm(x["title"]): x.get("abstract","") for x in obj(r / "minecheck/confs.json").values()}
    for code in ["AA","IJ","KD","WW"]:
        for x in obj(r / f"dm/{code}_listing.json"):
            track = x.get("track","")
            reason = ""
            if code == "AA" and not (track.startswith(("AAAI Technical","AAAI Special")) or track == "Intelligent Robots (ROB)"):
                reason = "Other track"
            if code == "IJ" and re.search("Demo|Sister|Journal|Doctoral|Early Career",track):
                reason = "Other track"
            if code in ("KD","WW") and (track in ("Short Paper","Abstract") or page_count(x.get("pages")) < 8):
                reason = "Short or incomplete"
            if not x.get("abstract"):
                x["abstract"] = abstracts.get(norm(x["title"]), "")
            yield x, reason
    from sources_extra import doi_index
    mm = doi_index("mm26")
    for x in obj(r / "dm/supp_docs/gather.json").values():
        if x["venue"] == "ACM MM" and x["year"] == 2026 and x.get("track") == "Main Track":
            doi = mm.get(norm(x["title"]))
            if doi:
                x.update(doi=doi, url="https://doi.org/"+doi)
            yield x, ""

def ranking(r):
    venues = {}
    for field in obj(r / "ccf/rank.json")["domains"]:
        for kind in ("journals","conferences"):
            for item in field[kind]["A"]:
                tag = re.search(r"/db/((?:journals|conf)/[^/]+)", item["url"])[1]
                abbr = (item["abbr"] or item["full_name"]).split("（")[0]
                venues[tag] = {"SIGKDD":"KDD","ACM SIGOPS ATC":"USENIX ATC"}.get(abbr,abbr)
    venues["conf/ijcai"] = "IJCAI"
    return venues

def db_conf(r, tags):
    primary = {"ICLR","ICML","NeurIPS","AAAI","IJCAI","KDD"}
    cvf = cvf_index()
    from sources_extra import sigir_index, cvf_lookup, usenix_lookup
    sigir = sigir_index()
    cvf_links = cvf_lookup()
    usenix = usenix_lookup()
    def from_db():
        for tag, venue in tags.items():
            if not tag.startswith("conf/") or venue in primary:
                continue
            for source in ("dblp", "sysfound/dblp"):
                f = r / source / (tag.replace("/","_")+".jsonl")
                if f.exists():
                    yield from rows(f)
                    break
        yield from rows(r / "ccf_addconf/db_cached.jsonl")
    booknames = {"ACM MM":"ACM Multimedia","USENIX Security":"USENIX Security Symposium","S&P":"SP","SIGGRAPH":"SIGGRAPH (Conference Paper Track)","ACL":"ACL (1)"}
    minpages = {"CHI":7,"UIST":7,"SC":7,"SIGIR":8,"ACM MM":9,"WWW":8,"ICDE":9,"ICSE":8,"CCS":8,"MobiCom":7,"VLDB":8,"SIGCOMM":8,"EuroSys":8,"ASE":8,"INFOCOM":7,"ASPLOS":8,"PPoPP":7,"HPDC":7,"NSDI":8,"ISSTA":8,"VR":7}
    for row in from_db():
        tag = row["venue"]
        year = int(row["year"])
        book = row["book"]
        n = row.get("number","")
        v = tags.get(tag,"")
        reason = ""
        if tag == "journals/pacmpl":
            v = "OOPSLA" if n.startswith("OOPSLA") else n
            if v not in ("OOPSLA","PLDI","POPL"):
                continue
        elif tag == "journals/pacmse":
            v = n
            if v not in ("ISSTA","FSE"):
                continue
        elif tag == "journals/pacmhci":
            if not n.startswith("CSCW") and (year,n) not in {(2025,"2"),(2025,"7"),(2026,"2"),(2026,"6")}:
                continue
            v = "CSCW"
        elif not v or v in primary or v in ("SIGMOD","UbiComp","CSCW","FSE"):
            continue
        elif v == "ACL" and (cache / f"acl{year}.xml").exists():
            continue
        elif book != booknames.get(v, v) and not re.fullmatch(re.escape(v)+r" \([1-9]\d*\)",book):
            reason = "Other track"
        if year < 2024 or year > 2027:
            continue
        if v == "ACL" and book != "ACL (1)":
            reason = "Other track"
        if v == "IEEE VIS":
            reason = "VIS proceedings short paper"
        if v in ("SIGIR","ICDE","ACM MM","WWW") and not page_count(row["pages"]):
            reason = "Unconfirmed track"
        if not reason and page_count(row["pages"]) and page_count(row["pages"]) < minpages.get(v, 4):
            reason = "Short or incomplete"
        ee = row.get("ee",[])
        doi = next((u.split("doi.org/")[-1] for u in ee if "doi.org/" in u),"")
        link = next((u for u in ee if "openaccess.thecvf.com" in u), "")
        if not link:
            link = next((u for u in ee if "wikidata.org" not in u), "")
        doc = next((u for u in ee if u.lower().endswith(".pdf")), "")
        if v == "ACL" and doi:
            link = "https://aclanthology.org/" + doi.split("/")[-1] + "/"
            doc = link.rstrip("/") + ".pdf"
        if v == "WWW" and year != 2026:
            continue
        if v == "WWW" and not doi.startswith("10.1145/3774904."):
            continue
        url = "https://dblp.org/" + row["path"].split("#")[0]
        x = dict(title=row["title"],authors=row["authors"],venue=v,year=year,track=book,source=url,url=link,pdf=doc,doi=doi,dblp="https://dblp.org/rec/" + row["key"])
        if v == "SIGIR" and doi in sigir:
            abstract, category, reference = sigir[doi]
            x.update(abstract=abstract, track=category, source=reference)
            if year == 2026 and category not in ("Full","Reproducibility","Perspective"):
                reason = "Other track"
        if link in usenix:
            x["abstract"] = usenix[link]
        if year != int(row["year"]):
            x["publication_year"] = int(row["year"])
        if not reason and v in ("CVPR","ICCV"):
            entry = cvf.pop((v + str(year),norm(row["title"])), None)
            if entry:
                x.update(url=entry["url"],pdf=entry["pdf"],source=entry["source"])
            aligned = cvf_links.get((v + str(year),link)) or cvf_links.get((v + str(year),norm(row["title"])))
            if aligned:
                first, extra = aligned
                if (not link.startswith("https://openaccess.thecvf.com/") and norm(first) and norm(first) in norm(row["authors"])) or link == extra["url"]:
                    x.update(extra)
        yield x, reason
    for x in cvf.values():
        yield x, ""

def db_journals(r,tags):
    by_doi = {}
    for tag in tags:
        if not tag.startswith("journals/"):
            continue
        path = r / "dblp" / (tag.replace("/","_")+".jsonl")
        if not path.exists():
            continue
        for c in rows(path):
            by_doi[c["key"]] = c
    for x in rows(r / "ccf_journal_audit/sweep_full.jsonl"):
        tag = "journals/" + x["journal"]
        y = int(x["year"])
        if tag not in tags or y not in (2024,2025,2026) or tag == "journals/jmlr":
            continue
        code = tag+"/"+x["key"]
        orig = by_doi.get(code,{})
        links = orig.get("ee",[])
        doi = next((u.split("doi.org/")[-1] for u in links if "doi.org/" in u),x.get("doi",""))
        url = next((u for u in links if "wikidata" not in u), "") or ("https://doi.org/"+doi if doi else "https://dblp.org/rec/"+code)
        yield dict(venue=tags[tag],year=y,title=x["title"],authors=x["authors"],url=url,doi=doi,source="https://dblp.org/" + x["url"].split("#")[0],dblp="https://dblp.org/rec/"+code,volume=x["volume"],issue=x.get("number",""),pdfs=[u for u in links if u.lower().endswith(".pdf")]), ""

def attach_arxiv(r, papers):
    targets = defaultdict(list)
    for p in papers:
        if len(norm(p["title"])) >= 20:
            targets[norm(p["title"])].append(p)
    attached = 0
    for ident, title, auth in rows(r / "dblp/axwriters.jsonl"):
        if not re.match(r"2[0-6]\d\d\.\d{4,5}$",ident):
            continue
        matches = targets.get(norm(title))
        if not matches:
            continue
        people = {norm(a) for a in names(auth)}
        for p in matches:
            if int(ident[:2]) > min(26,p["year"] - 1999) or not people.intersection(norm(a) for a in p["authors"]):
                continue
            url = "https://arxiv.org/pdf/" + ident
            if url not in p["pdfs"] and not p.get("arxiv"):
                p["arxiv"] = ident
                p["pdfs"].append(url)
                attached += 1
    print("Aligned arXiv titles and authors", attached, flush=True)

def build(r):
    from sources_reconcile import confirmed_preprints, versions
    from sources_extra import article_links
    from sources_text import source_index, attach_text
    tags = ranking(r)
    secondary = source_index(r)
    counters = defaultdict(Counter)
    records = {}
    by_doi = {}
    dropped = []
    registered = set()
    excluded = set()
    notices = r / "doi/retraction_watch.csv"
    if notices.exists():
        with notices.open(encoding="utf-8-sig",newline="") as src:
            excluded = {x["OriginalPaperDOI"].lower().strip() for x in csv.DictReader(src) if x["RetractionNature"] == "Retraction" and x.get("OriginalPaperDOI")}
    def collect(inputs):
        for x,reason in inputs:
            venue = x.get("venue")
            year = int(x["year"])
            title = clean(x["title"]).rstrip(".")
            stats = counters[venue,year]
            key = norm(title)
            marker = (venue,year,key)
            if marker in registered:
                continue
            registered.add(marker)
            stats["scanned"] += 1
            if reason or not key or nonpaper.search(title) or not x.get("authors") or re.search(r"^(?:correction:|withdrawn\b|editorial:)|RCR report$| (?:retraction|editorial)$",title,re.I):
                stats["out_of_scope"] += 1
                continue
            if x.get("doi","").lower() in excluded:
                stats["retracted"] += 1
                continue
            attach_text(secondary,x,title)
            abstract = clean(x.get("abstract",""))
            stats["with_abstract"] += bool(abstract)
            level = x.get("curated_confidence") or classify(title,abstract,x.get("topic","") or "")
            if not level:
                continue
            p = convert(x)
            p["confidence"] = level
            if not web(p["source"]) or not p["authors"]:
                stats["unresolved"] += 1
                continue
            doi = p["doi"].lower()
            old = records.get(key) or by_doi.get(doi)
            if old:
                stats["duplicate"] += 1
                dropped.append(dict(keep=old["source"],omitted=p["source"],reason="same DOI or normalized title",title=title))
                continue
            records[key] = p
            if doi:
                by_doi[doi] = p
    collect(programs(r))
    print("Program candidates", len(records), flush=True)
    collect(db_conf(r,tags))
    collect(db_journals(r,tags))
    from sources_extra import supplements
    collect(supplements(r))
    print("Combined candidates", len(records), flush=True)
    for omitted, base, reason in versions(list(records.values()),{v for k,v in tags.items() if k.startswith("journals/")}):
        if norm(omitted["title"]) not in records:
            continue
        records.pop(norm(omitted["title"]))
        counters[omitted["venue"],omitted["year"]]["duplicate"] += 1
        dropped.append(dict(keep=base["source"],omitted=omitted["source"],reason=reason,title=omitted["title"]))
    items = list(records.values())
    attach_arxiv(r,items)
    print("Preprint variants",confirmed_preprints(items),flush=True)
    for p in items:
        article_links(p)
        stats = counters[p["venue"],p["year"]]
        stats[p["confidence"]] += 1
        stats["with_link"] += bool(p["pdfs"])
        stats["with_arxiv"] += "arxiv" in p
    ordered = sorted(items,key=lambda p: (["high","medium","review"].index(p["confidence"]),not bool(p["pdfs"]),p["venue"],-p["year"],p["title"]))
    emit(out/"candidates.jsonl",ordered)
    emit(out/"duplicates.jsonl",dropped)
    coverage = []
    for tag,venue in sorted(tags.items(),key=lambda t:t[1]):
        label = venue
        for year in [2024,2025,2026,2027]:
            venue = "ACM SIGOPS ATC" if label=="USENIX ATC" and year>=2026 else label
            c = counters[venue,year]
            if not c and year == 2027:
                continue
            row = dict(venue=venue,year=year,kind="journal" if tag.startswith("journals/") else "conference",directory="https://dblp.org/db/"+tag+"/")
            for name in ["scanned","out_of_scope","with_abstract","duplicate","retracted","unresolved","high","medium","review","with_link","with_arxiv"]:
                row[name] = c[name]
            coverage.append(row)
    write_csv(out/"coverage.csv",coverage)
    print("Scanned",sum(x["scanned"] for x in counters.values()),"deduplicated",len(dropped))
    print(Counter(p["confidence"] for p in items), Counter(p["venue"] for p in items).most_common(24))

def main():
    global out
    arg = argparse.ArgumentParser()
    arg.add_argument("metadata", type=Path)
    arg.add_argument("--out", choices=["data","stage"],default="stage")
    args = arg.parse_args()
    if args.out=="stage":
        out = cache / "stage"
    out.mkdir(exist_ok=True,parents=True)
    build(args.metadata)

if __name__ == "__main__":
    main()
