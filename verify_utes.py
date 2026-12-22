import json,math,numpy as np,collections
from wrpread import read
w=read('ref/DayZ-Samples/Test_Terrain/world/utes.wrp')
C=json.load(open('catalog.json'))
objs=w['objs'][:-1]; el=w['el'].astype(float); n=el.shape[0]; cs=5120/n
def ground(x,z):
    i=x/cs; j=z/cs; a=min(int(i),n-2); b=min(int(j),n-2); u=i-a; v=j-b
    h00=el[b,a];h10=el[b,a+1];h01=el[b+1,a];h11=el[b+1,a+1]
    return h00+(h10-h00)*u+(h01-h00)*v if u+v<=1 else h11+(h01-h11)*(1-u)+(h10-h11)*(1-v)
off=collections.defaultdict(list); tilt=collections.defaultdict(list); scale=collections.defaultdict(list)
for m,i,nm in objs:
    k=nm.lower(); off[k].append(m[10]-ground(m[9],m[11])); tilt[k].append(m[4]); scale[k].append(math.sqrt(m[0]**2+m[1]**2+m[2]**2))
for k,v in sorted(off.items()):
    c=C.get(k)
    print(f"{k.replace('dz','',1)[1:]:58s} n{len(v):5d} med {np.median(v):7.3f} p10 {np.percentile(v,10):7.3f} p90 {np.percentile(v,90):7.3f} cy {c['c'][1] if c else None} up {np.mean(tilt[k]):.3f} sc {min(scale[k]):.2f}-{max(scale[k]):.2f}")
