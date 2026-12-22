import struct, sys, numpy as np, collections
def read(path):
    b=open(path,'rb').read()
    sig=b[:4]; print('sig',sig,'size',len(b))
    lx,ly,tx,ty=struct.unpack_from('<4I',b,4); cell,=struct.unpack_from('<f',b,20)
    print('layer grid',lx,ly,'terrain grid',tx,ty,'cell',cell)
    p=24
    el=np.frombuffer(b,'<f4',tx*ty,p).reshape(ty,tx); p+=4*tx*ty
    mi=np.frombuffer(b,'<u2',lx*ly,p).reshape(ly,lx); p+=2*lx*ly
    nm,=struct.unpack_from('<I',b,p); p+=4
    mats=[]
    for i in range(nm):
        names=[]
        while True:
            l,=struct.unpack_from('<I',b,p); p+=4
            if l==0: break
            names.append(b[p:p+l].decode('latin1')); p+=l
        mats.append(names)
    objs=[]
    while p<len(b):
        m=struct.unpack_from('<12f',b,p); p+=48
        oid,l=struct.unpack_from('<II',b,p); p+=8
        n=b[p:p+l].decode('latin1'); p+=l
        objs.append((m,oid,n))
    print('end',p,len(b))
    return dict(el=el,mi=mi,mats=mats,objs=objs,cell=cell,lx=lx,ly=ly,tx=tx,ty=ty)
if __name__=='__main__':
    w=read(sys.argv[1])
    print('elev min/max',w['el'].min(),w['el'].max())
    print('mats',len(w['mats'])); print(w['mats'][:5], w['mats'][-1])
    print('mi unique',len(np.unique(w['mi'])), w['mi'][:3,:12])
    print('objs',len(w['objs'])); 
    for o in w['objs'][:6]: print(o)
    print(w['objs'][-2:])
    c=collections.Counter(o[2].lower() for o in w['objs']); print(len(c)); print(c.most_common(60))
