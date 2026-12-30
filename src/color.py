import os
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import numpy as np
from PIL import Image


def labs():
    grid = np.indices((32, 32, 32), dtype=np.float32).reshape(3, -1).T
    x = (grid * 8 + 3.5) / 255
    x = np.where(x < 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
    lms = x @ np.array([[.41222147, .53633254, .05144599], [.21190350, .68069955, .10739696], [.08830246, .28171884, .62997870]]).T
    return np.cbrt(lms) @ np.array([[.21045426, .79361779, -.00407205], [1.97799850, -2.42859221, .45059371], [.02590404, .78277177, -.80867577]]).T


LAB = labs()


def rgbstr(rgb):
    return "#%02X%02X%02X" % tuple(map(int, rgb[:3]))


def blur(hist):
    h = hist.reshape((32, 32, 32)).astype(np.float32)
    for axis in range(3):
        view = h.swapaxes(0, axis)
        prev = view.copy()
        view[1:] += .61 * prev[:-1]
        view[:-1] += .61 * prev[1:]
    return h.ravel()


def select_rgb(code, indices, rgb, flats):
    p = np.flatnonzero(indices == code)
    if flats[p].any():
        p = p[flats[p]]
    arr = rgb[p[:768]]
    fine = arr.astype(np.int16) & 7
    bins = fine[:, 0] * 64 + fine[:, 1] * 8 + fine[:, 2]
    return arr[np.argmax(bins == np.bincount(bins).argmax())]


def select_colored(rgb, flats, size):
    if len(rgb) < 5:
        return []
    idx = (rgb[:, 0].astype(np.int32) >> 3) * 1024 + (rgb[:, 1].astype(np.int32) >> 3) * 32 + (rgb[:, 2] >> 3)
    hist = np.bincount(idx, minlength=32768)
    solid = np.bincount(idx[flats], minlength=32768)
    density = blur(hist)
    peaks = np.flatnonzero((hist > 0) & (density >= max(5.5, size * .00010)))
    if peaks.size == 0:
        return []
    coords = LAB[peaks]
    light = coords[:, 0]
    hue = coords[:, 1:]
    c = np.sqrt((hue * hue).sum(axis=1))
    unit = hue / np.maximum(.00001, c[:, None])
    weight = (hist[peaks] * .55 + density[peaks] * .45 + solid[peaks] * 1.8) ** .54
    weight *= np.minimum(.175, c) ** 1.18
    weight *= np.clip((.986 - light) * 11, .44, 1)
    weight *= np.clip((light - .085) * 7, .32, 1)
    weight[(c < .018) | (light > .969) | ((light < .27) & (c < .047))] = 0
    if weight.max() < .08:
        return []
    floor = weight.max() * .019
    chosen = []
    for _ in range(6):
        j = weight.argmax()
        if weight[j] <= floor:
            break
        code = peaks[j]
        chosen.append(select_rgb(code, idx, rgb, flats))
        delta = coords - coords[j]
        dl = np.abs(delta[:, 0])
        dist = np.sqrt((dl * .66) ** 2 + delta[:, 1] ** 2 + delta[:, 2] ** 2)
        angle = unit[:, 0] * unit[j, 0] + unit[:, 1] * unit[j, 1]
        too_close = (dist < .061) | ((angle > .904) & (dl < .15))
        likely_shade = (angle > .81) & ((solid[peaks] < max(9, size * .00017)) | (solid[peaks] < hist[peaks] * .23))
        weight[too_close | likely_shade] = 0
        weight *= np.clip(dist / .165, .25, 1) * np.where(angle > .8, .25, 1)
    return chosen


def select_grays(rgb, gray, size, limit):
    if gray.sum() < 9:
        return []
    arr = rgb[gray]
    level = arr[:, 1]
    hist = np.bincount(level, minlength=256)
    count = np.convolve(hist, np.array([1, 2, 3, 6, 3, 2, 1]), mode="same")
    count[hist < max(5, size * .0001)] = 0
    colors = []
    for _ in range(limit):
        j = count.argmax()
        if count[j] < max(80, size * .0012):
            break
        colors.append(arr[np.argmax(level == j)])
        count[max(0, j - 47):j + 48] = 0
    return colors


def sample(path):
    with Image.open(path) as im:
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGBA" if "transparency" in im.info or im.mode == "LA" else "RGB")
        width = im.width
        data = np.asarray(im).reshape(-1, len(im.getbands()))
    count = max(1, len(data) - width - 1)
    n = min(count, 84000)
    step = count / n
    ix = (np.arange(n) * step + step * .39).astype(np.int64)
    if data.shape[1] == 4:
        ix = ix[data[ix, 3] > 190]
    px = data[ix, :3]
    r, g, b = px.T
    hi = np.maximum(np.maximum(r, g), b)
    lo = np.minimum(np.minimum(r, g), b)
    ok = (lo <= 227) & (hi >= 44) & (hi - lo >= 14)
    ix2 = ix[ok]
    def flat(indices):
        ref = data[indices, :3].astype(np.int16)
        return (np.max(np.abs(data[(indices + 1).clip(max=len(data)-1), :3] - ref), axis=1) < 9) & (np.max(np.abs(data[(indices + width).clip(max=len(data)-1), :3] - ref), axis=1) < 9)
    colors = select_colored(px[ok], flat(ix2), n)
    if len(colors) < 2:
        gray = (hi < 235) & (lo > 30) & (hi - lo < 13)
        grays = select_grays(px[gray], flat(ix[gray]), n, 3 if not colors else 1)
        colors.extend(grays)
    if not colors and len(px):
        j = np.argmin(hi)
        if hi[j] < 235:
            colors.append(px[j])
    return [rgbstr(color) for color in colors]
