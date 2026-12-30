import argparse
import hashlib
import html
import re
import subprocess
import time
from html.parser import HTMLParser
from urllib.parse import urljoin
from materials_index import CACHE, DATA, LOGS, ensure, normalized, rows, save, serial

PAGE = re.compile(r"https://www\.usenix\.org/conference/(fast|nsdi|osdi|atc|usenixsecurity)(2[456])/presentation/[\w.-]+")
DECK = re.compile(r"https://www\.usenix\.org/system/files/[\w.-]*slides?[\w.-]*\.pdf", re.I)
VENUES = {"fast":"FAST", "nsdi":"NSDI", "osdi":"OSDI", "atc":"USENIX ATC", "usenixsecurity":"USENIX Security"}

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.title = ""
        self.active = False
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.active = dict(attrs).get("href")
            self.label = ""
        if tag == "title":
            self.in_title = True

    def handle_data(self, data):
        if self.active:
            self.label += data
        if self.in_title:
            self.title += data

    def handle_endtag(self, tag):
        if tag == "a" and self.active:
            self.links.append((self.active, self.label))
            self.active = False
        if tag == "title":
            self.in_title = False

def source_for(item):
    url = item.get("source") or ""
    m = PAGE.fullmatch(url)
    if not m or int(item["year"]) != 2000 + int(m[2]) or normalized(item["venue"]) != normalized(VENUES[m[1]]):
        return None
    return url

def lookup(items, limit, gap):
    ensure()
    root = CACHE / "usenix"
    root.mkdir(exist_ok=True)
    wait_until = 0
    saved, log = [], []
    for record in items:
        url = source_for(record)
        if not url:
            continue
        key = hashlib.sha256(url.encode()).hexdigest()[:20]
        path = root / f"{key}.html"
        if not path.is_file():
            if limit <= 0:
                continue
            limit -= 1
            time.sleep(max(0, wait_until - time.monotonic()))
            output = subprocess.run(["curl", "-fsS", "--globoff", "--proto", "=https", "--compressed", "--max-filesize", "2500000", "--max-time", "50", "--connect-timeout", "14", "-A", "LLMImage/1.0 (academic figure index)", "-w", "%{http_code}", url], capture_output=True)
            code = output.stdout[-3:].decode("ascii", "ignore")
            wait_until = time.monotonic() + gap
            if output.returncode or code != "200":
                log.append(dict(pid=record["id"], source=url, status="http", code=code))
                if code in ("401", "403", "429", "503"):
                    limit = 0
                continue
            page = output.stdout[:-3].decode("utf8", "replace")
            if "<html" not in page.lower() or "</html>" not in page.lower():
                log.append(dict(pid=record["id"], source=url, status="unexpected response"))
                continue
            save(path, page)
        parsed = Links()
        parsed.feed(path.read_text("utf8"))
        title = html.unescape(parsed.title.rsplit("|", 1)[0].strip())
        links = [urljoin(url, link) for link, label in parsed.links if "slide" in label.lower() and DECK.fullmatch(urljoin(url, link))]
        entry = dict(pid=record["id"], source=url, title=title, slides=links)
        if normalized(record["title"]) != normalized(title):
            entry["status"] = "title mismatch"
        elif not links:
            entry["status"] = "no public slides"
        else:
            entry["status"] = "matched"
            saved.append(dict(title=record["title"], venue=record["venue"], year=record["year"], authors=[], event=url, links=[url], evidence=url, listing=url, modified="", assets={"slides":links[0]}))
        log.append(entry)
        print(entry["pid"], entry["status"], links, flush=True)
    existing = {row["evidence"]: row for row in rows(DATA / "usenix.jsonl")}
    existing.update((row["evidence"],row) for row in saved)
    save(DATA / "usenix.jsonl", "".join(serial(row) + "\n" for row in existing.values()))
    save(LOGS / "usenix.jsonl", "".join(serial(row) + "\n" for row in log))
    return saved

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--gap", type=float, default=6)
    options = ap.parse_args()
    lookup(rows(DATA / "latest.jsonl"), options.limit, max(5, options.gap))

