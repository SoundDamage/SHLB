import re, json, math, numpy as np
import xml.etree.ElementTree as ET
from wrpread import read
w=read('ref/DayZ-Samples/Test_Terrain/world/utes.wrp')
objs=w['objs'][:-1]
el=w['el']; n=el.shape[0]; cs=5120/n
def ground(x,z):
    i=x/cs; j=z/cs; a=int(i); b=int(j); fx=i-a; fz=j-b
    a=min(a,n-2); b=min(b,n-2)
    return (el[b,a]*(1-fx)+el[b,a+1]*fx)*(1-fz)+(el[b+1,a]*(1-fx)+el[b+1,a+1]*fx)*fz
r=ET.parse('ref/DayZ-Samples/Test_Terrain/ce/mapgrouppos.xml').getroot()
P=np.array([[o[0][9],o[0][10],o[0][11]] for o in objs])
rows=[]
for g in r.iter('group'):
    x,y,z=map(float,g.attrib['pos'].split())
    d=np.hypot(P[:,0]-x,P[:,2]-z); i=int(d.argmin())
    o=objs[i]; m=o[0]
    # yaw from dir vector (row 3: m[6..8])
    yaw=math.degrees(math.atan2(m[6],m[8]))%360
    rows.append((g.attrib['name'],o[2].split('\\')[-1],round(float(d[i]),3),round(y-m[10],3),round(m[10]-ground(m[9],m[11]),3),g.attrib.get('a'),g.attrib.get('rpy'),round(yaw,2)))
seen=set()
for q in rows:
    if q[0] in seen: continue
    seen.add(q[0]); print(q)
