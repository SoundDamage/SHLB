import json, collections
d=json.load(open('osm.json'))
els=d['elements']
c=collections.Counter(e['type'] for e in els); print(c)
nodes={e['id']:(e['lat'],e['lon']) for e in els if e['type']=='node'}
bb=(59.925,30.985,59.970,31.075)
def inside(w):
    ns=[nodes[n] for n in w.get('nodes',[]) if n in nodes]
    if not ns: return False
    la=sum(a for a,b in ns)/len(ns); lo=sum(b for a,b in ns)/len(ns)
    return bb[0]<=la<=bb[2] and bb[1]<=lo<=bb[3]
ways=[e for e in els if e['type']=='way' and inside(e)]
print('ways in bbox',len(ways))
b=[w for w in ways if 'building' in w.get('tags',{})]
print('buildings',len(b), collections.Counter(w['tags']['building'] for w in b).most_common(40))
print('levels',collections.Counter(w['tags'].get('building:levels') for w in b).most_common(20))
h=[w for w in ways if 'highway' in w.get('tags',{})]
print('highways',len(h), collections.Counter(w['tags']['highway'] for w in h).most_common(30))
print('surface',collections.Counter(w['tags'].get('surface') for w in h).most_common(15))
for k in ['landuse','natural','leisure','waterway','barrier','man_made','amenity','historic','railway','power','bridge']:
    print(k,collections.Counter(w['tags'][k] for w in ways if k in w.get('tags',{})).most_common(25))
print('--- node tags')
for k in ['natural','highway','barrier','power','amenity','shop','historic','man_made']:
    print(k,collections.Counter(e['tags'][k] for e in els if e['type']=='node' and k in e.get('tags',{}) and bb[0]<=e['lat']<=bb[2] and bb[1]<=e['lon']<=bb[3]).most_common(15))
print('--- named buildings')
for w in b:
    n=w['tags'].get('name')
    if n: print(w['id'],n,{k:v for k,v in w['tags'].items() if k in('building','building:levels','amenity','shop','historic','height')})
