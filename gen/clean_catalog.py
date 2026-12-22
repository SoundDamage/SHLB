"""Clean the model catalog: vanilla only, sane dimensions, placement flags.

Input : catalog.json (built by cat2.py from many sources)
Output : catalog.json (overwritten; catalog_raw.json keeps the provenance)

Rules
 - only `dz\\` models (everything else belongs to mods and would not exist
   on a vanilla client under P:\\)
 - drop bounds larger than 500 m (known garbage from Treee bounds)
 - add `base` = c[1] - dim[1]/2 (model-space height of the geometry bottom
   relative to the origin) and `asm` = True when the geometry floats more
   than 1 m above the origin: those pieces are assembled at absolute heights
   (smokestack segments, crane arms, conveyor towers) and must never be
   ground-placed with the usual rule.
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
P = os.path.join(ROOT, 'catalog.json')

cat = json.load(open(P))
out = {}
drop_prefix = drop_big = asm_n = 0
for k, v in cat.items():
    if not k.startswith('dz\\'):
        drop_prefix += 1
        continue
    if max(v['dim']) > 500:
        drop_big += 1
        continue
    if v.get('ctr'):
        base = v['c'][1] - v['dim'][1] / 2
        v['base'] = round(base, 4)
        v['asm'] = base > 1.0
        asm_n += v['asm']
    else:
        v['base'] = None
        v['asm'] = False
    out[k] = v

json.dump(out, open(P, 'w'), separators=(',', ':'))
print(f'catalog: {len(cat)} -> {len(out)} '
      f'(dropped {drop_prefix} non-vanilla, {drop_big} huge garbage; '
      f'{asm_n} assembled pieces flagged)')
