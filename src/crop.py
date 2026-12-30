from __future__ import annotations

import os
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pymupdf as pdf
from PIL import Image, ImageOps


VERSION = "1.8"
SCALE = 2
FIGURE = re.compile(
    r"^(?:(Supplementary|Supplemental|Extended Data|Appendix|Suppl\.?)\s*)?"
    r"Fig(?:ure)?\.?\s*\(?\s*([A-Z]{0,2}\s*[-.]?\s*\d{1,3}(?:\.\d+)?)\s*\)?\s*"
    r"([:.|—–])\s*(.*)$", re.I
)
PROSE_REF = re.compile(r"^(?:and|or|the same|we also|as shown|in Fig(?:ure)?|see Fig(?:ure)?|this is|we can see)\b", re.I)
OTHER = re.compile(r"^(?:Table|Listing|Algorithm)\s+(?:[A-Z][.-]?)?\d+\s*(?:[.:]|$)", re.I)
SUBFIG = re.compile(r"^\(?[a-z]\)(?:\s|$)", re.I)
FIG_START = re.compile(r"^(?:(?:supp|extended|appendix)\S*\s*)?(?:fig(?:ure)?\.?)(?:\s+|$|\d)", re.I)
WORDS = re.compile(r"[A-Za-z]{2,}")
BOXED = re.compile(r"\b(prompt|template|transcript|interface|instruction|dialogue|conversation|case study)\b", re.I)
SECTION = re.compile(r"^(?:Appendix\s+)?(?:[A-Z]|[IVX]{2,5}|[1-9]\d?)(?:\.\d{1,2}){0,4}\.?(?:\s+|$)")
BOLD = re.compile(r"bold|cmbx|medi|black|demi|heavy", re.I)
PLAIN_LABEL = re.compile(r"Fig(?:ure)?\.?\s*(?:[A-Z]{1,2}[.-]?)?\d{1,3}(?:\.\d+)?", re.I)


@dataclass(slots=True)
class Line:
    text: str
    left: float
    right: float
    base: float
    size: float
    font: str
    block: int
    pos: int
    label_end: int = 0

    @property
    def width(self):
        return self.right - self.left

    @property
    def mid(self):
        return (self.left + self.right) / 2


@dataclass(slots=True)
class Anchor:
    line: Line
    number: str
    caption: str
    end: float
    left: float
    right: float
    weak: bool

    @property
    def mid(self):
        return (self.left + self.right) / 2


@dataclass(slots=True)
class Paper:
    size: float
    font: str
    left: float
    right: float
    split: float
    columns: bool


def line_data(page):
    flags = pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES & ~pdf.TEXT_PRESERVE_LIGATURES
    lines = []
    for group in page.get_text("dict", flags=flags)["blocks"]:
        for pos, entry in enumerate(group.get("lines", ())):
            spans = entry["spans"]
            if entry["dir"][0] < .93 or not spans:
                continue
            raw = "".join(s["text"] for s in spans)
            if not raw.strip():
                continue
            text = " ".join(unicodedata.normalize("NFKC", raw).replace("\u00ad", "").replace("\u200b", "").split())
            main = max(spans, key=lambda s: len(s["text"].strip()))
            x, _, r, _ = entry["bbox"]
            if text and r > x and 3 <= main["size"] < 70:
                label_end = 0
                if not pos and FIG_START.match(text):
                    label = ""
                    for span in spans:
                        if not (span["flags"] & 16 or BOLD.search(span["font"])):
                            break
                        label += span["text"]
                    label = " ".join(label.split())
                    if PLAIN_LABEL.fullmatch(label) and (text == label or text.startswith(label + " ")):
                        label_end = len(label)
                    if not label_end and (match:=PLAIN_LABEL.match(text)) and text[match.end():].startswith(" "):
                        prefix = ""
                        for span in spans:
                            first = span["text"].strip()
                            if first and PLAIN_LABEL.fullmatch(" ".join(prefix.split())) and (span["flags"] & 16 or BOLD.search(span["font"])):
                                label_end = match.end()
                                break
                            prefix += span["text"]
                            if len(" ".join(prefix.split())) > match.end():
                                break
                lines.append(Line(text[:2000], x, r, main["origin"][1], main["size"], main["font"], group["number"], pos, label_end))
    return lines


def style(pages, width):
    lines = [l for rows in pages[:10] for l in rows if 7 <= l.size <= 15 and len(l.text) >= 30
             and l.width > width * .245 and l.text.count(" ") >= 4]
    if not lines:
        return Paper(10, "", .12 * width, .88 * width, .5 * width, False)
    (size, font), _ = Counter((round(l.size, 1), l.font) for l in lines).most_common(1)[0]
    dominant = [l for l in lines if abs(l.size - size) <= .4 and l.font == font]
    lefts = [l.left for l in dominant if l.left < width * .3]
    rights = [l.right for l in dominant if l.right > width * .7]
    gutter_a = [l.right for l in dominant if width * .38 < l.right < width * .51]
    gutter_b = [l.left for l in dominant if width * .49 < l.left < width * .62]
    columns = min(len(gutter_a), len(gutter_b)) > .08 * len(dominant)
    split = (np.percentile(gutter_a, 90) + np.percentile(gutter_b, 10)) / 2 if columns else width / 2
    left = np.percentile(lefts, 15) if lefts else .12 * width
    right = np.percentile(rights, 85) if rights else .88 * width
    return Paper(size, font, float(left), float(right), float(split), columns)


def mark_plain_series(pages):
    candidates = defaultdict(list)
    for rows in pages:
        for line in rows:
            if line.pos or not line.text.startswith("Fig. "):
                continue
            if FIGURE.fullmatch(line.text):
                return
            label = re.match(r"^Fig\.\s+([1-9]\d{0,2})(?=\s+[A-Z0-9(\[“])", line.text)
            if label and not line.label_end and 6 <= line.size <= 13:
                candidates[line.font, round(line.size, 1)].append((int(label[1]), line, label.end()))
    for group in candidates.values():
        numbers = [number for number, _, _ in group]
        if len(group) < 3 or len(set(numbers)) != len(group) or sorted(numbers) != list(range(1, len(group) + 1)):
            continue
        for _, line, end in group:
            line.label_end = end


def caption_at(rows, idx):
    head = rows[idx]
    if not FIG_START.match(head.text) or not 5 <= head.size <= 15:
        return None
    parts = [head]
    row_text = head.text
    for l in rows[idx + 1:idx + 7]:
        gap = l.left - parts[-1].right
        if abs(l.base - head.base) > 2.2 or not -1 <= gap <= max(9, head.size * 1.7):
            break
        if FIG_START.match(l.text) or (gap > 8 and len(row_text) > 18 and l.block != head.block):
            break
        parts.append(l)
        row_text += " " + l.text
    match = FIGURE.fullmatch(row_text)
    if not match and head.label_end and len(row_text)>head.label_end:
        tail = row_text[head.label_end:].strip()
        if re.match(r"[A-Z0-9(\[“‘]", tail) and not PROSE_REF.match(tail):
            match = FIGURE.fullmatch(row_text[:head.label_end] + ": " + tail)
    if not match:
        bare = re.fullmatch(r"Fig(?:ure)?\.?\s+([A-Z]?\d{1,3})", row_text, re.I)
        if bare and not head.pos and any(SUBFIG.match(l.text) and 5 < head.base - l.base < 54 for l in rows):
            return Anchor(head, bare[1].upper(), row_text, head.base, head.left, head.right, True)
        return None
    prefix, number, sep, tail = match.groups()
    number = re.sub(r"[-.\s]+(?=\d)", "", number.upper(), count=1) if number[0].isalpha() else number.strip()
    if not number or number.startswith(("-", ".")) or number == "0":
        return None
    if prefix and prefix.lower().startswith("s") and not number.startswith("S"):
        number = "S" + number
    if sep in ("—", "–") and re.match(r"\d", tail):
        return None
    if sep == "." and (PROSE_REF.match(tail) or (head.pos and head.block == rows[idx - 1].block
                         and head.base - rows[idx - 1].base < head.size * 1.3 and not SUBFIG.match(rows[idx - 1].text))):
        return None
    lft, rgt = head.left, parts[-1].right
    end = head.base
    text = row_text
    for l in rows[idx + len(parts):idx + len(parts) + 35]:
        dy = l.base - end
        if (FIGURE.match(l.text) or OTHER.match(l.text)) and abs(dy) > 2:
            break
        if abs(dy) < 3.6 and -10 <= l.left - parts[-1].right <= (16 if l.block == head.block else 9):
            if l.block != head.block and abs(l.size - head.size) > 2:
                break
        elif (not 2.8 <= dy <= head.size * 1.62 or abs(l.size - head.size) > 2.3
              or l.left < lft - 55 or l.left > min(lft + 70, rgt) or l.right <= lft):
            break
        elif l.block != head.block and (dy > head.size * 1.37 or abs(l.left - lft) > 8 and not (
                                       3.4 * head.size <= l.left - lft <= 6.1 * head.size
                                       and rgt - lft > head.size * 23 and l.font == head.font
                                       and (not re.search(r"[.!?]$", text) or parts[-1].block == l.block)
                                       and l.right < rgt + head.size * 2)
                                       or abs(l.size - head.size) > .8
                                       or l.font != head.font and text.endswith((".", "!", "?")) and l.width < rgt - lft - 8):
            break
        if l.block != head.block and dy > 3 and re.search(r"[.!?]$", text) and len(l.text)>8:
            if l.text[0].islower() or l.size > head.size + .35 or abs(l.left - lft)>7 and parts[-1].block != l.block:
                break
        if len(text) > 2000:
            break
        if text.endswith("-") and l.text[0].islower() and dy >= 3:
            text = text[:-1] + l.text
        else:
            text += " " + l.text
        end = max(end, l.base)
        lft = min(lft, l.left)
        rgt = max(rgt, l.right)
        parts.append(l)
    if not WORDS.search(text[len(row_text) - len(tail):]):
        return None
    weak = sep == "." and (len(text) < 17 or (tail and tail[0].islower()))
    return Anchor(head, number, re.sub(r"[\x00-\x1f]", "", text), end, lft, rgt, bool(weak))


def destinations(doc):
    anchors = defaultdict(list)
    heights = {}
    try:
        entries = doc.resolve_names()
    except Exception:
        return anchors
    for key, value in entries.items():
        if not key.lower().startswith(("figure.", "figure*.", "subfigure.")):
            continue
        p, pos = value.get("page", -1), value.get("to")
        if 0 <= p < len(doc) and isinstance(pos, (tuple, list)) and len(pos) == 2 and all(isinstance(v, (float, int)) for v in pos):
            if p not in heights:
                heights[p] = doc[p].rect.height
            anchors[p].append((key, pos[0], heights[p] - pos[1]))
    return anchors


def horizontal(anchor, rows, group, paper, width):
    split = paper.split
    left = max(0, min(paper.left - 14, anchor.left - 5, width * .075))
    right = min(width, max(paper.right + 14, anchor.right + 5, width * .925))
    y = anchor.line.base
    side = [l for l in rows if y - 36 <= l.base <= anchor.end + 5 and l.width > 32 and l.block != anchor.line.block
            and l.size >= .76 * paper.size and len(l.text) > 6 and (l.right < anchor.left or l.left > anchor.right)
            and (abs(l.base - y) > 2 or l.font == paper.font or OTHER.match(l.text))
            and (abs(l.left - paper.left) < 16 or abs(l.right - paper.right) < 16 or OTHER.match(l.text))]
    if not paper.columns and abs(anchor.mid - split) > width * .11:
        for l in rows:
            if y - 160 < l.base < y and OTHER.match(l.text):
                if -2 < l.left - anchor.right < 41:
                    right = min(right, .5 * (anchor.right + l.left))
                elif -2 < anchor.left - l.right < 41:
                    left = max(left, .5 * (anchor.left + l.right))
    neighbors = [g for g in group if g != anchor and abs(g.line.base - y) < 34
                 and (g.right < anchor.left or g.left > anchor.right)]
    if paper.columns and anchor.right < split + 2:
        right = max(split, anchor.right + 1)
    elif paper.columns and anchor.left > split - 2:
        left = min(split, anchor.left - 1)
    if side and abs(anchor.mid - split) > width * .08:
        if anchor.mid < split:
            opposite = min((l.left for l in side if l.left > anchor.right), default=paper.right)
            expected = max(anchor.right, 2 * anchor.mid - paper.left)
            if not paper.columns or opposite < split:
                right = min(right, (opposite + expected) / 2, expected + 8, opposite - 1)
        else:
            opposite = max((l.right for l in side if l.right < anchor.left), default=paper.left)
            expected = min(anchor.left, 2 * anchor.mid - paper.right)
            if not paper.columns or opposite > split:
                left = max(left, (opposite + expected) / 2, expected - 8, opposite + 1)
    for b in neighbors:
        if b.right < anchor.left:
            bound = (b.right + anchor.left) / 2 if anchor.left - b.right < 42 else (anchor.mid + b.mid) / 2
            left = max(left, split if abs(bound - split) < 12 else bound)
        elif b.left > anchor.right:
            bound = (anchor.right + b.left) / 2 if b.left - anchor.right < 42 else (anchor.mid + b.mid) / 2
            right = min(right, split if abs(bound - split) < 12 else bound)
    return max(0, min(left, anchor.left)), min(width, max(right, anchor.right))


def runs(mask):
    indices = np.flatnonzero(np.diff(np.r_[False, mask, False].astype(np.int8)))
    return [(int(i), int(j)) for i, j in indices.reshape(-1, 2)]


def local_lines(rows, left, right, bottom):
    return [l for l in rows if l.base < bottom
            and min(l.right, right) - max(l.left, left) > min(l.width * .6, 22)]


def section_starts(rows, paper):
    result = set()
    for i, line in enumerate(rows):
        if (line.size < .91 * paper.size or
                min(abs(line.left - m) for m in (paper.left, paper.split + 8)) > 8):
            continue
        label = SECTION.match(line.text)
        if not label:
            continue
        title = line.text[label.end():]
        bold = BOLD.search(line.font)
        if title and not bold and not (title.isupper() and len(title) > 8):
            continue
        if not title:
            title = next((n.text for n in rows[i+1:i+5] if abs(n.base - line.base) < 1.7 and
                          -1 < n.left - line.right < 45 and
                          ((bold and abs(n.size - line.size) < 1.2 and BOLD.search(n.font)) or
                           (line.block == n.block and .7 <= n.size / line.size <= 1.1
                            and n.text.isupper() and len(n.text) > 8))), "")
        if len(title) >= 4 and WORDS.search(title):
            result.add((line.block, line.pos))
    return result


def vertical(anchor, group, rows, paper, refs, left, right, density):
    y = anchor.line.base
    fs = anchor.line.size
    height = len(density) / SCALE
    gaps = [(a / SCALE, b / SCALE) for a, b in runs(density == 0)]
    lower_gaps = [(a, b) for a, b in gaps if y - fs * 1.34 <= b <= y - fs * .58]
    if not lower_gaps:
        bottom = y - fs * .9
    else:
        a, b = min(lower_gaps, key=lambda ab: abs(y - .74 * fs - ab[1]))
        bottom = b - min(1.6, (b - a) * .55)
    peer_bottom = max([g.end + g.line.size * .25 for g in group if g.end < bottom - 4 and
                       min(right, g.right) - max(left, g.left) > 15] + [height * .036])
    hints = [py for name, px, py in refs if left - 2 <= px < right - 1 and peer_bottom - 2 < py < bottom - 22
             and (".caption." in name or name.startswith("figure*."))
             and any(a - 3 < py < b + 4 and b - a > 1.5 for a, b in gaps)]
    dest = max(hints, default=0)
    boxed = bool(BOXED.search(anchor.caption[:120]))
    if dest:
        peer_bottom = max(peer_bottom, dest - 3)
    previous = local_lines(rows, left, right, bottom - 1.8)
    previous = [l for l in previous if l.base > peer_bottom and l.width > 4 and l.size >= 5.2]
    body = [l for l in previous if l.font == paper.font and abs(l.size - paper.size) < .45]
    blocks = Counter(l.block for l in body if len(l.text) > 18 and l.text.count(" ") >= 3)
    floor = max([l.base + .24 * l.size for l in rows if l.base < bottom - 14
                 and min(right, l.right) - max(left, l.left) > 4
                 and ((l.base < height * .073 and l.size >= 6.5 and l.width > 65 and len(l.text) > 16)
                      or OTHER.match(l.text))]
                + [peer_bottom])
    titles = [l.base for l in rows if l.base < min(160, bottom - 36) and l.size >= 13.5
              and l.width > 165 and l.left < paper.split < l.right]
    if titles:
        contacts = [l.base + l.size * .28 for l in rows if min(titles) <= l.base < min(310, bottom - 25)
                    and (("@" in l.text and len(l.text) > 7) or
                         (l.left < paper.split < l.right and l.size >= 9 and l.width > 75))]
        floor = max([floor, *contacts])
    table = max([l.base for l in rows if OTHER.match(l.text) and l.base < bottom - 15 and
                 min(right, l.right) - max(left, l.left) > 4] + [0])
    if table:
        title = next(l for l in rows if l.base == table and OTHER.match(l.text)
                     and min(right, l.right) - max(left, l.left) > 4)
        tend = table
        for line in rows[rows.index(title) + 1:]:
            if (not 4 <= line.base - tend <= title.size * 1.45 or abs(line.left - title.left) > 3
                    or abs(line.size - title.size) > .7 or line.base > bottom - 14):
                break
            tend = line.base
        floor = max(floor, tend + title.size * .23)
    links = []
    starts = section_starts(rows, paper)
    for l in previous:
        if SUBFIG.match(l.text):
            continue
        words = len(WORDS.findall(l.text))
        margin = min(abs(l.left - x) for x in (paper.left, paper.split + 8))
        prose = (l.font == paper.font and abs(l.size - paper.size) < .45 and
                 (blocks[l.block] >= 2 or (words >= 3 and l.width > 100 and margin < 18)))
        heading = (l.size >= paper.size * .94 and (margin < 5 or l.left < left - 20 or l.right > right + 20) and
                   (re.search("bold|cmbx|medi", l.font, re.I) or l.size > paper.size * 1.08) and words)
        heading = heading or (l.block, l.pos) in starts
        equation = l.font == paper.font and abs(l.size - paper.size) < .5 and min(
            abs(l.right - x) for x in (paper.right, paper.split - 8)
        ) < 6 and re.fullmatch(r"\(\d+[a-z]?\)", l.text)
        header = l.base < height * .073 and l.width > 56 and len(l.text) >= 10 and l.size >= 7
        other = OTHER.match(l.text)
        if other:
            table = max(table, l.base)
        url = l.width > 100 and re.search(r"https?://", l.text, re.I) and not boxed and l.pos >= 1
        if (header or prose or heading or other or equation or url) and (not dest or l.base < dest + 2 or blocks[l.block] > 5 and not boxed):
            floor = max(floor, l.base + .23 * l.size)
            if url:
                links.append(l.base)
    if table and table > floor - 30 and not dest:
        prior = density[round(max(0, table - 19) * SCALE):round((table - 9) * SCALE)]
        if table > height * .113 and len(prior) and max(prior) > SCALE * (right - left) * .52:
            table = 0
    else:
        table = 0
    if table:
        for a, b in gaps:
            if max(table + 15, floor - 2) < a < bottom - 38 and b - a > 7:
                rule = density[round((a - 2) * SCALE):round(a * SCALE)]
                is_rule = len(rule) and max(rule) > SCALE * (right - left) * .54
                above = density[round((a - 5) * SCALE):round((a - 2) * SCALE)]
                if is_rule and len(above) and max(above) < SCALE * (right - left) * .53:
                    floor = a + .5
    min_gap = .5 if links and floor - links[-1] < 4 else 1.
    candidates = [(a, b) for a, b in gaps if a < bottom - 15 and b > floor - 1.1 and
                  b - a >= min_gap and (a <= floor + 6 or b - a > 5)]
    above = any(abs(px - paper.left) < 12 and 0 < y - py < 18 and ".caption." in name for name, px, py in refs)
    empty = bottom - floor < 24 or not np.any(density[round(floor*SCALE):round(bottom*SCALE)]) or (above and y < height * .16)
    if not candidates or empty:
        if y < height * .16 and empty:
            start = anchor.end + .3 * fs
            lines = [l for l in local_lines(rows, left, right, height) if l.base > start
                     and ((l.font == paper.font and abs(l.size - paper.size) < .5 and l.width > 110
                     and len(l.text) > 25) or (re.match(r"^[A-Z0-9][.]\d", l.text) and l.size >= 9))]
            stop = min([l.base - l.size * .89 for l in lines] + [height * .92])
            if stop - start > 32 and stop < height * .92 and np.any(density[round(start * SCALE):round(stop * SCALE)]):
                return start, stop, ["above"]
        return floor, bottom, ["boundary"]
    a, b = candidates[0]
    for c, d in candidates[1:]:
        if c > floor + (110 if table else 44):
            break
        chunk = density[round(b * SCALE):round(c * SCALE)]
        rule = c - b < 2.9 and len(chunk) and max(chunk) > SCALE * (right - left) * .4
        if rule and (b < height * .12 or table):
            a, b = c, d
        elif b - a < 6 and d - c > 9 and c - b < 23 and not dest:
            a, b = c, d
        else:
            break
    return (a + b) / 2, bottom, []


def region(anchor, group, rows, paper, refs, mask, gray=None):
    height, width = mask.shape
    left, right = horizontal(anchor, rows, group, paper, width / SCALE)
    x0 = max(0, round(left * SCALE))
    x1 = min(width, round(right * SCALE))
    if x1 - x0 < 48 * SCALE:
        return None
    density = mask[:, x0:x1].sum(axis=1)
    top, bottom, flags = vertical(anchor, group, rows, paper, refs, left, right, density)
    if (not paper.columns and (bottom - top < 37 or left < paper.left and
            any(abs(x - paper.left) < 6 and 1 < anchor.line.base - y < 100 for name,x,y in refs if ".caption." in name))
            and anchor.end - anchor.line.base > 16
            and anchor.left - paper.left > 74 and abs(anchor.right - paper.right) < 12):
        x0, x1 = max(0, round((paper.left - 8) * SCALE)), round((anchor.left - 2) * SCALE)
        density = mask[:, x0:x1].sum(axis=1)
        gaps = [(a / SCALE, b / SCALE) for a, b in runs(density == 0) if b - a > 6 * SCALE]
        top = max([(a + b) / 2 for a, b in gaps if anchor.line.base - 112 < b < anchor.line.base + 9] + [0])
        bottom = min([(a + b) / 2 for a, b in gaps if anchor.end - 5 < a < anchor.end + 105] + [height / SCALE])
        if not top or bottom >= height / SCALE or any(l.width > 47 and l.left < anchor.left - 5 and
                l.size > .85 * paper.size and top < l.base < bottom and l.font == paper.font for l in rows):
            return None
        flags = ["beside"]
    if bottom <= top + 20:
        return None
    t = max(0, round(top * SCALE))
    b = min(height, round(bottom * SCALE))
    if density[b - 1] and b > t + 35 * SCALE:
        frame = mask[b - 12 * SCALE:round((anchor.end + 2) * SCALE), x0:x1]
        edges = np.flatnonzero(frame.all(axis=0))
        if len(edges) > 1 and edges[-1] - edges[0] > .46 * (x1 - x0):
            future = np.flatnonzero(density[round((anchor.end + 2) * SCALE):] == 0)
            if len(future) and future[0] < 65 * SCALE:
                b = min(height, int(future[0]) + round((anchor.end + 2) * SCALE) + 2)
    patch = mask[t:b, x0:x1]
    yy = np.flatnonzero(patch.any(axis=1))
    xx = np.flatnonzero(patch.any(axis=0))
    if not len(yy) or not len(xx):
        return None
    bx = x0 + int(xx[0])
    by = t + int(yy[0])
    ex = x0 + int(xx[-1]) + 1
    ey = t + int(yy[-1]) + 1
    if bx == x0 or ex == x1:
        islands = runs(patch.any(axis=0))
        if len(islands) > 1:
            if bx == x0 and islands[0][1] <= 5 * SCALE and islands[1][0] - islands[0][1] > SCALE * 4:
                bx = x0 + islands[1][0]
            if ex == x1 and patch.shape[1] - islands[-1][0] <= 5 * SCALE and islands[-1][0] - islands[-2][1] > SCALE * 4:
                ex = x0 + islands[-2][1]
    w = (ex - bx) / SCALE
    h = (ey - by) / SCALE
    if w < 53 or h < 22 or w * h < 3000 or w / h > 12 or w / h < .23:
        return None
    if bx <= x0:
        if mask[by:ey, max(0, x0 - 2):x0].any():
            flags.append("side")
        else:
            x0 = max(0, x0 - 2)
    if ex >= x1:
        if mask[by:ey, x1:min(width, x1 + 2)].any():
            flags.append("side")
        else:
            x1 = min(width, x1 + 2)
    if by == t or ey == b:
        flags.append("edge")
    if w / h > 6 or w / h < .46:
        flags.append("shape")
    field = mask[by:ey, bx:ex]
    ink = field.mean()
    if ink < .01:
        return None
    if gray is not None:
        area = gray[by:ey, bx:ex]
        if ink > .975 and np.ptp(area[::4, ::4]) < 24:
            return None
        if by < height * .135 and h > 62:
            border = area[:13, :] < 205
            if (border.any(axis=0).sum() < .07 * (ex - bx)
                    and border[3:, :7].any(axis=1).all() and border[3:, -7:].any(axis=1).all()
                    and (area[-6:, :] < 205).sum(axis=1).max() > .88 * (ex - bx)):
                return None
    text = [l for l in rows if bx <= l.mid * SCALE <= ex and by < l.base * SCALE <= ey + 1]
    prose = [l for l in text if l.font == paper.font and abs(l.size - paper.size) < .4
             and len(l.text) > 27 and l.text.count(" ") >= 4]
    if len(prose) >= 3:
        flags.append("prose")
    if anchor.weak:
        flags.append("weak")
    bands = runs(field.any(axis=1))
    if len(bands) >= 3 and max(j - i for i, j in bands) <= SCALE * paper.size * 1.08 and len(text) > 2:
        return None
    if len(prose) >= 3 and len(prose) >= len(text) * .7 and not BOXED.search(anchor.caption[:120]):
        return None
    if "edge" in flags and "boundary" in flags or "weak" in flags and ("prose" in flags or "side" in flags):
        return None
    bbox = [round(max(x0, bx - 3) / SCALE, 2), round(max(t, by - 3) / SCALE, 2),
            round(min(x1, ex + 3) / SCALE, 2), round(min(b, ey + 3) / SCALE, 2)]
    quality = .99 - .13 * len(flags) - .12 * ("prose" in flags) - .1 * ("edge" in flags)
    labels = " · ".join(l.text for l in text if WORDS.search(l.text))[:700]
    return dict(number=anchor.number, caption=anchor.caption, bbox=bbox, labels=labels,
                flags=flags, quality=round(max(.01, quality), 2))


def refine_frames(records, mask, rows):
    def assign(record, bbox, kind):
        left, top, right, bottom = bbox
        record["bbox"] = bbox
        record["layout_adjustment"] = kind
        record["quality"] = min(.92, record["quality"])
        if rows is not None:
            record["labels"] = " · ".join(l.text for l in rows if left < l.mid < right and
                                           top < l.base <= bottom and WORDS.search(l.text))[:700]

    for r in records:
        if not re.match(r"^TABLE\s+[IVXLCDM]+\s*·",r["labels"]):
            continue
        left,top,right,bottom = r["bbox"]
        x,y,u,v = (round(t * SCALE) for t in r["bbox"])
        density = mask[y:v,x:u].mean(axis=1)
        cuts = [b for a,b in runs(density == 0) if a > 34*SCALE and b-a >= 8*SCALE and
                v-y-b > 32*SCALE and max(density[a-3*SCALE:a]) > .72]
        if len(cuts) == 1:
            assign(r,[left,(y+cuts[0])/SCALE-1.5,right,bottom],"prior_table")

    touching = sorted((r for r in records if r["flags"] == ["side"]),key=lambda r:r["bbox"][0])
    for first,second in zip(touching,touching[1:]):
        l,t,bound,b = first["bbox"]
        start,t2,r,b2 = second["bbox"]
        if abs(bound-start) > .7 or max(abs(t-t2),abs(b-b2)) > 8 or min(bound-l,r-start) < 105:
            continue
        top = round(min(t,t2)*SCALE)
        bottom = round(max(b,b2)*SCALE)
        mid = round(bound*SCALE)
        radius = 38*SCALE
        strip = mask[top:bottom,mid-radius:mid+radius]
        if strip[:,radius-1:radius+1].mean() < .24:
            continue
        gutters = [(a,b) for a,b in runs(~strip.any(axis=0)) if b-a >= 5*SCALE
                   and 0 < a < b < strip.shape[1] and abs((a+b)/2-radius)<30*SCALE]
        if len(gutters) != 1:
            continue
        a,z = gutters[0]
        if max(strip[:,a-3*SCALE:a].mean(),strip[:,z:z+3*SCALE].mean()) < .18:
            continue
        first["flags"],second["flags"] = [],[]
        assign(first,[l,t,(mid-radius+a)/SCALE+1.5,b],"adjacent")
        assign(second,[(mid-radius+z)/SCALE-1.5,t2,r,b2],"adjacent")


def render(display, record, outdir):
    clip = pdf.Rect(record["bbox"])
    compact = os.environ.get("LLMIMAGE_COMPACT") == "1"
    method, quality, thumb = 1, 86, (640, 570)
    target = 1740
    if compact:
        fine = (re.search(r"heat\s*maps?|\b(?:attention|confusion|correlation) matri(?:x|ces)|"
                          r"\([a-d]\).+\([c-f]\)|\bmulti.panel", record["caption"], re.I)
                or len(record["labels"]) > 450 and clip.width > 330 and clip.height > 155)
        limit = 1580 if record["page"] <= 5 or fine else 1360
        if record.get("startPage"):limit=2400
        target = limit - 2 * round(limit * .011) - 2
        method, quality, thumb = 4, 83, (560, 560)
    factor = min(6.6, target / max(clip.width, clip.height))
    pixmap = display.get_pixmap(matrix=pdf.Matrix(factor, factor), clip=clip, colorspace=pdf.csRGB, alpha=False)
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    pad = max(9, round(.011 * max(image.size)))
    image = ImageOps.expand(image, border=pad, fill="white")
    record["w"], record["h"] = image.size
    image.save(outdir / (record["id"] + ".webp"), format="WEBP", method=method, quality=quality)
    image.thumbnail(thumb, Image.Resampling.LANCZOS)
    record["tw"], record["th"] = image.size
    image.save(outdir / (record["id"] + ".t.webp"), format="WEBP", method=4 if compact else 3, quality=83 if compact else 82)


def extract(path, pid, outdir):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", pid):
        raise ValueError("Invalid paper ID")
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    chosen = {}
    with pdf.open(path) as doc:
        if doc.needs_pass or not doc.page_count:
            return []
        pages = [line_data(p) if not p.rotation and max(p.rect.width, p.rect.height) < 2000 else [] for p in doc]
        mark_plain_series(pages)
        paper = style(pages, doc[0].rect.width)
        refs = destinations(doc)
        for page, rows in enumerate(pages):
            group = [a for i in range(len(rows)) if (a := caption_at(rows, i))]
            if not group:
                continue
            display = doc[page].get_displaylist(annots=0)
            pm = display.get_pixmap(matrix=pdf.Matrix(SCALE, SCALE), colorspace=pdf.csGRAY, alpha=False)
            gray = np.frombuffer(pm.samples, dtype=np.uint8).reshape(pm.height, pm.width)
            mask = gray < 240
            records = [r for anchor in group if (r := region(anchor, group, rows, paper, refs.get(page, ()), mask, gray))]
            refine_frames(records,mask,rows)
            for record in records:
                num = record["number"]
                if num in chosen and chosen[num]["quality"] >= record["quality"]:
                    continue
                record.update(id=pid + "-F" + num.replace(".", "_"), page=page + 1)
                render(display, record, outdir)
                chosen[num] = record
    if __package__:
        from .crop_review import reviewed
    else:
        from crop_review import reviewed
    for record in reviewed(path, pid, outdir):
        chosen[record["number"]] = record
    return sorted(chosen.values(), key=lambda r: (r["page"], r["bbox"][1], r["bbox"][0]))
