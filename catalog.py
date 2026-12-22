import glob,os,json,re
import xml.etree.ElementTree as ET
def norm(f):
    f=f.lower().replace('/','\\').strip()
    return f[3:] if f.startswith('p:\\') else f
def load(paths):
    cat={}
    for f in paths:
        s=open(f,encoding='latin1').read()
        try: r=ET.fromstring(s.encode('latin1') if not s.startswith('<?xml') else s)
        except Exception as e:
            # regex fallback
            r=None
        items=[]
        if r is not None:
            for t in r.iter('Template'):
                bm=t.find('BoundingMin'); bx=t.find('BoundingMax')
                if bm is None: continue
                items.append((t.findtext('File'),t.findtext('Name'),[float(bm.attrib[k]) for k in 'XYZ'],[float(bx.attrib[k]) for k in 'XYZ'],float(t.findtext('Height') or 0),t.findtext('AutoCenter')))
        else:
            for m in re.finditer(r'<Template>(.*?)</Template>',s,re.S):
                b=m.group(1)
                g=lambda k: re.search(r'<%s>(.*?)</%s>'%(k,k),b)
                q=lambda k: re.search(r'<%s X="([^"]*)" Y="([^"]*)" Z="([^"]*)"'%k,b)
                try: items.append((g('File').group(1),g('Name').group(1),[float(x) for x in q('BoundingMin').groups()],[float(x) for x in q('BoundingMax').groups()],float(g('Height').group(1)),g('AutoCenter').group(1)))
                except Exception: pass
        for file,name,mn,mx,h,ac in items:
            if mn[0]>900 or file is None: continue
            cat.setdefault(norm(file),[]).append(dict(name=name,min=mn,max=mx,h=h,ac=ac,src=os.path.basename(f)))
    return cat
T=load(glob.glob('tmlsrc/Treee__*.tml')); N=load(glob.glob('tmlsrc/kerkkoh__*.tml'))
B=load(glob.glob('tmlsrc/nutday5__*.tml'))
ref={v['file']:v for v in json.load(open('tml.json')).values() if v['bmin'][0]<900}
print('Treee',len(T),'nyheim',len(N),'bohemia',len(ref))
def cmp(A,Bd,na):
    n=0; bad=[]
    for k,v in Bd.items():
        if k not in A: continue
        a=A[k][0]; mn=v['bmin'] if 'bmin' in v else v['min']; mx=v['bmax'] if 'bmax' in v else v['max']
        d=max([abs(a['min'][i]-mn[i]) for i in range(3)]+[abs(a['max'][i]-mx[i]) for i in range(3)])
        n+=1
        if d>0.05: bad.append((round(d,2),k))
    bad.sort(reverse=True); print(na,'common',n,'diff>5cm',len(bad),bad[:25])
cmp(T,ref,'Treee vs Bohemia'); cmp(N,ref,'nyheim vs Bohemia'); cmp(T,{k:v[0] for k,v in N.items()},'Treee vs nyheim')
print([ (k,v[0]) for k,v in list(T.items())[:3]])
json.dump(dict(T=T,N=N,B=B,ref=ref),open('catalog_raw.json','w'))
