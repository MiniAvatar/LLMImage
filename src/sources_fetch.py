import argparse
import hashlib
import json
import re
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

root = Path(__file__).resolve().parents[1]
cache = root / "cache" / "sources"
logs = root / "logs" / "sources"

feeds = {f"acl{year}.xml": f"https://raw.githubusercontent.com/acl-org/acl-anthology/master/data/xml/{year}.acl.xml" for year in (2024, 2025, 2026)}
feeds.update({f"{name}.html": f"https://openaccess.thecvf.com/{name}?day=all" for name in ("CVPR2024", "CVPR2025", "CVPR2026", "ICCV2025")})
feeds.update({
    "sigmod27.html": "https://2027.sigmodconf.hosting.acm.org/sigmod_papers.shtml",
    "sigmod26.html": "https://2026.sigmod.org/sigmod_papers.shtml",
    "sigmod25.html": "https://2025.sigmod.org/sigmod_papers.shtml",
    "sigmod24.html": "https://2024.sigmod.org/program_sigmod.shtml",
    "ubicomp24.html": "https://www.ubicomp.org/ubicomp-iswc-2024/imwut_papers/",
    "ubicomp25.html": "https://www.ubicomp.org/ubicomp-iswc-2025/imwut_papers/",
    "ubicomp26.html": "https://www.ubicomp.org/ubicomp-iswc-2026/imwut-papers/",
    "www26short.html": "https://www2026.thewebconf.org/accepted/short-papers.html",
    "issta26.html": "https://conf.researchr.org/track/issta-2026/issta-2026-research-papers",
    "ase26.html": "https://conf.researchr.org/track/ase-2026/ase-2026-research-track",
    "u24.html": "https://www.ubicomp.org/ubicomp-iswc-2024/conference-program/",
    "u25.html": "https://ubicomp.org/ubicomp-iswc-2025/program/",
    "u26.html": "https://www.ubicomp.org/ubicomp-iswc-2026/accepted-papers/",
    "micro26.html": "https://microarch.org/micro59/program/",
    "ccs26.html": "https://www.sigsac.org/ccs/CCS2026/program/accepted-papers.html",
    "atc26.html": "https://atc.sigops.org/2026/accepted.html",
    "focs26.html": "https://focs.computer.org/2026/accepted-papers/",
    "rtss26.html": "https://2026.rtss.org/program/program/",
    "vis25.html": "https://ieeevis.org/year/2025/info/program/papers_list",
    "vis24.html": "https://ieeevis.org/year/2024/program/event_v-full.html",
    "vis24papers.html": "https://ieeevis.org/year/2024/program/papers.html",
    "icse27.html": "https://conf.researchr.org/track/icse-2027/icse-2027-research-track",
    "atc26program.html": "https://atc.sigops.org/2026/schedule.html",
    "sc26index.html": "https://sc26.supercomputing.org/proceedings/papers/index.html",
    "vldb27.html": "https://www.vldb.org/2027/call-for-research-track.html",
    "vldb2026.json": "https://api.crossref.org/journals/2150-8097/works?filter=from-pub-date:2026-07-01,until-pub-date:2026-12-31&rows=650&select=title,DOI,published,volume,issue,author,page",
    "pacmse.json": "https://api.crossref.org/journals/2994-970X/works?filter=from-pub-date:2024-01-01,until-pub-date:2026-12-31&rows=950&select=title,DOI,published,volume,issue,abstract,author",
    "vis26.html": "https://ieeevis.org/year/2026/program/content/",
    "oops26.html": "https://conf.researchr.org/track/splash-2026/oopsla-2026",
    "sc26papers.html": "https://sc26.supercomputing.org/program/papers/",
    "sc26schedule.html": "https://sc26.conference-program.com/",
    "cvf24.json": "https://raw.githubusercontent.com/papercopilot/paperlists/main/cvpr/cvpr2024.json",
    "cvf25.json": "https://raw.githubusercontent.com/papercopilot/paperlists/main/iccv/iccv2025.json",
    "cvpr25.json": "https://raw.githubusercontent.com/papercopilot/paperlists/main/cvpr/cvpr2025.json",
    "cvpr26index.html": "https://hongsong-wang.github.io/CVPR2026/",
    "sigir24.html": "https://sigir-2024.github.io/proceedings",
    "sigir25.html": "https://sigir2025.dei.unipd.it/proceedings.html",
    "sigir26.html": "https://sigir2026.org/program.html",
})
for volume in range(17,21):
    feeds[f"pvldb{volume}.html"] = f"https://www.vldb.org/pvldb/volumes/{volume}/"

for event in ("usenixsecurity", "osdi", "fast", "nsdi", "atc"):
    for y in range(24, 27 if event != "atc" else 26):
        feeds[f"usenix-{event}{y}.html"] = f"https://www.usenix.org/conference/{event}{y}/technical-sessions"

crossref = {
    "dac24": ("Proceedings of the 61st ACM/IEEE Design Automation Conference", "10.1145"),
    "dac25": ("2025 62nd ACM/IEEE Design Automation Conference (DAC)", "10.1109"),
    "dac26": ("Proceedings of the 63rd ACM/IEEE Design Automation Conference", "10.1145"),
    "sc26": ("Proceedings of the International Conference for High Performance Computing, Networking, Storage and Analysis", "10.1145"),
    "sc26ieee": ("SC26: The International Conference for High Performance Computing, Networking, Storage and Analysis", "10.1109"),
    "sigir25": ("Proceedings of the 48th International ACM SIGIR Conference on Research and Development in Information Retrieval", "10.1145"),
    "ccs26": ("Proceedings of the 2026 ACM SIGSAC Conference on Computer and Communications Security", "10.1145"),
    "mm26a": ("Proceedings of the 34th ACM International Conference on Multimedia", "10.1145"),
    "mm26b": ("Proceedings of the 34th ACM International Conference on Multimedia", "10.1145"),
}
for key, (title, prefix) in crossref.items():
    year = "20"+key[-2:] if key[-1].isdecimal() else "2026"
    params = {"query.container-title":title, "filter":f"from-pub-date:{year}-01-01,until-pub-date:{year}-12-31,type:proceedings-article,prefix:{prefix}", "select":"DOI,title,author,page,container-title,published", "rows":1000 if key.startswith("mm") else 760, "offset":1000 if key == "mm26b" else 0}
    feeds[key+".json"] = "https://api.crossref.org/works?" + urlencode(params)

def fetch(name, url):
    path = cache / name
    if path.exists():
        return True
    record = dict(name=name, url=url, time=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    try:
        with urlopen(Request(url, headers={"User-Agent": "LLMImage/1.0 (bibliographic metadata; limited batch)"}), timeout=35) as resp:
            body = resp.read(40000001)
            if resp.status != 200 or b"not a bot" in body[:800] or len(body) > 40000000 or len(body) < 500:
                raise ValueError("Unexpected metadata size")
            if name.endswith(".xml") and b"collection" not in body[:1024]:
                raise ValueError("Unexpected XML format")
            record.update(status=resp.status, size=len(body), sha256=hashlib.sha256(body).hexdigest(), final=resp.geturl())
            temp = path.with_suffix(path.suffix + ".part")
            temp.write_bytes(body)
            temp.replace(path)
    except Exception as exc:
        record.update(error=str(exc))
    print(name, record.get("size", record.get("error")), flush=True)
    with (logs / "fetch.jsonl").open("a", encoding="utf8") as log:
        log.write(json.dumps(record, ensure_ascii=False) + "\n")
    time.sleep(4.5 if name.startswith(("usenix-","vis24/","article/")) else 1.8)
    return "error" not in record

def linked_pages():
    from lxml import html
    from urllib.parse import urljoin
    (cache/"vis24").mkdir(exist_ok=True)
    (cache/"article").mkdir(exist_ok=True)
    stop_after = 3
    for name in ("vis24.html","sc26index.html","atc26program.html"):
        fetch(name,feeds[name])
    if (cache/"vis24.html").exists():
        doc = html.fromstring((cache/"vis24.html").read_bytes())
        failures = 0
        for href in sorted(set(doc.xpath('//h3[@class="session-list-session"]/a/@href'))):
            if re.fullmatch(r"session_(?:full|awards)\d+\.html",href):
                ok = fetch("vis24/"+href,urljoin(feeds["vis24.html"],href))
                failures = 0 if ok else failures + 1
                if failures >= stop_after:
                    break
    results = cache/"stage"/"candidates.jsonl"
    if not results.exists():
        return
    failures = {}
    allow = r"https://(?:www\.usenix\.org/conference/(?:usenixsecurity|osdi|atc|fast|nsdi)2[456]/presentation/[\w-]+|www\.ndss-symposium\.org/ndss-paper/[\w-]+/?)"
    for line in results.read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        url = row["source"]
        if row["pdfs"] or row["confidence"] == "review" or not re.fullmatch(allow,url):
            continue
        host = url.split("/")[2]
        if failures.get(host,0) >= stop_after:
            continue
        key = hashlib.sha256(url.encode()).hexdigest()[:20]
        ok = fetch("article/"+key+".html",url)
        failures[host] = 0 if ok else failures.get(host,0) + 1

def main():
    arg = argparse.ArgumentParser()
    arg.add_argument("keys", nargs="*")
    arg.add_argument("--linked-pages",action="store_true")
    args = arg.parse_args()
    cache.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    if args.linked_pages:
        linked_pages()
        return
    for name, url in feeds.items():
        if not args.keys or name in args.keys:
            fetch(name, url)

if __name__ == "__main__":
    main()
