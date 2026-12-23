"""Merge the fresh town extract with the extended tile fetch into one dataset.

Output: data/osm_merged.json.gz
  {"elements": [...]}  - Overpass-style elements, ways with inline geometry
                         (`geometry` list of {lat,lon}) or node refs resolved
                         against the node table, relations with member geometry.
The town file (osm.json.gz, 2026-12-22) wins over the extended tiles on id clash.
"""
import gzip, json, glob, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def load(path):
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        return json.load(f)['elements']


def main():
    files = sorted(glob.glob(os.path.join(ROOT, 'osm', 'tile_*.json.gz'))
                   or glob.glob(os.path.join(ROOT, 'osm', 'tile_*.json')))
    town = os.path.join(ROOT, 'osm.json.gz')
    missing = [f for f in files if os.path.getsize(f) < 100]
    if missing:
        print('refusing: empty tiles', missing); sys.exit(1)

    by_id = {}
    n_nodes = 0
    for path in files:
        op = gzip.open if path.endswith('.gz') else open
        with op(path, 'rt', encoding='utf-8') as f:
            els = json.load(f)['elements']
        for e in els:
            key = (e['type'], e['id'])
            if e['type'] == 'node':
                n_nodes += 1
            by_id[key] = e          # tiles: first wins is fine, ids unique

    # town file on top (fresher); optional -- merged output already exists
    els_t = load(town) if os.path.exists(town) else []
    for e in els_t:
        by_id[(e['type'], e['id'])] = e

    # the town extract's node query had no bbox: drop everything abroad
    import geo
    lo_lat, hi_lat = geo.MAP_W_LAT - 500 / geo.KY, geo.MAP_N_LAT + 500 / geo.KY
    lo_lon, hi_lon = geo.MAP_W_LON - 500 / geo.KX, geo.MAP_E_LON + 500 / geo.KX
    dropped = 0
    for key in [k for k, e in by_id.items() if e['type'] == 'node']:
        e = by_id[key]
        if not (lo_lat <= e['lat'] <= hi_lat and lo_lon <= e['lon'] <= hi_lon):
            del by_id[key]
            dropped += 1
    print(f'dropped {dropped} foreign nodes')

    # resolve node refs for ways/relations that carry `nodes` (town file style)
    nodes = {e['id']: (e['lon'], e['lat']) for e in by_id.values()
             if e['type'] == 'node'}
    # pass 1: resolve every way's geometry from its node refs
    for e in by_id.values():
        if e['type'] in ('way', 'relation') and 'geometry' not in e and 'nodes' in e:
            pts = [nodes[n] for n in e['nodes'] if n in nodes]
            if e['type'] == 'way' and len(pts) >= 2:
                e['geometry'] = [{'lon': p[0], 'lat': p[1]} for p in pts]
            e.pop('nodes', None)

    # pass 2: copy member geometry into relations (ways are all resolved now)
    for e in by_id.values():
        if e['type'] == 'relation' and 'members' in e:
            for m in e['members']:
                if m.get('type') == 'way' and 'geometry' not in m and 'ref' in m:
                    w = by_id.get(('way', m['ref']))
                    if w and 'geometry' in w:
                        m['geometry'] = w['geometry']

    out = list(by_id.values())

    os.makedirs(os.path.join(ROOT, 'data'), exist_ok=True)
    dst = os.path.join(ROOT, 'data', 'osm_merged.json.gz')
    with gzip.open(dst, 'wt', encoding='utf-8') as f:
        json.dump({'elements': out}, f, ensure_ascii=False)
    n_w = sum(1 for e in out if e['type'] == 'way')
    n_r = sum(1 for e in out if e['type'] == 'relation')
    print(f'merged: {len(out)} elements ({n_w} ways, {n_r} rel, {len(nodes)} nodes)'
          f' from {len(files)} tiles + town -> {dst} '
          f'({os.path.getsize(dst)//1024} KB)')


if __name__ == '__main__':
    main()
