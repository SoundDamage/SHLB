"""Radiometric harmonisation of the Esri composite (data/esri_z13.jpg).

Esri stitches imagery from different years: seams show up as a brightness
step across a straight boundary.

Detection is segment-voted: each candidate line is split into 16 segments
along its length; an exposure seam has the SAME step in most segments,
while content edges (shorelines, field borders) vary from segment to
segment and are rejected.  Confirmed seams get the median segment step as
an additive block offset: the step cancels exactly at the seam, in-block
contrast (forest vs field) is preserved.

Always works from the one-time backup data/esri_z13_orig.jpg (idempotent).
After running, re-verify every brightness-based water rule.
"""
import os, shutil
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, 'data', 'esri_z13.jpg')
BAK = os.path.join(ROOT, 'data', 'esri_z13_orig.jpg')
BAND = 12           # px per strip across the line
NSEG = 16           # segments along the line
STEP_THR = 4.0      # min |median step| to call it a seam
AGREE_THR = 0.60    # fraction of segments that must confirm the step
MIN_GAP = 6


def _step(I, pos, axis, sl):
    """Median difference of two strips, restricted to segment slice `sl`."""
    if axis == 1:
        L = I[sl, max(pos - BAND, 0):pos]
        R = I[sl, pos + 1:min(pos + 1 + BAND, I.shape[1])]
    else:
        L = I[max(pos - BAND, 0):pos, sl]
        R = I[pos + 1:min(pos + 1 + BAND, I.shape[0]), sl]
    if L.size == 0 or R.size == 0:
        return np.zeros(3, np.float32)
    return (np.median(R.reshape(-1, 3), axis=0)
            - np.median(L.reshape(-1, 3), axis=0)).astype(np.float32)


def line_steps(I, pos, axis):
    """(NSEG, 3) per-segment strip steps along a candidate line."""
    n = I.shape[0] if axis == 1 else I.shape[1]
    bounds = np.linspace(0, n, NSEG + 1).astype(int)
    return np.stack([_step(I, pos, axis, slice(bounds[k], bounds[k + 1]))
                     for k in range(NSEG)])


def line_step(I, pos, axis):
    """Confirmed step (median over segments) or None if segments disagree."""
    seg = line_steps(I, pos, axis)
    med = np.median(seg, axis=0)
    dom = np.abs(med).max()
    if dom < STEP_THR:
        return None
    agree = np.mean([np.abs(d - med).max() <= 0.75 * dom + 2.0 for d in seg])
    if agree < AGREE_THR:
        return None
    return np.clip(med, -30, 30).astype(np.float32)


def find_seams(I, axis):
    n = I.shape[1] if axis == 1 else I.shape[0]
    seams, cache = [], {}
    for p in range(BAND, n - BAND - 1, 2):
        d = line_step(I, p, axis)
        if d is None:
            continue
        cache[p] = d
        if seams and p - seams[-1] < MIN_GAP:
            if np.abs(d).max() > np.abs(cache[seams[-1]]).max():
                seams[-1] = p
            continue
        seams.append(p)
    # re-measure at exact peak positions (odd/even refinement)
    out = []
    for p in seams:
        cands = [p - 1, p, p + 1]
        best, bestv = p, np.abs(line_step(I, p, axis)).max()
        for q in cands:
            if q <= BAND or q >= n - BAND - 1:
                continue
            d = line_step(I, q, axis)
            if d is not None and np.abs(d).max() > bestv:
                best, bestv = q, np.abs(d).max()
        d = line_step(I, best, axis)
        out.append((best, d))
    return out


def main():
    if not os.path.exists(BAK):
        shutil.copy(SRC, BAK)
        print('backup ->', BAK)
    im = Image.open(BAK).convert('RGB')
    I = np.asarray(im).astype(np.float32)
    H, W, _ = I.shape

    xs = find_seams(I, 1)
    ys = find_seams(I, 0)
    print(f'seams: {len(xs)} vertical, {len(ys)} horizontal')
    for x, d in xs:
        print(f'  x={x}: step {np.round(d, 1)}')
    for y, d in ys:
        print(f'  y={y}: step {np.round(d, 1)}')

    dx = dict(xs)
    dy = dict(ys)
    x_edges = [0] + [x + 1 for x, _ in xs] + [W]
    y_edges = [0] + [y + 1 for y, _ in ys] + [H]
    off = np.zeros((H, W, 3), np.float32)
    for i in range(len(y_edges) - 1):
        y0, y1 = y_edges[i], y_edges[i + 1]
        cum_y = -sum(dy[y] for y in dy if y < y_edges[i])
        for j in range(len(x_edges) - 1):
            x0, x1 = x_edges[j], x_edges[j + 1]
            cum_x = -sum(dx[x] for x in dx if x < x_edges[j])
            off[y0:y1, x0:x1] = cum_x + cum_y
    out = np.clip(I + off, 0, 255).astype(np.uint8)

    def residual(seams, axis):
        vals = []
        for p, d in seams:
            seg = line_steps(out.astype(np.float32), p, axis)
            vals.append(np.abs(np.median(seg, axis=0)).max())
        return float(np.mean(vals)) if vals else 0.0
    if xs:
        print(f'vertical seam step:   '
              f'{np.mean([np.abs(d).max() for _, d in xs]):.1f} -> '
              f'{residual(xs, 1):.1f}')
    if ys:
        print(f'horizontal seam step: '
              f'{np.mean([np.abs(d).max() for _, d in ys]):.1f} -> '
              f'{residual(ys, 0):.1f}')

    Image.fromarray(out).save(SRC, quality=95)
    print('wrote', SRC)

    dbg = im.copy()
    dr = ImageDraw.Draw(dbg)
    for x, _ in xs:
        dr.line([(x, 0), (x, H)], fill=(255, 0, 0), width=1)
    for y, _ in ys:
        dr.line([(0, y), (W, y)], fill=(255, 0, 0), width=1)
    dbg.save(os.path.join(ROOT, 'data', 'sat_seams_debug.jpg'), quality=90)
    print('debug -> data/sat_seams_debug.jpg')


if __name__ == '__main__':
    main()
