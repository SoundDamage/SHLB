"""Heightmap generation for the DayZ terrain (vertex grid 2049x2049 @ 7.5 m).

Pipeline:
  1. load Copernicus DSM (512 cells @ 30 m, stored in centimetres)
  2. clean spikes: OSM building footprints -> local median, forest canopy ->
     local p25 offset removal
  3. gentle gaussian smooth, upsample vertices 513 -> 2049 (exact x4)
  4. island ring (same fractal harmonics as preview) -> sea outside, depth by
     distance from the coast; shore strip shaved to the ocean plane (0 m)
  5. inland water beds clipped below their surface (surface 3.2 m)
  6. land floor clamp 3.4 m so banks stay above the inland water surface

Outputs: data/heightmap.npy (float32, metres), data/preview_heights.png
"""
import os, sys, math
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import (median_filter, percentile_filter, gaussian_filter,
                           map_coordinates, distance_transform_edt)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import geo
import island

N = 2049                 # vertices per side (2048 cells x 7.5 m)
INLAND_SURFACE = 3.2     # water surface of Neva/lakes/canals, m
LAND_FLOOR = 3.4         # minimum dry-land height, m


# ---------------------------------------------------------------- ring (copy
# of preview.island_ring_mask harmonics -- keep in sync!)
def ring_mask(res):
    clat, clon = 59.947, 31.042
    cx, cz = geo.latlon_to_xz(clat, clon)
    step = geo.SIZE / (res - 1)
    yy, xx = np.mgrid[0:res, 0:res].astype(np.float64)
    X, Z = xx * step, yy * step
    th = np.arctan2(Z - cz, X - cx)
    terms = ((2, 620, 0.7), (3, 430, -1.1), (5, 340, 2.0), (7, 260, -0.5),
             (11, 170, 1.9), (13, 130, -2.4), (17, 100, 0.3), (19, 85, 2.7),
             (23, 65, -1.2), (29, 50, 2.2), (31, 40, -0.8), (37, 30, 1.4),
             (41, 22, -2.9), (43, 16, 0.9))
    smax = float(sum(a for _, a, _ in terms))
    s = np.zeros_like(th)
    for k, a, p in terms:
        s += a * np.sin(k * th + p)
    rlim = 6000 * (1 + 0.14 * s / smax)
    bx, bz = geo.latlon_to_xz(59.90781168260869, 30.98751775217391)
    th0 = math.atan2(bz - cz, bx - cx)
    dth = np.arctan2(np.sin(th - th0), np.cos(th - th0))
    rlim = rlim + 1200 * np.exp(-(dth / 0.60) ** 2)
    return np.hypot(X - cx, Z - cz) < rlim


def main():
    dem_cm = np.load(os.path.join(ROOT, 'dem15360.npy')).astype(np.float32)
    g = dem_cm / 100.0                       # 512x512, metres
    raw = g.copy()                           # pre-cleaning, for water tests
    print(f'input DSM: {g.min():.2f}..{g.max():.2f} m')

    # coverage at 512
    import json, gzip
    els = json.load(gzip.open(os.path.join(ROOT, 'data', 'osm_merged.json.gz'),
                              'rt', encoding='utf-8'))['elements']
    def raster(tags_pred, res=1536):
        m = Image.new('L', (res, res), 0)
        dr = ImageDraw.Draw(m)
        step_ = geo.SIZE / res
        def add(g):
            if g and len(g) > 2 and g[0] == g[-1]:
                dr.polygon([((p['lon'] - geo.MAP_W_LON) * geo.KX / step_,
                             (geo.MAP_N_LAT - p['lat']) * geo.KY / step_)
                            for p in g], fill=255)
        for e in els:
            t = e.get('tags') or {}
            if e['type'] == 'way' and 'geometry' in e and tags_pred(t):
                add(e['geometry'])
            elif e['type'] == 'relation' and tags_pred(t):
                for mem in e.get('members', []):
                    if mem.get('type') == 'way':
                        add(mem.get('geometry'))
        return np.asarray(m) > 127
    m_b = raster(lambda t: bool(t.get('building') or t.get('building:part')))
    m_w = raster(lambda t: t.get('natural') == 'wood' or t.get('landuse') == 'forest')
    def cover(m):
        return np.asarray(Image.fromarray((m * 255).astype(np.uint8))
                          .resize((512, 512), Image.BOX)).astype(np.float32) / 255.0
    cov_b, cov_w = cover(m_b), cover(m_w)

    # -- spike cleaning -----------------------------------------------------
    bmask = cov_b > 0.25
    for _ in range(4):                        # iterated median on buildings
        med = median_filter(g, size=5)
        g = np.where(bmask, med, g)
    fmask = cov_w > 0.5
    med9 = median_filter(g, size=9)
    p25 = percentile_filter(g, percentile=25, size=9)
    g = np.where(fmask, g - 0.6 * np.clip(med9 - p25, 0, None), g)
    g = gaussian_filter(g, sigma=0.8)
    print(f'cleaned:   {g.min():.2f}..{g.max():.2f} m; '
          f'buildings {int(bmask.sum())} cells, forest {int(fmask.sum())} cells')

    # -- island shape + water (shared with preview; RAW dem for water tests)
    cand = island.land_candidate(N)
    water = island.water_all(N, raw)
    inland_water = cand & water
    land = cand & ~water
    sea_mask = ~cand

    # -- upsample vertices 513 -> 2049 (exact x4) ---------------------------
    V = np.pad(g, 1, mode='edge')             # 513 vertices @30 m
    srcg = np.arange(N) / 4.0                 # 0..512
    H = map_coordinates(V, np.meshgrid(srcg, srcg, indexing='ij'),
                        order=3, mode='nearest')

    # -- sea depth by distance from the island ------------------------------
    step_m = geo.SIZE / (N - 1)
    dist_out = distance_transform_edt(sea_mask) * step_m
    t = np.clip(dist_out / 1200.0, 0, 1)
    smooth = t * t * (3 - 2 * t)
    H = np.where(sea_mask, -(1.0 + 7.0 * smooth), H)

    # inland water beds (only true water -- the town is never touched)
    H = np.where(inland_water, np.clip(H, -2.5, INLAND_SURFACE - 1.2), H)

    # land floor + gentle beach only on the OUTER island coast
    H = np.where(land, np.maximum(H, LAND_FLOOR), H)
    dist_in = distance_transform_edt(cand) * step_m
    beach = land & (dist_in < 65)
    H = np.where(beach, np.minimum(H, 0.3 + 0.035 * dist_in), H)

    # ---------------------------------------------------------------- checks
    assert np.isfinite(H).all(), 'NaN/inf in heightmap'
    sea_h = H[sea_mask]
    land_h = H[land]
    print(f'sea:  {sea_h.min():.2f}..{sea_h.max():.2f} m '
          f'(expect -8..~0), land: {land_h.min():.1f}..{land_h.max():.1f} m')
    assert sea_h.min() <= -6.5, 'sea too shallow'
    assert land_h.min() >= 0.15, 'land floods below beach level'
    # regression guard: NO building may sit below the inland water surface
    bsel = island.building_mask(N) & cand
    drowned = float((H[bsel] < INLAND_SURFACE).mean())
    print(f'buildings below water level: {100*drowned:.2f}% '
          f'of {int(bsel.sum())} building vertices (was 5.15% classified water)')
    assert drowned < 0.01, 'buildings flooded again!'
    print(f'inland water vertices: {int(inland_water.sum())} '
          f'({100*inland_water.sum()/cand.sum():.1f}% of island)')
    # lake inside ring sample (59.98, 31.135 -> inside ring? NE lobe)
    x, z = geo.latlon_to_xz(59.965, 31.10)
    li, lj = int(z / (geo.SIZE / (N - 1))), int(x / (geo.SIZE / (N - 1)))
    print(f'guba/lake vertex: {H[li, lj]:.2f} m (water bed <= 2.0 or sea)')

    np.save(os.path.join(ROOT, 'data', 'heightmap.npy'), H.astype(np.float32))
    print('wrote data/heightmap.npy', H.shape, 'float32')

    # -------------------------------------------------------------- preview
    Wp = 1536
    Hs = np.asarray(Image.fromarray(H.astype(np.float32), mode='F')
                    .resize((Wp, Wp), Image.BILINEAR))
    gy, gx = np.gradient(Hs)
    slope = np.pi / 2 - np.arctan(np.hypot(gx, gy))
    aspect = np.arctan2(-gx, gy)
    az, alt = np.radians(315), np.radians(45)
    hs = np.clip(np.sin(alt) * np.sin(slope) +
                 np.cos(alt) * np.cos(slope) * np.cos((az - np.pi / 2) - aspect),
                 0, 1)
    # colour ramp by height
    img = np.zeros((Wp, Wp, 3), np.float32)
    h = Hs
    img[...] = np.stack([60 + 60 * np.clip(h / 40, 0, 1),
                         110 + 70 * np.clip(h / 40, 0, 1),
                         60 + 30 * np.clip(h / 40, 0, 1)], -1)
    deep = h < 0
    d = np.clip(-h / 8, 0, 1)
    img[deep] = np.stack([30 + 20 * (1 - d[deep]),
                          70 + 40 * (1 - d[deep]),
                          130 + 60 * (1 - d[deep])], -1)
    # fractional water coverage (2049 -> 1536 BOX): anti-aliased edge
    _w = (np.asarray(Image.fromarray(((inland_water | sea_mask) * 255)
                                     .astype(np.uint8))
                     .resize((Wp, Wp), Image.BOX))
          .astype(np.float32) / 255.0)[..., None]
    _wc = np.where(deep[..., None],
                   np.array([45, 95, 165], np.float32),
                   np.array([70, 130, 200], np.float32))
    img = img * (1 - _w) + _wc * _w
    img *= (0.55 + 0.75 * hs)[..., None]
    out = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    dr = ImageDraw.Draw(out)
    # ring outline (BOX coverage > 0.5 -> smooth centreline)
    ring15 = np.asarray(Image.fromarray((cand * 255).astype(np.uint8))
                        .resize((Wp, Wp), Image.BOX)) > 127
    edge = ring15 & ~np.roll(ring15, 1, 0) | ring15 & ~np.roll(ring15, 1, 1)
    for idx in zip(*np.nonzero(edge)):
        out.putpixel((idx[1], idx[0]), (255, 255, 255))
    f = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 16)
    dr.rectangle([0, 0, 760, 30], fill=(0, 0, 0))
    dr.text((8, 6), 'ВЫСОТЫ · карта 2049×2049 @7.5 м · реальные метры + море',
            font=f, fill=(255, 255, 255))
    for km in range(1, 15):
        p = km * 100
        dr.line([(p, 0), (p, Wp)], fill=(255, 255, 255), width=1)
        dr.line([(0, p), (Wp, p)], fill=(255, 255, 255), width=1)
    dr.rectangle([0, 0, Wp - 1, Wp - 1], outline=(255, 255, 255), width=2)
    out.save(os.path.join(ROOT, 'data', 'preview_heights.png'), optimize=True)
    print('wrote data/preview_heights.png')


if __name__ == '__main__':
    main()
