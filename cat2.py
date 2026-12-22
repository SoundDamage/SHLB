import json
r=json.load(open('catalog_raw.json')); T,N,B,ref=r['T'],r['N'],r['B'],r['ref']
# dims compare Treee vs nyheim
bad=0;n=0;ex=[]
for k,v in N.items():
    if k in T:
        a=T[k][0];b=v[0]
        da=[a['max'][i]-a['min'][i] for i in range(3)]; db=[b['max'][i]-b['min'][i] for i in range(3)]
        d=max(abs(da[i]-db[i]) for i in range(3)); n+=1
        if d>0.1: bad+=1; ex.append((round(d,2),k,[round(x,1) for x in da],[round(x,1) for x in db]))
print('dims common',n,'bad',bad); ex.sort(reverse=True); print(ex[:12])
# final catalog
C={}
for k,v in N.items(): C[k]=dict(min=v[0]['min'],max=v[0]['max'],src='nyheim',ctr=True)
for k,v in ref.items(): C[k]=dict(min=v['bmin'],max=v['bmax'],src='bohemia',ctr=True)
for k,v in T.items():
    if k not in C and k.startswith('dz\\'): 
        C[k]=dict(min=v[0]['min'],max=v[0]['max'],src='treee',ctr=False)
for k,v in C.items():
    v['dim']=[round(v['max'][i]-v['min'][i],3) for i in range(3)]; v['c']=[round((v['max'][i]+v['min'][i])/2,3) for i in range(3)]
print('catalog',len(C),'with center',sum(v['ctr'] for v in C.values()))
json.dump(C,open('catalog.json','w'))
import collections
d=collections.defaultdict(list)
for k,v in C.items(): d['\\'.join(k.split('\\')[:-1])].append((k.split('\\')[-1][:-4],v['dim'],v['c'][1],v['ctr']))
for f in sorted(d):
    if any(s in f for s in ['residential\\houses','houseblocks','tenements','offices','schools','medical','police','firedep','stores','slums']) and 'furniture' not in f and 'sakhal' not in f and 'proxy' not in f:
        print('##',f)
        print('  '+'; '.join(f"{a} {b[0]:.0f}x{b[2]:.0f} h{b[1]:.0f} c{c:.1f}{'' if t else '?'}" for a,b,c,t in sorted(d[f])))
