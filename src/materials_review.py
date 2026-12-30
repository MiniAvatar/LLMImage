import argparse
import json
from PIL import Image, ImageDraw, ImageFont
from materials_index import CACHE, DATA, ROOT, rows

OUT = ROOT / "review/materials"

def grid(items, prefix, cols, lines, w, h):
    out = []
    groups = cols * lines
    for start in range(0, len(items), groups):
        part = items[start:start+groups]
        frame = Image.new("RGB", (cols * w, (h + 30) * ((len(part) + cols - 1) // cols)), "#e9edf4")
        draw = ImageDraw.Draw(frame)
        font = ImageFont.load_default(size=15)
        for i, (image, text) in enumerate(part):
            x, y = w * (i % cols), (h + 30) * (i // cols)
            with Image.open(ROOT / image) as raw:
                raw.thumbnail((w - 8, h - 4), Image.Resampling.LANCZOS)
                frame.paste(raw, (x + (w - raw.width) // 2, y + (h - raw.height) // 2))
            draw.text((x + 9, y + h + 2), text, fill="#16213d", font=font)
        target = OUT / f"{prefix}-{1 + start // groups}.jpg"
        frame.save(target, quality=92, subsampling=0)
        out.append(target.name)
    print(prefix, len(items), "images,", " ".join(out))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all-pages", action="store_true")
    ap.add_argument("--title-check", action="store_true")
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--limit", type=int, default=450)
    ap.add_argument("--prefix", default="")
    options = ap.parse_args()
    OUT.mkdir(exist_ok=True, parents=True)
    selected = {r["id"]: r for r in rows(DATA / "talks.jsonl")}
    slides = []
    posters = []
    for index, row in enumerate(rows(DATA / "available.jsonl")):
        marker = CACHE / "state" / f"{row['id']}.json"
        if not marker.is_file() or (options.ids and row["pid"] not in options.ids):
            continue
        item = selected[row["id"]] if row["id"] in selected else json.loads(marker.read_bytes())
        if options.title_check and item.get("titleCheck") != "review":
            continue
        key = f"{item['pid']} {item['venue']}{str(item['year'])[2:]}"
        if item["kind"] == "poster":
            posters.append((item["pages"][0]["thumb"], key))
        else:
            for n, page in enumerate(item["pages"], 1):
                if options.all_pages or n == (1 if options.title_check else item["cover"]):
                    slides.append((page["thumb"], f"{key} #{n}"))
        if len(slides) + len(posters) >= options.limit:
            break
    grid(posters, options.prefix + "posters", 3, 4, 480, 342)
    grid(slides, options.prefix + "slides", 4, 6, 369, 221)

if __name__ == "__main__":
    main()

