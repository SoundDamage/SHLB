import json,math,numpy as np,re
from wrpread import read
w=read('ref/DayZ-Samples/Test_Terrain/world/utes.wrp')
C=json.load(open('catalog.json'))
objs=[o for o in w['objs'][:-1] if '\\roads\\parts\\' in o[2].lower()]
def geom(name):
    m=re.match(r'.*\\([a-z0-9]+)_(\d+)(?: (\d+))?(konec)?\.p3d',name)
    if not m: return None
    a=int(m.group(2)); r=m.group(3)
    if r is None:
        L={6:6.25,12:12.5,25:25.0}[a]; return (0,L,0.0)
    ang={0:0.5,1:1,7:7.5,10:10,15:15,22:22.5,30:30,60:60}[a]; R=int(r); t=math.radians(ang)
    return (R*(1-math.cos(t)),R*math.sin(t),ang)
el=w['el'].astype(float); n=el.shape[0]; cs=5120/n
def ground(x,z):
    i=x/cs; j=z/cs; a=min(int(i),n-2); b=min(int(j),n-2); u=i-a; v=j-b
    h00=el[b,a];h10=el[b,a+1];h01=el[b+1,a];h11=el[b+1,a+1]
    return h00+(h10-h00)*u+(h01-h00)*v if u+v<=1 else h11+(h01-h11)*(1-u)+(h10-h11)*(1-v)
for hyp in ('center','origin'):
    ends=[];ys=[]
    for k,(m,i,nm) in enumerate(objs):
        g=geom(nm.lower())
        if g is None: continue
        c=C[nm.lower()]['c']
        x,y,z=m[9],m[10],m[11]
        ax=(m[0],m[2]); az=(m[6],m[8])  # images of model x and z axes
        def P(px,pz):
            if hyp=='center': px-=c[0]; pz-=c[2]
            return (x+ax[0]*px+az[0]*pz, z+ax[1]*px+az[1]*pz)
        s=P(0,0); e=P(g[0],g[1])
        ends.append((k,s)); ends.append((k,e))
        ys.append(y-ground(*s))
    E=np.array([e[1] for e in ends]); K=np.array([e[0] for e in ends])
    d=np.hypot(E[:,None,0]-E[None,:,0],E[:,None,1]-E[None,:,1]); d[K[:,None]==K[None,:]]=1e9
    mn=d.min(1); print(hyp,'ends',len(E),'median gap',round(float(np.median(mn)),4),'p75',round(float(np.percentile(mn,75)),3),'share<5cm',round(float((mn<0.05).mean()),3),'y-ground(start) med/p10/p90',[round(float(np.percentile(ys,q)),3) for q in(50,10,90)])
