"""Single source of truth for the island shape and water masks.

Island = union of gaussian blobs (lobes covering every populated place) warped
by smooth 2-D noise -> irregular DayZ-like coast with bays and peninsulas,
never a radial circle.  Water = OSM polygons (satellite-brightness filtered)
plus a *strict* DEM rule that fires only on dead-flat, dark cells (open Ladoga
is exactly 3.50 m with zero variance; towns are never both flat and dark).
The DEM rule MUST run on the raw pre-cleaning DSM.
"""
import json, gzip, os, sys
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import geo

# lat, lon, sigma_m, weight -- every settlement / corridor sits well inside
BLOBS = [
    (59.947, 31.042, 3100, 1.00),   # Шлиссельбург centre + Орешек
    (59.958, 30.945, 3000, 0.95),   # NW dacha grid
    (59.985, 31.072, 2500, 0.90),   # Новая Ладога
    (59.912, 31.115, 2900, 0.95),   # SE: Пролетарка / Синявино
    (59.908, 30.988, 2300, 0.90),   # Ладожский мост (SW)
    (59.925, 31.045, 2400, 0.95),   # южный пояс
    (59.938, 31.098, 2100, 0.85),   # восточный берег вдоль губы
    (59.900, 30.935, 1900, 0.85),   # западный въезд Р-21
    (59.885, 31.030, 2200, 0.85),   # южные поля / Ладога-посёлок
    (59.975, 31.010, 2200, 0.85),   # северный пояс (Песочный/Мга)
    (59.903, 30.910, 1500, 0.90),   # Р-21 выходит к западной кромке
    (59.966, 30.985, 1900, 0.80),   # связка NW-пояса с городом
    (59.870, 30.917, 1300, 0.80),   # деревня у SW-угла окна
]
THRESHOLD = 0.40
NOISE_AMP = 0.16          # relative coast wobble
ERA = None                # cached raw Esri window (1536^2, float32)


def _era():
    global ERA
    if ERA is None:
        im = Image.open(os.path.join(ROOT, 'data', 'esri_z13.jpg')).convert('RGB')
        epp = (geo.SIZE + 300) / im.width          # m per esri pixel
        mp = int(round(150 / epp))                 # 150 m margin each side
        im = im.crop((mp, mp, im.width - mp, im.height - mp))
        im = im.resize((1536, 1536), Image.LANCZOS)
        ERA = np.asarray(im).astype(np.float32)
    return ERA


def _noise(res):
    """Smooth pseudo-noise, defined in normalised coords -> same at any res."""
    rng = np.random.default_rng(20261222)
    def octave(cells):
        g = rng.uniform(-1, 1, (cells, cells))
        im = Image.fromarray(((g + 1) * 127.5).astype(np.uint8))
        im = im.resize((res, res), Image.BICUBIC)
        return np.asarray(im).astype(np.float32) / 127.5 - 1.0
    return 0.85 * octave(7) + 0.15 * octave(17)


def land_candidate(res, return_field=False):
    """Irregular island mask (bool res x res) + optional noisy field."""
    step = geo.SIZE / (res - 1)
    yy, xx = np.mgrid[0:res, 0:res].astype(np.float64)
    X, Z = xx * step, yy * step
    F = np.zeros((res, res), np.float32)
    for lat, lon, sig, w in BLOBS:
        bx, bz = geo.latlon_to_xz(lat, lon)
        d2 = (X - bx) ** 2 + (Z - bz) ** 2
        F += w * np.exp(-d2 / (2.0 * sig * sig))
    F *= (1.0 + NOISE_AMP * _noise(res))
    from scipy.ndimage import gaussian_filter
    F = gaussian_filter(F, 3.0 * res / 1536.0)   # ~30 m: smooth organic coast
    mask = F > THRESHOLD
    return (mask, F) if return_field else mask


def osm_water(res):
    """OSM water polygons at res, kept only where the satellite cell is dark
    (per-pixel waterline: quays, bridges and filled channels stay land)."""
    era = _era()
    step = geo.SIZE / res
    # per-cell brightness at res
    bright = np.asarray(Image.fromarray(era.mean(-1), mode='F')
                        .resize((res, res), Image.BOX))

    def to_px(g):
        return [((p['lon'] - geo.MAP_W_LON) * geo.KX / step,
                 (geo.MAP_N_LAT - p['lat']) * geo.KY / step) for p in g]

    m = Image.new('L', (res, res), 0)
    dr = ImageDraw.Draw(m)
    els = json.load(gzip.open(os.path.join(ROOT, 'data', 'osm_merged.json.gz'),
                              'rt', encoding='utf-8'))['elements']
    for e in els:
        t = e.get('tags') or {}
        polys = []
        if e['type'] == 'way' and 'geometry' in e:
            g = e['geometry']
            if len(g) > 2 and g[0] == g[-1] and (
                    t.get('natural') in ('water', 'bay')
                    or t.get('waterway') == 'riverbank'):
                polys.append(g)
        elif e['type'] == 'relation' and t.get('natural') == 'water':
            for mem in e.get('members', []):
                g = mem.get('geometry')
                if g and len(g) > 3:
                    polys.append(g)
        for g in polys:
            dr.polygon(to_px(g), fill=255)
    drawn = np.asarray(m) > 127
    return drawn & (bright <= 95.0)


def dem_water(raw512, res):
    """Strict rule on the RAW dem: open lake (3.40-3.62 m, std<0.08) or dark
    channel (<=1.5 m), only where the satellite is dark (<80)."""
    from scipy.ndimage import uniform_filter
    era = _era()
    eb = np.asarray(Image.fromarray(era.mean(-1), mode='F')
                    .resize((512, 512), Image.BOX))
    g = raw512.astype(np.float32)
    mean = uniform_filter(g, 7)
    mean2 = uniform_filter(g * g, 7)
    std = np.sqrt(np.clip(mean2 - mean * mean, 0, None))
    # very dark low cell = channel/open water (Neva surface sits at 3.00 m)
    chan = (eb < 50.0) & (g <= 3.62)
    # dead-flat 3.40-3.62 m band = open lake surface (gently sloping land
    # always has larger window std; roads are excluded below)
    lake = (mean >= 3.40) & (mean <= 3.62) & (std < 0.04) & (eb < 100.0)
    deep = (g <= 1.5) & (eb < 80.0)
    m512 = (chan | lake | deep) & ~road512(raw512)
    return np.asarray(Image.fromarray((m512 * 255).astype(np.uint8))
                      .resize((res, res), Image.NEAREST)) > 127


_BMASK = {}


def building_mask(res):
    """OSM building footprints: where a building stands, it is land."""
    if res in _BMASK:
        return _BMASK[res]
    step = geo.SIZE / res
    m = Image.new('L', (res, res), 0)
    dr = ImageDraw.Draw(m)
    els = json.load(gzip.open(os.path.join(ROOT, 'data', 'osm_merged.json.gz'),
                              'rt', encoding='utf-8'))['elements']

    def add(g):
        if g and len(g) > 2 and g[0] == g[-1]:
            dr.polygon([((p['lon'] - geo.MAP_W_LON) * geo.KX / step,
                         (geo.MAP_N_LAT - p['lat']) * geo.KY / step)
                        for p in g], fill=255)
    for e in els:
        t = e.get('tags') or {}
        if e['type'] == 'way' and 'geometry' in e and (
                t.get('building') or t.get('building:part')):
            add(e['geometry'])
        elif e['type'] == 'relation' and (t.get('building') or t.get('building:part')):
            for mem in e.get('members', []):
                if mem.get('type') == 'way':
                    add(mem.get('geometry'))
    b = np.asarray(m) > 127
    _BMASK[res] = b
    return b


_ROAD = {}


def road512(raw512):
    """Cells crossed by a highway/railway: those are never water (quays,
    dark streets), while the raw DEM keeps bridges as land decks."""
    if 512 in _ROAD:
        return _ROAD[512]
    step = geo.SIZE / 512
    m = Image.new('L', (512, 512), 0)
    dr = ImageDraw.Draw(m)
    els = json.load(gzip.open(os.path.join(ROOT, 'data', 'osm_merged.json.gz'),
                              'rt', encoding='utf-8'))['elements']
    for e in els:
        t = e.get('tags') or {}
        if e['type'] == 'way' and 'geometry' in e and (
                t.get('highway') or t.get('railway')):
            p = [((q['lon'] - geo.MAP_W_LON) * geo.KX / step,
                  (geo.MAP_N_LAT - q['lat']) * geo.KY / step)
                 for q in e['geometry']]
            if len(p) >= 2:
                dr.line(p, fill=255, width=1, joint='curve')
    r = np.asarray(m) > 127
    _ROAD[512] = r
    return r


def water_all(res, raw512):
    """OSM + strict-DEM water, hard-excluding anything under a building."""
    w = osm_water(res) | dem_water(raw512, res)
    return w & ~building_mask(res)


def masks(res, raw512):
    """(land, inland_water, sea, candidate) at res."""
    cand = land_candidate(res)
    water = water_all(res, raw512)
    land = cand & ~water
    inland = cand & water
    sea = ~cand
    return land, inland, sea, cand
