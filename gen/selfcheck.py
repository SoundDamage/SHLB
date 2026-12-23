"""Self-checks for the map generator. Run any time: python3 gen/selfcheck.py

Every invariant that has bitten someone in the community is asserted here:
grid maths, projection round-trip, tile geometry, catalog sanity.
"""
import json, gzip, math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import geo

fails = []


def check(name, cond, detail=''):
    if cond:
        print(f'  ok   {name}')
    else:
        fails.append(name)
        print(f'  FAIL {name} {detail}')


def grid():
    print('[grid]')
    check('size 15360', geo.SIZE == 15360)
    check('terrain 2048 x 7.5 = 15360',
          geo.TERRAIN_N * geo.CELL == geo.SIZE, f'{geo.TERRAIN_N}*{geo.CELL}')
    check('land = terrain/8 (client rule)', geo.LAND_N * 8 == geo.TERRAIN_N)
    check('tiles 32 x 480 = 15360', geo.TILES * geo.TILE_M == geo.SIZE)
    check('tiles_in_row divisible by 4 (happy path)', geo.TILES % 4 == 0)
    # mapframe: estimated size must equal actual
    overlap_total = geo.OVERLAP_PX * 2          # 16 px each side
    step = geo.TILE_PX - overlap_total          # 480 px advance
    est = step * geo.TILES
    check('mapframe estimated == actual (no stretch)',
          est == geo.SIZE, f'estimated {est} vs {geo.SIZE}')
    check('tile step px == tile metres at 1 m/px', step == geo.TILE_M)


def projection():
    print('[projection]')
    for lat, lon in [(geo.MAP_N_LAT, geo.MAP_W_LON),
                     (geo.MAP_W_LAT, geo.MAP_E_LON),
                     (59.945, 31.035)]:
        x, z = geo.latlon_to_xz(lat, lon)
        lat2, lon2 = geo.xz_to_latlon(x, z)
        check(f'roundtrip {lat:.4f},{lon:.4f}',
              abs(lat - lat2) < 1e-9 and abs(lon - lon2) < 1e-9,
              f'got {lat2},{lon2}')
    x, z = geo.latlon_to_xz(geo.MAP_N_LAT, geo.MAP_W_LON)
    check('NW corner = (0,0)', abs(x) < 1e-6 and abs(z) < 1e-6, f'{x},{z}')
    x, z = geo.latlon_to_xz(geo.MAP_W_LAT, geo.MAP_E_LON)
    check('SE corner = (15360,15360)', abs(x - geo.SIZE) < 1 and abs(z - geo.SIZE) < 1,
          f'{x},{z}')


def tile_crop():
    print('[tile crop]')
    # tile tx,ty starts at (480*tx - 16, 480*ty - 16) px of the full image
    # first tile must begin 16 px before 0 (half overlap is edge padding)
    check('tile 0 starts at -16 px', 480 * 0 - geo.OVERLAP_PX == -16)
    last = 480 * (geo.TILES - 1) - geo.OVERLAP_PX + geo.TILE_PX
    check('last tile ends at size+16', last == geo.SIZE + 16, f'{last}')


def catalog():
    print('[catalog]')
    p = os.path.join(ROOT, 'catalog.json')
    if not os.path.exists(p):
        check('catalog.json exists', False); return
    cat = json.load(open(p))
    check('catalog has models', len(cat) > 5000, len(cat))
    bad_path = bad_dim = bad_ctr = 0
    asm = 0
    for k, v in cat.items():
        if not k.startswith('dz\\') or k != k.lower():
            bad_path += 1
        if not (0 <= v['dim'][0] < 500 and 0 <= v['dim'][1] < 500
                and 0 <= v['dim'][2] < 500):
            bad_dim += 1
        if v.get('ctr') and not (-150 < v['c'][1] < 150):
            bad_ctr += 1
        if v.get('asm'):
            asm += 1
    check('vanilla dz\\ only, lowercase', bad_path == 0, bad_path)
    check('dims 0..500 m (decals may be flat)', bad_dim == 0, bad_dim)
    check('centre offsets < 150 m', bad_ctr == 0, bad_ctr)
    check('assembled pieces flagged, 0<asm<100', 0 < asm < 100, asm)


def _inside(p, margin=0.003):
    return (geo.MAP_W_LAT - margin <= p['lat'] <= geo.MAP_N_LAT + margin
            and geo.MAP_W_LON - margin <= p['lon'] <= geo.MAP_E_LON + margin)


def osm_data():
    print('[osm]')
    p = os.path.join(ROOT, 'data', 'osm_merged.json.gz')
    if not os.path.exists(p):
        check('osm extract exists', False); return
    d = json.load(gzip.open(p, 'rt', encoding='utf-8'))
    els = d['elements']
    w = sum(1 for e in els if e['type'] == 'way' and e.get('tags', {}).get('building'))
    h = sum(1 for e in els if e['type'] == 'way' and e.get('tags', {}).get('highway'))
    check('town buildings > 2000', w > 2000, w)
    check('town highways > 1500', h > 1500, h)
    w_tot = w_in = 0
    for e in els:
        if e['type'] == 'way' and e.get('geometry'):
            w_tot += 1
            if any(_inside(q) for q in e['geometry']):
                w_in += 1
    frac = w_in / max(w_tot, 1)
    check('ways touch the map window (>=99%)', frac >= 0.99,
          f'{100*frac:.2f}% ({w_tot - w_in} fully outside)')
    # foreign nodes are filtered by osmload; check the merged product if present
    m = os.path.join(ROOT, 'data', 'osm_merged.json.gz')
    if os.path.exists(m):
        me = json.load(gzip.open(m, 'rt', encoding='utf-8'))['elements']
        out_n = sum(1 for e in me if e['type'] == 'node'
                    and not (geo.MAP_W_LAT - 600 / geo.KY <= e['lat']
                             <= geo.MAP_N_LAT + 600 / geo.KY
                             and geo.MAP_W_LON - 600 / geo.KX <= e['lon']
                             <= geo.MAP_E_LON + 600 / geo.KX))
        check('merged nodes inside window', out_n == 0, out_n)
        mb = sum(1 for e in me if e['type'] == 'way'
                 and (e.get('tags') or {}).get('building'))
        check('merged buildings > 10000', mb > 10000, mb)
        check('merged elements > 80000', len(me) > 80000, len(me))


def dem():
    print('[dem]')
    p = os.path.join(ROOT, 'dem15360.npy')
    if not os.path.exists(p):
        check('dem exists', False); return
    import numpy as np
    a = np.load(p)
    check('shape 512x512 (30 m cells)', a.shape == (512, 512), a.shape)
    check('stored in centimetres, 0..80 m plausible',
          a.min() > -1500 and a.max() < 8000, f'{a.min()}..{a.max()} cm')


def heights():
    print('[heights]')
    p = os.path.join(ROOT, 'data', 'heightmap.npy')
    if not os.path.exists(p):
        check('heightmap exists', False); return
    import numpy as np
    a = np.load(p)
    check('shape 2049x2049 float32', a.shape == (2049, 2049) and a.dtype == np.float32,
          f'{a.shape} {a.dtype}')
    check('finite everywhere', bool(np.isfinite(a).all()))
    check('sea reaches -6.5 m or deeper', float(a.min()) <= -6.5, f'{a.min():.2f}')
    check('peaks below 90 m', float(a.max()) < 90, f'{a.max():.1f}')
    pos = a[a > 0]
    check('dry land above 0.15 m', float(pos.min()) >= 0.15, f'{pos.min():.2f}')


if __name__ == '__main__':
    grid(); projection(); tile_crop(); catalog(); osm_data(); dem(); heights()
    print()
    if fails:
        print(f'SELFCHECK FAILED: {len(fails)} ->', ', '.join(fails))
        sys.exit(1)
    print('SELFCHECK ALL GREEN')
