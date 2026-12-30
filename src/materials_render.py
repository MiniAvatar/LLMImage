import collections
import hashlib
import io
import json
import re
import numpy as np
import pymupdf
from PIL import Image, ImageOps
from materials_index import CACHE, DATA, LOGS, MEDIA, ROOT, normalized, rows, save, serial

def representative_colors(image):
    scale = min(1.0, 594 / max(image.size))
    sampled = image.resize(tuple(round(d * scale) for d in image.size), Image.Resampling.NEAREST)
    values = np.asarray(sampled.convert("RGB")).reshape(-1, 3).astype(np.int32)
    lum = values.mean(axis=1)
    clean = values[lum < 238]
    if not clean.size:
        clean = values
    buckets = (clean // 20) @ np.array([169, 13, 1])
    totals = np.bincount(buckets)
    ordered = clean[np.argsort(buckets, kind="stable")]
    offsets = np.cumsum(totals)
    pool = []
    for index in np.argsort(-totals)[:80]:
        n = totals[index]
        if n < 4:
            break
        group = ordered[offsets[index] - n:offsets[index]]
        p = group[np.argmin(np.sum((group - group.mean(axis=0)) ** 2, axis=1))]
        chroma = int(np.ptp(p))
        score = float(n) ** .46 * (.23 + min(1.3, chroma / 75))
        pool.append((score, p))
    colors = []
    for separation, saturation, limit in ((76, 35, 4), (70, 16, 4), (62, 0, 5), (42, 7, 5), (35, 0, 5)):
        for _, p in sorted(pool, key=lambda t: -t[0]):
            if len(colors) >= limit:
                break
            if int(np.ptp(p)) >= saturation and all(float(np.linalg.norm(q - p)) >= separation for q in colors):
                colors.append(p)
    if not colors:
        colors.append(clean[0])
    return ["#%02x%02x%02x" % tuple(int(c) for c in p) for p in colors]

def palette(image):
    sample = image.copy()
    sample.thumbnail((300, 300), Image.Resampling.BILINEAR)
    array = np.asarray(sample, dtype=np.float32)
    light = array.mean(axis=-1)
    chroma = array.max(axis=-1) - array.min(axis=-1)
    ink = float((light < 225).mean())
    color = float((chroma > 35).mean())
    edge = float((np.abs(np.diff(light, axis=0)) > 28).mean())
    if ink >= .9998 and edge > .012:
        ink = float((light > np.median(light) + 28).mean())
    quality = min(1, edge / .115) + min(1, color / .15) + max(0, 1 - abs(ink - .28) * 2.3)
    return representative_colors(image), round(quality, 4), ink

def encode(frame, quality):
    stream = io.BytesIO()
    frame.save(stream, format="WEBP", quality=quality, method=3)
    return stream.getvalue()

def page_asset(frame, poster, pending):
    colors, score, ink = palette(frame)
    full = encode(frame, 88 if poster else 85)
    preview = frame.copy()
    preview.thumbnail((576, 470), Image.Resampling.LANCZOS)
    small = encode(preview, 78)
    stamp = hashlib.sha256(full + b"/" + small).hexdigest()[:20]
    directory = MEDIA / stamp[:2]
    directory.mkdir(exist_ok=True)
    size = 0
    for suffix, stream in [("", full), ("t", small)]:
        out = directory / f"{stamp}{suffix}.webp"
        if not out.is_file() and out not in pending:
            pending[out] = stream
            size += len(stream)
    folder = directory.relative_to(ROOT).as_posix()
    result = dict(src=f"{folder}/{stamp}.webp", thumb=f"{folder}/{stamp}t.webp", w=frame.width, h=frame.height, palette=colors)
    return result, size, score, ink

def render_poster(path):
    if path.suffix == ".pdf":
        with pymupdf.open(path) as doc:
            if len(doc) != 1:
                raise ValueError("Expected a one-page poster")
            bounds = doc[0].rect
            scale = 3024.0 / max(bounds.width, bounds.height)
            pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False, annots=False)
            return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    with Image.open(path) as raw:
        if raw.format not in {"PNG", "JPEG", "WEBP"} or raw.width * raw.height > 48000000 or max(raw.size) < 950:
            raise ValueError(f"Unexpected poster size {raw.size}")
        image = ImageOps.exif_transpose(raw)
        image.thumbnail((3024, 3024), Image.Resampling.LANCZOS)
        if image.mode in ("RGBA", "LA") or "transparency" in image.info:
            rgba = image.convert("RGBA")
            page = Image.new("RGB", rgba.size, "white")
            page.paste(rgba, mask=rgba.getchannel("A"))
        else:
            page = image.convert("RGB")
        return page

def pdf_frames(doc):
    for page in doc:
        bounds = page.rect
        scale = 1440.0 / max(bounds.width, bounds.height)
        if not (0 < scale <= 10) or min(bounds.width, bounds.height) * scale < 350:
            raise ValueError("Suspicious slide size")
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False, annots=False)
        yield Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)

def title_evidence(doc, title):
    line = " ".join(doc[n].get_text()[:2800] for n in range(min(2, len(doc))))
    key = normalized(line)
    terms = set(re.findall(r"[a-z0-9]{4,}", title.lower())) - {"with", "from", "language", "model", "models", "large", "using", "towards", "through"}
    if len(key) < 18 or not terms:
        return "image"
    ratio = sum(t in key for t in terms) / len(terms)
    return "verified" if ratio > .45 else "review"

def notices(doc):
    warning = re.compile(r"\b(confidential|internal (?:use )?only|(?:do not|not for) (?:copy|distribut\w*|circulat\w*|shar\w*|public\w*|redistribut\w*|release|reproduc\w*)|proprietary and private|private and proprietary)\b|严禁转载|禁止外传|内部资料|禁止传播|不予公开|保密资料", re.I)
    found = {}
    for n, page in enumerate(doc, 1):
        lines = " ".join(page.get_text().split())
        match = warning.search(lines)
        if match:
            found[str(n)] = match.group(0)
    return found

def process(path, item, sha, limit=None):
    pages, scores = [], []
    pending = {}
    size = 0
    poster = item["kind"] == "poster"
    warnings = {}
    if poster:
        if path.suffix == ".pdf" and item.get("verifiedHash") != sha:
            raise ValueError("Changed one-page poster")
        if path.suffix == ".pdf":
            with pymupdf.open(path) as doc:
                warnings = notices(doc)
        frame = render_poster(path)
        pivot, size, score, ink = page_asset(frame, True, pending)
        if not (.012 < ink < .9998):
            raise ValueError("Potential blank poster")
        pages.append(pivot)
        scores.append(score)
        title_state = "image"
    else:
        with pymupdf.open(path) as doc:
            if doc.needs_pass or not 2 <= len(doc) <= 120 or doc[0].rect.width < doc[0].rect.height:
                raise ValueError(f"Check slide deck: {len(doc)} pages, aspect {doc[0].rect.width / doc[0].rect.height:.2f}")
            title_state = title_evidence(doc, item["title"])
            warnings = notices(doc)
            for index, frame in enumerate(pdf_frames(doc)):
                page, amount, score, ink = page_asset(frame, False, pending)
                size += amount
                if limit is not None and size > limit:
                    raise OverflowError("Media budget reached")
                pages.append(page)
                scores.append(score - .5 * (index == 0) - .3 * (index == len(doc) - 1))
    cover = 1 + max(range(len(scores)), key=scores.__getitem__)
    if limit is not None and size > limit:
        raise OverflowError("Media budget reached")
    for out, content in pending.items():
        temp = out.with_suffix(".part")
        temp.write_bytes(content)
        temp.replace(out)
    extra = {"notices": warnings} if warnings else {}
    return dict(**item, sha256=sha, pages=pages, cover=cover, titleCheck=title_state, colorVersion=2, **extra), size

def resample():
    for path in (CACHE / "state").glob("*.json"):
        record = json.loads(path.read_bytes())
        if record.get("colorVersion") == 2:
            continue
        for p in record["pages"]:
            with Image.open(ROOT / p["src"]) as image:
                p["palette"] = representative_colors(image)
        record["colorVersion"] = 2
        save(path, serial(record))

def publish(entries, manifest=DATA / "talks.jsonl", report=LOGS / "published.json"):
    items = []
    records = {(j["id"],j.get("url"),j.get("sha256")) for j in rows(LOGS / "jobs.jsonl") if j.get("sha256")}
    done, dup, mismatch = set(), [], []
    notes = {r["id"]:r for r in rows(DATA / "manual.jsonl")}
    alternate = {note["alternateFor"]: note for note in notes.values() if note.get("alternateFor")}
    rejected = []
    for job in entries:
        marker = CACHE / "state" / (job["id"] + ".json")
        if not marker.is_file():
            continue
        item = json.loads(marker.read_bytes())
        if item.get("url") not in (None, "", job["url"]) or (job["id"], job["url"], item["sha256"]) not in records:
            mismatch.append(job["id"])
            continue
        for key in ("url", "evidence", "listing"):
            item[key] = job[key]
        item["matched"] = job["matched"]
        review = notes.get(job["id"], {})
        if job["id"] in alternate:
            extra = alternate[job["id"]]
            item["alternate"] = extra["url"]
            item["alternateSha256"] = extra["sha256"]
        accepted = review.get("approved") and review.get("sha256") == item["sha256"]
        if review.get("exclude") or ((item.get("titleCheck") == "review" or item.get("notices")) and not accepted):
            rejected.append(job["id"])
            continue
        if accepted:
            item["titleCheck"] = "manual"
        if review.get("cover"):
            cover = int(review["cover"])
            if not 1 <= cover <= len(item["pages"]):
                raise ValueError(job["id"])
            item["cover"] = cover
        if item["sha256"] in done:
            dup.append(job["id"])
            continue
        done.add(item["sha256"])
        items.append(item)
    items.sort(key=lambda x: notes.get(x["id"], {}).get("rank", 999999))
    save(manifest, "".join(serial(i) + "\n" for i in items))
    status = dict(available=collections.Counter(j["kind"] for j in entries), ready=collections.Counter(i["kind"] for i in items), papers=len({i["pid"] for i in items}), slide_pages=sum(len(i["pages"]) for i in items if i["kind"] == "slides"), duplicates=dup, changed=mismatch, review=rejected)
    save(report, json.dumps(status, indent=2))
    return status

if __name__ == "__main__":
    import sys
    if "--resample" in sys.argv:
        resample()
    print(publish(list(rows(DATA / "available.jsonl"))))

