"""Preview: real Esri imagery + relief modulation + OSM vector overlay.

Modes:
  python3 gen/preview.py          -> data/preview.png      (real geography)
  python3 gen/preview.py island   -> data/preview_island.png (island concept)

Water for the island ring comes from OSM polygons plus a flatness rule on the
DEM: open Ladoga is hydro-flattened at exactly 3.50 m with zero noise, the
Neva channel is <= 0 m, land always carries noise (std >= ~0.9).
"""
import json, gzip, os, sys, math, io, time
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import geo

W = 1536
M = geo.SIZE / W
ESRI = os.path.join(ROOT, 'data', 'esri_z13.jpg')


def load_font(sz):
    for p in ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
              '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
        if os.path.exists(p):
            return ImageFont.truetype(p, sz)
    return ImageFont.load_default()


def hillshade(dem, az=315, alt=45):
    gy, gx = np.gradient(dem.astype(np.float32))
    slope = np.pi / 2 - np.arctan(np.hypot(gx, gy))
    aspect = np.arctan2(-gx, gy)
    azr, altur = np.radians(az), np.radians(alt)
    hs = (np.sin(altur) * np.sin(slope)
          + np.cos(altur) * np.cos(slope) * np.cos((azr - np.pi / 2) - aspect))
    return np.clip(hs, 0, 1)


def to_px(lon, lat):
    x, z = geo.latlon_to_xz(lat, lon)
    return x / M, z / M


def pts_px(g):
    return [to_px(p['lon'], p['lat']) for p in g]


def base_image():
    """Esri mosaic cropped to the map window, modulated by DEM hillshade."""
    esri = Image.open(ESRI).convert('RGB')
    # esri covers window + 150 m margin; crop the margin off
    mpp = geo.SIZE / W * 1  # not used; margin in esri px:
    # esri canvas: (window+300m) at 9.57 m/px -> margin px = 150/9.57
    # compute exactly from file width: esri covers (SIZE+300) m
    mp = (esri.width - int(round(geo.SIZE / (156543.03392 *
          math.cos(math.radians(geo.CENTRE_LAT)) / 2 ** 13)))) // 2
    mp = max(0, mp)
    esri = esri.crop((mp, mp, esri.width - mp, esri.height - mp))
    esri = esri.resize((W, W), Image.LANCZOS)
    era = np.asarray(esri).astype(np.float32)
    dem = np.load(os.path.join(ROOT, 'dem15360.npy')).astype(np.float32) / 100.0
    dem_img = Image.fromarray(np.clip(dem * 4, 0, 255).astype(np.uint8))
    dem_up = np.asarray(dem_img.resize((W, W), Image.BILINEAR)).astype(np.float32) / 4.0
    k = np.ones(5) / 5
    dem_up = np.apply_along_axis(lambda r: np.convolve(r, k, 'same'), 0, dem_up)
    dem_up = np.apply_along_axis(lambda r: np.convolve(r, k, 'same'), 1, dem_up)
    hs = hillshade(dem_up)
    arr = era.copy()
    arr *= (0.70 + 0.60 * hs)[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)), dem_up, era


def water_masks(dem_up):
    """Flat & low = open water (lake 3.50 std0, channel <=0), smoothed."""
    from scipy.ndimage import uniform_filter
    d = dem_up.astype(np.float32)
    mean = uniform_filter(d, 7)
    mean2 = uniform_filter(d * d, 7)
    var = np.clip(mean2 - mean * mean, 0, None)
    return (var < 0.15 ** 2) & (mean <= 4.6)


# Ладожский мост через Неву (трасса «Кола», мемориал «Прорыв»)
BRIDGE_LAT, BRIDGE_LON = 59.90781168260869, 30.98751775217391


def island_ring_mask():
    clat, clon = 59.947, 31.042
    cx, cz = geo.latlon_to_xz(clat, clon)
    yy, xx = np.mgrid[0:W, 0:W].astype(np.float32)
    X, Z = xx * M, yy * M
    th = np.arctan2(Z - cz, X - cx)
    # фрактальная береговая линия: 14 гармоник (2..43 оборота) —
    # крупные заливы, средние мысы, мелкие бухты; нормировка к ±14%
    terms = ((2, 620, 0.7), (3, 430, -1.1), (5, 340, 2.0), (7, 260, -0.5),
             (11, 170, 1.9), (13, 130, -2.4), (17, 100, 0.3), (19, 85, 2.7),
             (23, 65, -1.2), (29, 50, 2.2), (31, 40, -0.8), (37, 30, 1.4),
             (41, 22, -2.9), (43, 16, 0.9))
    smax = float(sum(a for _, a, _ in terms))
    s = np.zeros_like(th)
    for k, a, p in terms:
        s += a * np.sin(k * th + p)
    rlim = 6000 * (1 + 0.14 * s / smax)
    # локальная выпуклость к Ладожскому мосту: берём участок с запасом
    bx, bz = geo.latlon_to_xz(BRIDGE_LAT, BRIDGE_LON)
    th0 = math.atan2(bz - cz, bx - cx)
    dth = np.arctan2(np.sin(th - th0), np.cos(th - th0))
    rlim = rlim + 1200 * np.exp(-(dth / 0.60) ** 2)
    return np.hypot(X - cx, Z - cz) < rlim


def main():
    island = 'island' in sys.argv
    img, dem_up, era = base_image()

    def water_real(pts):
        """Спутниковая проверка: под полигоном воды должно быть темно.
        Яркость > 105 = суша/теплицы/засохший пруд -> не рисуем как воду."""
        m = Image.new('L', (W, W), 0)
        ImageDraw.Draw(m).polygon(pts, fill=255)
        ys, xs = np.nonzero(np.asarray(m) > 127)
        if xs.size < 15:
            return True
        return float(era[ys, xs].mean()) <= 105

    skipped = [0]

    # --- vector layers ---
    def new_mask():
        return Image.new('L', (W, W), 0)

    m_water, m_wet = new_mask(), new_mask()
    m_wood, m_scrub, m_grass = new_mask(), new_mask(), new_mask()
    m_bld, m_ind, m_rail = new_mask(), new_mask(), new_mask()
    roads = {k: new_mask() for k in ('major', 'street', 'minor', 'path')}
    dw = {k: ImageDraw.Draw(v) for k, v in
          dict(water=m_water, wet=m_wet, wood=m_wood, scrub=m_scrub,
               grass=m_grass, bld=m_bld, ind=m_ind, rail=m_rail,
               **roads).items()}

    els = json.load(gzip.open(os.path.join(ROOT, 'data', 'osm_merged.json.gz'),
                              'rt', encoding='utf-8'))['elements']
    HW = {'trunk': 'major', 'primary': 'major', 'secondary': 'major',
          'tertiary': 'street', 'unclassified': 'street',
          'residential': 'street', 'living_street': 'street',
          'pedestrian': 'street', 'service': 'minor',
          'track': 'path', 'path': 'path', 'footway': 'path',
          'steps': 'path', 'cycleway': 'path'}

    def line(dr, g, w):
        p = pts_px(g)
        if len(p) >= 2:
            dr.line(p, fill=255, width=w, joint='curve')

    for e in els:
        t = e.get('tags') or {}
        if e['type'] == 'way' and 'geometry' in e:
            g = e['geometry']
            closed = len(g) > 2 and g[0] == g[-1]
            nat = t.get('natural')
            if closed and nat == 'wetland':
                dw['wet'].polygon(pts_px(g), fill=255)
            elif closed and (nat in ('water', 'bay')
                             or t.get('waterway') == 'riverbank'):
                p = pts_px(g)
                if water_real(p):
                    dw['water'].polygon(p, fill=255)
                else:
                    skipped[0] += 1
            elif closed and t.get('landuse') in ('residential', 'industrial',
                                                 'retail', 'commercial'):
                dw['ind'].polygon(pts_px(g), fill=255)
            elif closed and t.get('landuse') in ('grass', 'meadow', 'forest',
                                                 'village_green'):
                dw['grass'].polygon(pts_px(g), fill=255)
            elif t.get('building') or t.get('building:part'):
                dw['bld'].polygon(pts_px(g), fill=255)
            if t.get('railway') in ('rail', 'tram', 'narrow_gauge'):
                line(dw['rail'], g, 1)
            hw = t.get('highway')
            if hw in HW:
                line(dw[HW[hw]], g, {'major': 3, 'street': 2,
                                     'minor': 1, 'path': 1}[HW[hw]])
        elif e['type'] == 'relation':
            for mem in e.get('members', []):
                g = mem.get('geometry')
                if not g or len(g) < 4:
                    continue
                if t.get('type') == 'multipolygon' and t.get('natural') == 'wetland':
                    dw['wet'].polygon(pts_px(g), fill=255)
                elif t.get('type') == 'multipolygon' and t.get('natural') == 'water':
                    p = pts_px(g)
                    if water_real(p):
                        dw['water'].polygon(p, fill=255)
                    else:
                        skipped[0] += 1

    def blend(color, mask, alpha):
        a = (np.asarray(mask).astype(np.float32) / 255.0 * alpha)[..., None]
        arr = np.asarray(img).astype(np.float32)
        arr = arr * (1 - a) + np.array(color, np.float32) * a
        return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

    img = blend((70, 90, 70), m_ind, 0.30)
    img = blend((150, 190, 110), m_grass, 0.25)
    img = blend((40, 105, 50), m_wood, 0.40)
    img = blend((105, 140, 80), m_scrub, 0.30)
    img = blend((120, 135, 85), m_wet, 0.35)
    img = blend((60, 130, 220), m_water, 0.35)
    img = blend((150, 150, 150), m_rail, 0.9)
    for col, key, a in (((255, 90, 90), 'major', 0.95), ((255, 190, 70), 'street', 0.95),
                        ((255, 240, 160), 'minor', 0.9), ((215, 215, 215), 'path', 0.8)):
        img = blend(col, roads[key], a)
    img = blend((240, 185, 120), m_bld, 0.95)

    if island:
        import island as isl
        raw = np.load(os.path.join(ROOT, 'dem15360.npy')).astype(np.float32) / 100.0
        land, inland, sea, cand = isl.masks(1536, raw)
        a = sea.astype(np.float32)[..., None] * 0.88
        arr = np.asarray(img).astype(np.float32)
        arr = arr * (1 - a) + np.array([26, 62, 118], np.float32) * a
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        # внутриостровная вода без OSM-полигона (разрывы Ладоги/каналов)
        gap = inland & ~(np.asarray(m_water) > 127)
        img = blend((70, 130, 200), Image.fromarray((gap * 255).astype(np.uint8)), 0.55)

    # --- overlays ---
    dr = ImageDraw.Draw(img)
    f, fs = load_font(16), load_font(13)
    for km in range(1, 15):
        p = int(km * 1000 / M)
        dr.line([(p, 0), (p, W)], fill=(255, 255, 255), width=1)
        dr.line([(0, p), (W, p)], fill=(255, 255, 255), width=1)
        dr.text((p + 3, 3), f'{km}', font=fs, fill=(255, 255, 255),
                stroke_width=1, stroke_fill=(0, 0, 0))
        dr.text((3, p + 3), f'{km}', font=fs, fill=(255, 255, 255),
                stroke_width=1, stroke_fill=(0, 0, 0))
    dr.rectangle([0, 0, W - 1, W - 1], outline=(255, 255, 255), width=2)

    marks = [
        (412960821, 'Ладожский мост', (8, -6)),
        (4580733, 'Орехов остров', (8, -24)),
        (1732012, 'крепость Орешек', (8, -8)),
        (647858665, 'больница', (8, -22)),
        (38183731, 'центр города', (8, -6)),
        (38183495, 'бетонный завод', (8, 6)),
        (38183726, 'судоверфь', (8, -22)),
        (38183706, 'Двина (12 эт.)', (8, 8)),
        (647026438, 'МЧС', (8, -6)),
        (38183481, 'КСК Невский', (8, 8)),
    ]
    by_id = {(e['type'], e['id']): e for e in els}

    def geom_of(e):
        if e.get('geometry'):
            return e['geometry']
        for m in e.get('members') or []:
            if m.get('geometry'):
                return m['geometry']
        return None

    for wid, name, (dx, dy) in marks:
        e = by_id.get(('way', wid)) or by_id.get(('relation', wid))
        g = geom_of(e) if e else None
        if not g:
            continue
        cx = sum(p['lon'] for p in g) / len(g)
        cy = sum(p['lat'] for p in g) / len(g)
        x, y = to_px(cx, cy)
        dr.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(255, 40, 40),
                   outline=(255, 255, 255))
        dr.text((x + dx, y + dy), name, font=fs, fill=(255, 255, 255),
                stroke_width=2, stroke_fill=(0, 0, 0))

    for name, lon, lat in [('Ладожское озеро', 31.13, 59.99),
                           ('Нева', 31.063, 59.966)]:
        x, y = to_px(lon, lat)
        dr.text((x, y), name, font=f, fill=(235, 248, 255),
                stroke_width=2, stroke_fill=(15, 50, 95))

    title = ('ШЛИССЕЛЬБУРГ · КОНЦЕПЦИЯ ОСТРОВА · Esri + OSM + DEM'
             if island else
             'ШЛИССЕЛЬБУРГ · ПРЕВЬЮ: спутник Esri + рельеф + OSM · 15.36 x 15.36 км')
    dr.rectangle([0, 0, 780, 30], fill=(0, 0, 0))
    dr.text((8, 6), title, font=f, fill=(255, 255, 255))
    sb = int(1000 / M)
    dr.rectangle([20, W - 40, 20 + sb, W - 32], fill=(255, 255, 255))
    dr.rectangle([20, W - 40, 20 + sb // 2, W - 32], fill=(0, 0, 0))
    dr.text((20 + sb + 8, W - 44), '1 км', font=f, fill=(255, 255, 255),
            stroke_width=2, stroke_fill=(0, 0, 0))

    # где стоит здание — там не вода (грубые полигоны не заходят в город)
    import island as _isl
    _b = _isl.building_mask(W)
    _w = (np.asarray(m_water) > 127) & ~_b
    m_water = Image.fromarray((_w * 255).astype(np.uint8))

    print(f'satellite filter: skipped {skipped[0]} dry/land water polygons')
    out = os.path.join(ROOT, 'data',
                       'preview_island.png' if island else 'preview.png')
    img.save(out, optimize=True)
    print('wrote', out, os.path.getsize(out) // 1024, 'KB')


if __name__ == '__main__':
    main()
