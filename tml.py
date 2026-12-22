import re,glob,os,json
import xml.etree.ElementTree as ET
out={}
for f in sorted(glob.glob('ref/DayZ-Samples/Test_Terrain/source/TemplateLibs/*.tml')):
    s=open(f,encoding='latin1').read()
    r=ET.fromstring(s)
    lib=os.path.basename(f)[:-4]
    for t in r.findall('Template'):
        d={c.tag:(c.text or '') for c in t}
        bm=t.find('BoundingMin').attrib; bx=t.find('BoundingMax').attrib
        out[d['Name']]=dict(lib=lib,file=d['File'].lower(),bmin=[float(bm[k]) for k in 'XYZ'],bmax=[float(bx[k]) for k in 'XYZ'],shift=[float(d[k]) for k in('XShift','YShift','ZShift')],h=float(d['Height']),ac=d['AutoCenter'],rad=float(d['BBRadius']))
print(len(out))
good=[(k,v) for k,v in out.items() if v['bmin'][0]<900]
print('with real bbox',len(good)); print(good[:5])
json.dump(out,open('tml.json','w'))
libs={}
for k,v in out.items(): libs.setdefault(v['lib'],[]).append(v['file'])
for l in ['residential','industrial','military','specific','ruins','test']:
    print('=====',l); print('\n'.join(sorted(x.replace('dz\\structures\\','') for x in libs[l])))
