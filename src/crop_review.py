from __future__ import annotations

import hashlib
import json
from contextlib import ExitStack,contextmanager
from pathlib import Path

if __package__:
    from . import crop
else:
    import crop


FLAT_CAPTIONS = {
    "Lc170fa402f": {
        "1":"GPTUNER vs. DB-BERT",
        "2":"Motivating Example",
        "3":"System Overview of GPTUNER",
        "4":"Best performance over iterations on PostgreSQL",
        "5":"Best performance over iterations on MySQL",
        "6":"Effect of Database Size on Tuning Performance (bottom-left is better)",
        "7":"Effect of Knowledge Quality (bottom-left is better)",
        "8":"Effect of Space Dimensionality on Tuning Performance (bottom-left is better)",
        "9":"Effect of Language Models (bottom-left is better)"
    }
}

REVIEWED = {
    "Lc170fa402f": ("70780db58a95d03d5eea", [
        (2, "1", (317, 88, 557, 198)),
        (4, "2", (58, 78, 554, 271)),
        (5, "3", (63, 76, 546, 310)),
        (10, "4", (315, 157, 560, 282)),
        (10, "5", (315, 313, 560, 441)),
        (11, "6", (54, 94, 431, 217)),
        (11, "7", (434, 93, 570, 211)),
        (11, "8", (54, 256, 429, 379)),
        (11, "9", (434, 255, 570, 367)),
    ]),
    "L011d3eb8c9": ("217b87a265324be75905", [
        (5, "6", (301, 62, 531, 198)),
    ]),
    "L45da863c8e": ("905c9a9dae2a5ed3427a", [
        (4, "3", (67, 92, 295, 261)),
    ]),
    "L318e7452e4": ("bae3fd4a7f3b2ce765f8", [
        (4, "2", (105, 61, 504, 98)),
    ]),
    "L362a9d5a70": ("7f7fa176edb4597b5c64", [
        (7, "6", (423, 60, 545, 160)),
        (7, "7", (425, 536, 545, 607)),
    ]),
    "L506f43ac17": ("2ffb0db2dd0fcab920a0", [
        (7, "3", (306, 300, 566, 613)),
    ]),
    "L7529ace996": ("007a37de9c36d41eaa83", [
        (11, "11", (181, 78, 301, 143)),
    ]),
    "Lb5297525c6": ("2b6a3d41cb1146ec48e1", [
        (3, "2", (140, 582, 462, 642)),
        (6, "4", (98, 508, 503, 684)),
    ]),
    "Ld5193fc2a0": ("b7fc6faf7ac47590f755", [
        (3, "2", (44, 43, 302, 181)),
        (6, "6", (43, 42, 310, 306)),
        (7, "8", (308, 377, 562, 463)),
        (8, "9", (305, 221, 571, 310)),
    ]),
    "L3f3ef3ad54": ("2af943dc1621480f2748", [
        (16, "7", (46, 148, 307, 280)),
    ]),
    "L792ded5ca0": ("0c09706bc39b23f8367b", [
        (7, "4", (316, 48, 576, 246)),
    ]),
    "L07ba132d7c": ("e7914d650c9b81027b1d", [
        (18, "9", (104, 142, 508, 178)),
    ]),
    "L08380ee26c": ("75eea11a9a2f08191fb2", [
        (7, "7", (50, 237, 550, 438)),
    ]),
    "L09a78ba68d": ("bfb6ed48e5b16174af18", [
        (14, "8", (65, 95, 532, 451)),
        (15, "9", (65, 61, 532, 431)),
        (15, "10", (65, 452, 532, 752)),
    ]),
    "L0aad5f8b01": ("76737a19e81cbb25b144", [
        (4, "3", (328, 404, 508, 544)),
    ]),
    "L0af76b53d7": ("1fec56a8c0d9a8e1903d", [
        (4, "3", (295, 503, 509, 568)),
    ]),
    "L0dddd6862d": ("f686d71da66d01789be3", [
        (8, "2", (104, 73, 367, 169)),
        (8, "3", (367, 68, 509, 174)),
    ]),
    "L0dec000f62": ("6011ef0565754b3ef4db", [
        (15, "6", (104, 606, 508, 695)),
        (16, "7", (104, 63, 508, 160)),
        (16, "8", (104, 184, 508, 353)),
        (16, "9", (104, 376, 508, 490)),
    ]),
    "L19ed091f7a": ("bfa3eef11a639365dc82", [
        (4, "2", (103, 61, 509, 615)),
    ]),
    "L7748c37a07": ("285c346a826761c9cc13", [
        (42, "6", (103, 95, 509, 425)),
    ]),
    "L9c3c698357": ("866bc4a57a80029e70aa", [
        (4, "3", (49, 62, 550, 289)),
    ]),
    "Laa7b3b4e0f": ("9e2e669d29a50f42021b", [
        (9, "10", (50, 264, 299, 417)),
    ]),
}


captions=Path(__file__).resolve().parents[1]/'catalog/flat_captions.json'
if captions.is_file():
    for pid,rows in json.loads(captions.read_text(encoding='utf8')).items():
        FLAT_CAPTIONS.setdefault(pid,{}).update(rows)

overrides=Path(__file__).resolve().parents[1]/'catalog/frames.json'
if overrides.is_file():
    for pid,(sha,entries) in json.loads(overrides.read_text(encoding='utf8')).items():
        if pid in REVIEWED and REVIEWED[pid][0]!=sha:raise ValueError('PDF mismatch '+pid)
        frames={v[1]:v for v in REVIEWED.get(pid,(None,[]))[1]}
        frames.update({v[1]:v for v in entries})
        REVIEWED[pid]=sha,list(frames.values())

def combined(doc, page, boxes, caption, key, number, outdir):
    numbers=[row[0] for row in boxes]
    stacked=numbers==[page,page]
    if not 1<len(boxes)<=8 or min(numbers)<1 or max(numbers)>len(doc):raise ValueError(key)
    if not stacked and numbers!=list(range(page-len(boxes)+1,page+1)):raise ValueError(key)
    pieces=[(doc[n-1],crop.pdf.Rect(coords)) for n,*coords in boxes]
    if any(not rect in p.rect or rect.is_empty or rect.width!=pieces[0][1].width for p,rect in pieces):raise ValueError(key)
    if stacked:
        top,bottom=pieces[0][1],pieces[1][1]
        if top.x0!=bottom.x0 or top.y1>bottom.y0:raise ValueError(key)
    with crop.pdf.open() as joined:
        canvas=joined.new_page(width=pieces[0][1].width,height=sum(q.height for _,q in pieces))
        top=0
        labels=[]
        for p,rect in pieces:
            area=crop.pdf.Rect(0,top,rect.width,top+rect.height)
            canvas.show_pdf_page(area,doc,p.number,clip=rect)
            labels.append(p.get_text('text',clip=rect))
            top+=rect.height
        display=canvas.get_displaylist(annots=0)
        rec=dict(id=key,number=number,page=page,segments=boxes,caption=caption,bbox=list(canvas.rect),
                 labels=' '.join(' '.join(labels).split())[:700],flags=[],quality=.99,reviewed=True)
        if not stacked:rec['startPage']=boxes[0][0]
        crop.render(display,rec,Path(outdir))
        rec['bbox']=[*boxes[0][1:4],boxes[1][-1]] if stacked else boxes[-1][1:]
        return rec

@contextmanager
def stepped(page, bounds, key):
    edge=crop.pdf.Rect(bounds['bbox'])
    if 'extend_bottom' in bounds:
        amount=bounds['extend_bottom']
        box=page.mediabox
        if set(bounds)!={'bbox','extend_bottom'} or page.rotation or page.rect!=box or page.cropbox!=box or not 0<amount<=144 or not edge.y0<box.y1<edge.y1:raise ValueError(key)
        with crop.pdf.open() as single:
            single.insert_pdf(page.parent,from_page=page.number,to_page=page.number,annots=False)
            view=single[0]
            view.set_mediabox(crop.pdf.Rect(box.x0,box.y0-amount,box.x1,box.y1))
            if edge.is_empty or edge not in view.rect:raise ValueError(key)
            yield view.get_displaylist(annots=0)
        return
    if edge.is_empty or edge not in page.rect:raise ValueError(key)
    if 'caption_strip' in bounds or 'folio' in bounds:
        if 'folio' in bounds:
            strip=crop.pdf.Rect(bounds['folio'])
            words=[w[4] for w in page.get_text('words') if crop.pdf.Rect(w[:4]).intersects(strip)]
            if strip.is_empty or strip not in edge or strip.width>24 or strip.height>5 or strip.y0<page.rect.height*.92 or abs(strip.x0+strip.x1-page.rect.width)>8 or words!=[str(page.number+1)]:raise ValueError(key)
        else:
            strip=crop.pdf.Rect(bounds['caption_strip'])
            if strip.is_empty or strip not in page.rect or strip.height>3 or not 0<strip.y0-edge.y1<8:raise ValueError(key)
        with crop.pdf.open() as single:
            single.insert_pdf(page.parent,from_page=page.number,to_page=page.number,annots=False)
            view=single[0]
            view.add_redact_annot(strip,fill=False,cross_out=False)
            if not view.apply_redactions(images=0,graphics=0,text=0):raise ValueError(key)
            yield view.get_displaylist(annots=0)
        return
    with crop.pdf.open() as joined:
        canvas=joined.new_page(width=page.rect.width,height=page.rect.height)
        canvas.show_pdf_page(edge,page.parent,page.number,clip=edge)
        for area in bounds['white']:
            overlap=crop.pdf.Rect(area)&edge
            if overlap.is_empty or (overlap.y0>edge.y0 and overlap.y1<edge.y1):raise ValueError(key)
            if overlap.height>max(6,.04*edge.height):
                adjacent=page.get_text('text',clip=overlap).strip()
                if overlap.width>edge.width*.5 or overlap.height>edge.height*.5 or not adjacent.startswith(('Fig. ','Figure ')):raise ValueError(key)
            canvas.draw_rect(overlap,color=None,fill=(1,1,1),width=0,overlay=True)
        yield canvas.get_displaylist(annots=0)

def reviewed(path, pid, outdir):
    if pid not in REVIEWED:
        return []
    checksum, windows = REVIEWED[pid]
    with Path(path).open("rb") as f:
        if not hashlib.file_digest(f, "sha256").hexdigest().startswith(checksum):
            return []
    result = []
    with crop.pdf.open(path) as doc,ExitStack() as views:
        for page, number, window in windows:
            p = doc[page - 1]
            rows = crop.line_data(p)
            anchor = next((a for i in range(len(rows)) if (a := crop.caption_at(rows, i)) and a.number == number), None)
            manual=FLAT_CAPTIONS.get(pid,{}).get(number)
            if not anchor and not manual:
                continue
            if isinstance(window,dict) and 'segments' in window:
                key=pid+"-F"+number.replace(".","_")
                caption="Figure "+number+": "+manual if manual else anchor.caption
                result.append(combined(doc,page,window['segments'],caption,key,number,outdir))
                continue
            if isinstance(window,dict):
                display=views.enter_context(stepped(p,window,pid+'-F'+number))
                window=window['bbox']
            else:
                display = p.get_displaylist(annots=0)
            pm = display.get_pixmap(matrix=crop.pdf.Matrix(2, 2), colorspace=crop.pdf.csGRAY,
                                    clip=crop.pdf.Rect(window), alpha=False)
            mask = crop.np.frombuffer(pm.samples, dtype=crop.np.uint8).reshape(pm.height, pm.width) < 251
            x = crop.np.flatnonzero(mask.any(axis=0))
            y = crop.np.flatnonzero(mask.any(axis=1))
            if not len(x) or not len(y):
                continue
            left = max(window[0], window[0] + (int(x[0]) - 3) / 2)
            right = min(window[2], window[0] + (int(x[-1]) + 4) / 2)
            top = max(window[1], window[1] + (int(y[0]) - 3) / 2)
            bottom = min(window[3], window[1] + (int(y[-1]) + 4) / 2)
            text = " · ".join(l.text for l in rows if left < l.mid < right and top <= l.base <= bottom and crop.WORDS.search(l.text))
            caption="Figure "+number+": "+manual if manual else anchor.caption
            record = dict(id=pid + "-F" + number.replace(".", "_"), number=number, page=page, caption=caption,
                          bbox=[left, top, right, bottom], labels=text[:700], flags=[], quality=.99, reviewed=True)
            crop.render(display, record, Path(outdir))
            result.append(record)
    return result
