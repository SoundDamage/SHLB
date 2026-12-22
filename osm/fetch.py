import requests,time,math,sys,os
LAT0,LON0=59.9375,31.03; H=7680+150
kx=111320*math.cos(math.radians(LAT0)); ky=111400
S=LAT0-H/ky; N=LAT0+H/ky; W=LON0-H/kx; E=LON0+H/kx
print(S,W,N,E)
n=3
for r in range(n):
    for c in range(n):
        f=f'q_{r}_{c}.json'
        if os.path.exists(f) and os.path.getsize(f)>1000: continue
        b=f"{S+(N-S)*r/n:.6f},{W+(E-W)*c/n:.6f},{S+(N-S)*(r+1)/n:.6f},{W+(E-W)*(c+1)/n:.6f}"
        q=f"""[out:json][timeout:170][maxsize:1000000000][bbox:{b}];
(way[building];way[highway];way[railway];way[waterway];way[natural];way[landuse];way[leisure];way[barrier];way[power];way[man_made];way[amenity];way[historic];way[aeroway];way[military];way[place];
rel[type=multipolygon];rel[building];
node[place];node[natural=tree];node[power=tower];node[power=pole];node[highway=bus_stop];node[historic];node[man_made];node[amenity];node[railway];node[shop];node[tourism];);
out body geom qt;"""
        for a in range(6):
            try:
                t=time.time(); x=requests.post('https://overpass-api.de/api/interpreter',data={'data':q},headers={'User-Agent':'shlisselburg-map-builder/1.0','Accept':'*/*'},timeout=240)
                if x.status_code==200 and x.text.lstrip().startswith('{'):
                    open(f,'wb').write(x.content); print(f,len(x.content),round(time.time()-t,1),flush=True); break
                print(f,'status',x.status_code,flush=True)
            except Exception as e: print(f,'err',type(e).__name__,flush=True)
            time.sleep(15+10*a)
        time.sleep(3)
