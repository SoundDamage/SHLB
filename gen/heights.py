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
import json, gzip, os, sys, math
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import (median_filter, percentile_filter, gaussian_filter,
                           map_coordinates, distance_transform_edt)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import geo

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


# ---------------------------------------------------------------- OSM masks
def osm_masks(res=1536):
    """water (satellite-filtered), buildings, wood coverage at res x res."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('pv', os.path.join(HERE, 'preview.py'))
    pv = importlib.util.module_from_spec(spec)
    argv0, sys.argv = sys.argv, ['x']
    spec.loader.exec_module(pv)
    sys.argv = argv0
    _, _, era = pv.base_image()

    step = geo.SIZE / res
    def to_px(g):
        return [((p['lon'] - geo.MAP_W_LON) * geo.KX / step,
                 (geo.MAP_N_LAT - p['lat']) * geo.KY / step) for p in g]

    def draw(mask, pts):
        ImageDraw.Draw(mask).polygon(pts, fill=255)

    m_w = Image.new('L', (res, res), 0)
    m_b = Image.new('L', (res, res), 0)
    m_wood = Image.new('L', (res, res), 0)

    def bright(pts):
        mm = Image.new('L', (res, res), 0)
        draw(mm, pts)
        ys, xs = np.nonzero(np.asarray(mm) > 127)
        if xs.size < 15:
            return 0.0
        # era is at 1536; map coordinates over
        ex = np.clip((xs * 1536 // res) * (era.shape[1] // 1536), 0, era.shape[1] - 1)
        ey = np.clip((ys * 1536 // res) * (era.shape[0] // 1536), 0, era.shape[0] - 1)
        return float(era[ey, ex].mean())

    els = json.load(gzip.open(os.path.join(ROOT, 'data', 'osm_merged.json.gz'),
                              'rt', encoding='utf-8'))['elements']
    for e in els:
        t = e.get('tags') or {}
        if e['type'] == 'way' and 'geometry' in e:
            g = e['geometry']
            closed = len(g) > 2 and g[0] == g[-1]
            if not closed:
                continue
            p = to_px(g)
            if t.get('building') or t.get('building:part'):
                draw(m_b, p)
            if t.get('natural') in ('wood',) or t.get('landuse') in ('forest',):
                draw(m_wood, p)
            if (t.get('natural') in ('water', 'bay')
                    or t.get('waterway') == 'riverbank'):
                if bright(p) <= 105:
                    draw(m_w, p)
        elif e['type'] == 'relation' and t.get('natural') == 'water':
            for mem in e.get('members', []):
                g = mem.get('geometry')
                if g and len(g) > 3:
                    p = to_px(g)
                    if bright(p) <= 105:
                        draw(m_w, p)
        elif e['type'] == 'relation':
            t2 = t
            if t2.get('type') == 'multipolygon':
                if t2.get('natural') == 'wood' or t2.get('landuse') == 'forest':
                    for mem in e.get('members', []):
                        g = mem.get('geometry')
                        if g and len(g) > 3 and g[0] == g[-1]:
                            draw(m_wood, to_px(g))
                if t2.get('building'):
                    for mem in e.get('members', []):
                        g = mem.get('geometry')
                        if g and len(g) > 3 and g[0] == g[-1]:
                            draw(m_b, to_px(g))
    return (np.asarray(m_w) > 127, np.asarray(m_b) > 127,
            np.asarray(m_wood) > 127)


def flat_water(dem_m, res=1536):
    du = np.asarray(Image.fromarray(dem_m.astype(np.float32), mode='F')
                    .resize((res, res), Image.BILINEAR)).astype(np.float32)
    k = np.ones(5) / 5
    du = np.apply_along_axis(lambda r: np.convolve(r, k, 'same'), 0, du)
    du = np.apply_along_axis(lambda r: np.convolve(r, k, 'same'), 1, du)
    from scipy.ndimage import uniform_filter
    mean = uniform_filter(du, 7)
    mean2 = uniform_filter(du * du, 7)
    return (np.clip(mean2 - mean * mean, 0, None) < 0.15 ** 2) & (mean <= 4.6)


def main():
    dem_cm = np.load(os.path.join(ROOT, 'dem15360.npy')).astype(np.float32)
    g = dem_cm / 100.0                       # 512x512, metres
    print(f'input DSM: {g.min():.2f}..{g.max():.2f} m')

    m_w, m_b, m_wood = osm_masks(1536)
    # coverage at 512
    def cover(m):
        return np.asarray(Image.fromarray((m * 255).astype(np.uint8))
                          .resize((512, 512), Image.BOX)).astype(np.float32) / 255.0
    cov_b, cov_w = cover(m_b), cover(m_wood)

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

    # -- water masks at 1536, flat water from cleaned DSM -------------------
    wmask15 = m_w | flat_water(g, 1536)

    # -- upsample vertices 513 -> 2049 (exact x4) ---------------------------
    V = np.pad(g, 1, mode='edge')             # 513 vertices @30 m
    src = np.arange(N) / 4.0                  # 0..512
    H = map_coordinates(V, np.meshgrid(src, src, indexing='ij'),
                        order=3, mode='nearest')

    # -- ring / sea / shore -------------------------------------------------
    ring = ring_mask(N)
    dist_out = distance_transform_edt(~ring) * (geo.SIZE / (N - 1))
    dist_in = distance_transform_edt(ring) * (geo.SIZE / (N - 1))
    t = np.clip(dist_out / 1200.0, 0, 1)
    smooth = t * t * (3 - 2 * t)
    sea = -(1.0 + 7.0 * smooth)
    H = np.where(ring, H, sea)

    # inland water beds
    w2049 = np.asarray(Image.fromarray((wmask15 * 255).astype(np.uint8))
                       .resize((N, N), Image.NEAREST)) > 127
    inland_water = ring & w2049
    H = np.where(inland_water, np.clip(H, -2.5, INLAND_SURFACE - 1.2), H)

    # land floor + shore shave (beach to the ocean plane at 0 m)
    land = ring & (~w2049)
    H = np.where(land, np.maximum(H, LAND_FLOOR), H)
    beach = land & (dist_in < 115)
    H = np.where(beach, np.minimum(H, 0.2 + 0.030 * dist_in), H)

    # ---------------------------------------------------------------- checks
    assert np.isfinite(H).all(), 'NaN/inf in heightmap'
    sea_h = H[~ring]
    land_h = H[land]
    print(f'sea:  {sea_h.min():.2f}..{sea_h.max():.2f} m '
          f'(expect -8..~0), land: {land_h.min():.1f}..{land_h.max():.1f} m')
    assert sea_h.min() <= -6.5, 'sea too shallow'
    assert land_h.min() >= 0.15, 'land floods below beach level'
    # town sample: median of land vertices within 250 m of the centre
    x0, z0 = geo.latlon_to_xz(59.947, 31.042)
    step = geo.SIZE / (N - 1)
    ii, jj = np.mgrid[0:N, 0:N]
    dx = jj * step - x0; dz = ii * step - z0
    near = (dx * dx + dz * dz) < 250 ** 2
    sel = near & land
    town = float(np.median(H[sel]))
    print(f'town median land height: {town:.1f} m over {int(sel.sum())} vertices '
          f'(real ~4..12)')
    assert 3.4 <= town <= 16.0, 'town height implausible'
    # dry-lake check: no land left over open water inside the ring
    lake_probe = ring & w2049
    print(f'inland water vertices: {int(lake_probe.sum())} '
          f'({100*lake_probe.sum()/ring.sum():.1f}% of island)')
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
    water15 = np.asarray(Image.fromarray((wmask15 * 255).astype(np.uint8))
                         .resize((Wp, Wp), Image.NEAREST)) > 127
    inland = np.asarray(Image.fromarray(((ring & w2049) * 255).astype(np.uint8))
                        .resize((Wp, Wp), Image.NEAREST)) > 127
    img[water15 & ~deep] = (70, 130, 200)
    img[water15 & deep] = (45, 95, 165)
    img *= (0.55 + 0.75 * hs)[..., None]
    out = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    dr = ImageDraw.Draw(out)
    # ring outline
    ring15 = np.asarray(Image.fromarray((ring * 255).astype(np.uint8))
                        .resize((Wp, Wp), Image.NEAREST)) > 127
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
