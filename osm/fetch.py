"""Fetch extended OSM data for the whole 15.36 km map window in small tiles."""
import requests, time, math, os, json, sys

LAT0, LON0 = 59.9375, 31.03
H = 7680 + 150
kx = 111320 * math.cos(math.radians(LAT0)); ky = 111400
S, NORTH = LAT0 - H / ky, LAT0 + H / ky
W, E = LON0 - H / kx, LON0 + H / kx
GRID = int(sys.argv[1]) if len(sys.argv) > 1 else 5

TAGS = """way[building];way[highway];way[railway];way[waterway];way[natural];
way[landuse];way[leisure];way[barrier];way[power];way[man_made];way[amenity];
way[historic];way[military];way[place];
rel[type=multipolygon];
node[place];node[natural=tree];node[power=tower];node[power=pole];
node[historic];node[man_made];node[amenity];node[railway];node[shop]"""

ENDPOINTS = [
    'https://maps.mail.ru/osm/tools/overpass/api/interpreter',
    'https://overpass-api.de/api/interpreter',
    'https://overpass.private.coffee/api/interpreter',
    'https://overpass.kumi.systems/api/interpreter',
]

os.chdir(os.path.dirname(os.path.abspath(__file__)))
done = fail = 0
for r in range(GRID):
    for c in range(GRID):
        f = f'tile_{r}_{c}.json'
        if os.path.exists(f + '.gz'):
            done += 1; continue
        if os.path.exists(f):
            try:
                json.load(open(f))
                import gzip as _gz, shutil as _sh
                with _gz.open(f + '.gz', 'wb') as fo, open(f, 'rb') as fi:
                    _sh.copyfileobj(fi, fo)
                os.remove(f)
                done += 1; continue
            except Exception:
                os.remove(f)
        lat1 = S + (NORTH - S) * r / GRID; lat2 = S + (NORTH - S) * (r + 1) / GRID
        lon1 = W + (E - W) * c / GRID; lon2 = W + (E - W) * (c + 1) / GRID
        bbox = f"{lat1:.6f},{lon1:.6f},{lat2:.6f},{lon2:.6f}"
        q = f"[out:json][timeout:150][maxsize:500000000][bbox:{bbox}];({TAGS};);out body geom qt;"
        ok = False
        for a in range(12):
            ep = ENDPOINTS[a % len(ENDPOINTS)]
            try:
                t = time.time()
                x = requests.post(ep, data={'data': q},
                                  headers={'User-Agent': 'shlisselburg-map-builder/1.0',
                                           'Accept': '*/*'}, timeout=200)
                if x.status_code == 200 and x.text.lstrip().startswith('{'):
                    json.loads(x.text)          # validate
                    import gzip as _gz
                    with _gz.open(f + '.gz', 'wb') as fo:
                        fo.write(x.content)
                    print(f + '.gz', len(x.content), round(time.time() - t, 1),
                          ep.split('/')[2], flush=True)
                    ok = True; break
                print(f, 'status', x.status_code, ep.split('/')[2],
                      'retry', a, flush=True)
            except Exception as e:
                print(f, 'err', type(e).__name__, ep.split('/')[2],
                      'retry', a, flush=True)
            time.sleep(10 + 6 * a)
        if ok:
            done += 1
        else:
            fail += 1
            print(f, 'FAILED', flush=True)
        time.sleep(4)
print('ALL DONE ok=', done, 'fail=', fail, flush=True)
