import argparse
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path
from index_sources import cache, emit, names, norm, rows

token = re.compile("[a-z0-9]+")
skip = set("the a and with for from on to toward towards of in is are an at by or as learning language models model large llm llms".split())

def words(t):
    return set(token.findall(t.lower())) - skip

def small_title(t):
    t = re.sub(r"^(?:position(?: paper)?\s*[:\-]\s*)", "", t, flags=re.I)
    t = re.sub(r"\[(?:experiments (?:and|&) analysis|research|industry|demo|reproducibility|position paper|full paper|TVCG|Honorable Mention|Best Paper|Best Paper Award)\]\s*$", "", t, flags=re.I)
    return norm(t)

def author_set(p):
    return {norm(a) for a in p["authors"] if len(norm(a)) >= 5}

def similarity(a,b):
    s,t = small_title(a), small_title(b)
    if min(len(s),len(t)) < 15:
        return 0
    if s == t:
        return 1.0
    if min(len(s),len(t)) / max(len(s),len(t)) < .55:
        return 0
    u,v = words(a),words(b)
    if len(u & v) < 2 and min(len(u),len(v)) > 3:
        return 0
    atoms = len(u & v) / max(len(u | v),1)
    if atoms < .3 and len(u | v) >= 4:
        return 0
    chars = SequenceMatcher(None,s,t,autojunk=False).ratio()
    return max(.8*chars+.2*atoms, .9*atoms+.1*chars)

def candidate_pairs(items):
    authors = [author_set(x) for x in items]
    index = defaultdict(list)
    seen = set()
    for i,p in enumerate(items):
        for a in sorted(authors[i]):
            for j in index[a]:
                if (j,i) in seen:
                    continue
                common = authors[i] & authors[j]
                if len(common) < 2 and len(common) != min(len(authors[i]),len(authors[j])):
                    continue
                if len(common)/min(len(authors[i]),len(authors[j])) < .25:
                    continue
                seen.add((j,i))
                pair = items[j]
                score = similarity(pair["title"],p["title"])
                if score >= .62:
                    yield dict(score=round(score,4),shared=len(common),a=pair["title"],b=p["title"],from_a=pair["source"],from_b=p["source"],venue_a=pair["venue"],venue_b=p["venue"])
            index[a].append(i)

def arxiv_pairs(metadata, items):
    targets = [x for x in items if x.get("preprint_match") or not x.get("arxiv") and not any("arxiv.org/" in u for u in x["pdfs"])]
    ids = {u.split("/")[-1] for p in items if not p.get("preprint_match") for u in p["pdfs"] if u.startswith("https://arxiv.org/pdf/")}
    index = defaultdict(set)
    authors = [author_set(p) for p in targets]
    for j,p in enumerate(targets):
        for a in authors[j]:
            index[a].add(j)
    for ident,title,raw in rows(metadata / "dblp/axwriters.jsonl"):
        if not re.match(r"2[2-6]\d\d\.\d{4,5}$", ident) or ident in ids:
            continue
        who = {norm(a) for a in names(raw) if len(norm(a)) >= 5 and norm(a) in index}
        if not who:
            continue
        candidates = Counter(j for a in who for j in index[a])
        for j,n in candidates.items():
            if n < 2 and n != len(authors[j]):
                continue
            if n / len(authors[j]) < .4:
                continue
            p = targets[j]
            if not -1 <= p["year"]-(2000 + int(ident[:2])) <= 3:
                continue
            score = similarity(title,p["title"])
            if score >= .66:
                yield dict(score=round(score,4),shared=n,authors=len(authors[j]),title=p["title"],preprint=title,arxiv=ident,source=p["source"],venue=p["venue"],year=p["year"],confidence=p["confidence"])

def confirmed_preprints(items):
    source = cache/"possible_preprints.jsonl"
    if not source.exists():
        return 0
    matches = [x for x in rows(source) if x["score"] >= .92 and x["shared"] >= 2 and x["shared"]/x["authors"] >= .6]
    counts = Counter(x["arxiv"] for x in matches)
    titles = Counter(x["title"] for x in matches)
    by_title = {x["title"]: x for x in matches if counts[x["arxiv"]] == 1 and titles[x["title"]] == 1}
    reserved = {u.split("/")[-1] for p in items for u in p["pdfs"] if u.startswith("https://arxiv.org/pdf/")}
    added = 0
    for p in items:
        m = by_title.get(p["title"])
        if not m or m["arxiv"] in reserved or p.get("arxiv"):
            continue
        p["arxiv"] = m["arxiv"]
        p["preprint_title"] = m["preprint"]
        p["preprint_match"] = dict(similarity=m["score"],shared_authors=m["shared"])
        p["pdfs"].append("https://arxiv.org/pdf/"+m["arxiv"])
        reserved.add(m["arxiv"])
        added += 1
    return added

def versions(items, journals):
    judged = {
        "10.1109/tpami.2026.3728858": "multi-level optimal transport for universal cross-tokenizer",
        "10.1109/tpami.2026.3725415": "exploiting vision language model for training-free 3d point cloud",
        "10.1109/tpami.2026.3664873": "mixture compressor for mixture-of-experts",
        "10.1109/tpami.2025.3597942": "boosting continual learning of vision-language models via mixture-of-experts adapters",
        "10.1109/tkde.2026.3658627": "a zero-training error correction system with large language models",
        "10.1109/tkde.2025.3637552": "towards explainable harmful meme detection",
        "10.1109/tpami.2026.3689780": "in-context learning for zero-shot medical report generation",
        "10.1109/tpami.2025.3528042": "erq: error reduction for post-training quantization of vision transformers",
        "10.1109/tpami.2025.3629605": "merging multi-task models via weight-ensembling mixture of experts",
        "10.1109/tpami.2026.3659168": "unleashing the power of task-specific directions in parameter efficient fine-tuning",
        "10.1109/tpami.2025.3545652": "upam: unified prompt attack in text-to-image generation models",
        "10.1109/tpami.2026.3691448": "mma: multi-modal adapter for vision-language models",
        "10.1145/3796239": "librelog: accurate and efficient unsupervised",
        "10.1109/tpami.2026.3656175": "evaluating and analyzing relationship hallucinations in large vision-language models",
        "10.1109/tpami.2026.3712736": "moe-gs: mixture of experts for dynamic gaussian splatting",
    }
    named = defaultdict(list)
    tvcg = []
    conferences = []
    for p in items:
        if p["venue"] == "TVCG":
            tvcg.append(p)
        if p["venue"] not in journals and p["venue"] != "IEEE VIS":
            conferences.append(p)
            label = p["title"].split(":")[0]
            if 3 < len(label) < 20 and ":" in p["title"]:
                named[norm(label)].append(p)
    for p in items:
        title = p["title"]
        auth = author_set(p)
        if p["venue"] == "IEEE VIS":
            for base in tvcg:
                if len(auth & author_set(base)) >= 2 and (similarity(title,base["title"]) >= .9 or (auth == author_set(base) and similarity(title,base["title"]) >= .75)):
                    yield p, base, "conference presentation of journal article"
                    break
            continue
        if p["venue"] not in journals:
            continue
        if p["source"] == "https://www.jmlr.org/papers/v27/25-2137.html":
            same = [x for x in conferences if norm(x["title"]) == "discoveryofthehiddenworldwithlargelanguagemodels"]
        elif p["doi"].lower() in judged:
            prefix = norm(judged[p["doi"].lower()])
            same = [x for x in conferences if norm(x["title"]).startswith(prefix)]
        elif ":" in title:
            same = named.get(norm(title.split(":")[0]),[])
        else:
            same = []
        matches = [q for q in same if len(auth & author_set(q)) >= 2 and len(auth & author_set(q)) / min(len(auth),len(author_set(q))) >= .45]
        if len(matches) == 1:
            yield p, matches[0], "related journal version, overlapping authors and model or reviewed title"

def main():
    arg = argparse.ArgumentParser()
    arg.add_argument("metadata",type=Path)
    arg.add_argument("--index",type=Path,default=cache/"stage"/"candidates.jsonl")
    args = arg.parse_args()
    papers = list(rows(args.index))
    pairs = sorted(candidate_pairs(papers),key=lambda x:-x["score"])
    emit(cache / "similar_titles.jsonl",pairs)
    print("Near titles",len(pairs),Counter(int(x["score"]*10) for x in pairs),flush=True)
    matches = sorted(arxiv_pairs(args.metadata,papers),key=lambda x:-x["score"])
    emit(cache / "possible_preprints.jsonl",matches)
    print("Preprint title changes",len(matches),Counter(int(x["score"]*10) for x in matches))

if __name__ == "__main__":
    main()
