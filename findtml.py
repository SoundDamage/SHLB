import requests, json, os, re, sys, time
repos=["willy92wins/DayZ_Baltic_12km","kerkkoh/nyheim","nutday5/avebury-project","zen0bit/DayZmap-Template","DeGrinch/DayZ_Modding_Project","PackJC/DayZ-Terrain-Config-Files","miguelgargallo/DayZ-Map-Files","dayzdeadhead/Dayz-Terrain","miguelgargallo/Mapear-DayZ-L3DT-TerrainBuilder","bzed/naves","SmokeyMJJ/bldr-p3d-Offsets","nutday5/mpbuild-dg","ProjectLemons/Zagoria","Treee/DayZDocs","DevilinJake/dayz-wrp-reader","jmhobbs/dayz-terrain-map","Adanteh/arma_terrain_utils","ghosthex-dev/dayz-studio","e-Eliana/DZE-VPP-Workbench","willy92wins/DayZ-Modding-Knowledge-Pack","Smith2912/dayz-rust-server","LinklpxGerx/DZ-P3d","WoozyMasta/tv4p-road-tool"]
for r in repos:
    try:
        i=requests.get(f'https://api.github.com/repos/{r}',timeout=20).json(); b=i.get('default_branch')
        t=requests.get(f'https://api.github.com/repos/{r}/git/trees/{b}?recursive=1',timeout=40).json()
        fs=[x for x in t.get('tree',[]) if x['type']=='blob']
        tm=[x for x in fs if x['path'].lower().endswith('.tml')]
        print('==',r,b,'lic',(i.get('license') or {}).get('spdx_id'),'files',len(fs),'tml',len(tm),'trunc',t.get('truncated'))
        for x in fs:
            p=x['path'].lower()
            if any(k in p for k in ['bbox','bound','dimension','offset','catalog','model_size','sizes','objects.json','heightmap']) and x['size']>200: print('    ',x['path'],x['size'])
        json.dump([x['path'] for x in fs],open('tmlsrc/'+r.replace('/','__')+'.json','w'))
        n=0
        for x in tm:
            u=f'https://raw.githubusercontent.com/{r}/{b}/'+requests.utils.quote(x['path'])
            d=requests.get(u,timeout=30).content
            fn='tmlsrc/'+r.replace('/','__')+'__'+x['path'].replace('/','__'); open(fn,'wb').write(d)
            s=d.decode('latin1'); m=len(re.findall(r'<Template>',s)); g=m-len(re.findall(r'BoundingMin X="999',s)); n+=g
        print('   measured templates',n)
    except Exception as e: print('ERR',r,repr(e)[:200])
    time.sleep(0.5)
