"""IIIx slot selection with a SYNTHETIC sensor and external Python DNG writer.
No device access. The assumed TIFF packing, crop and memory ownership are hypotheses.
This is neither a timing emulator nor a camera-side recorder.
"""
import argparse
from pathlib import Path
import json
import hashlib
import numpy as np
from .bayer import chart,crop,packed,regrid,dng
from .liveview import map_trial,scan
from .imaging import View
from .reader import require,inspect,GR3X


def decode_msb(buf,w,h):
    pairs=np.frombuffer(buf,dtype='u1').reshape(h,w//2,3).astype('u2')
    a,b,c=pairs.transpose(2,0,1)
    out=np.empty((h,w),dtype='u2')
    out[:,::2]=(a<<4)|(b>>4)
    out[:,1::2]=((b&15)<<8)|c
    return out


def run(path,folder=None):
    u=View(inspect(path,GR3X)[0],'IIIx')
    maps=map_trial(u)['rows']
    reference=json.loads((Path(__file__).resolve().parents[1] / 'evidence' / 'dng-tests.json').read_text())
    experiments=[]
    if folder:Path(folder).mkdir(exist_ok=False)
    for m,w,h in [(4,1200,800),(3,1080,1080),(3,1920,1080)]:
        rec=maps[m]
        aw,ah=rec['active_fields']
        sw,sh=rec['bayer_fields']
        x,y=rec['origin_fields'] # assumed active origin for the synthetic source
        require(x%2==y%2==0 and x+aw<=sw and y+ah<=sh,'Synthetic placement')
        buf=[None]*4
        out=hashlib.sha256()
        cursor=3
        slots=[]
        if folder:
            sub=Path(folder)/f'SYNTHETIC_{w}x{h}_24p'
            sub.mkdir()
        for i in range(24):
            mask=sum(1<<k for k in range(4) if buf[k] is None)
            cursor=scan(u,cursor,mask)
            require(cursor==i%4,'Ring order')
            slots.append(cursor)
            # The following operations are all host-side. No transfer timing.
            a=np.full((sh,sw),0xfff,dtype='u2')
            a[y:y+ah,x:x+aw]=chart(aw,ah,i)
            buf[cursor]=packed(a,12)
            require(len(buf[cursor])==rec['pitch']*sh,'Stride')
            frame=decode_msb(buf[cursor],sw,sh)[y:y+ah,x:x+aw]
            buf[cursor]=None
            dest=regrid(frame) if m==4 else crop(frame,w,h)
            require(not np.any(dest==0xfff),'Synthetic margin leaked')
            file=dng(dest)
            if folder:(sub/f'CFA_{i:04d}.dng').write_bytes(file)
            out.update(file)
        match=next(d for d in reference['clips'] if d['size']==[w,h])
        require(out.hexdigest()==match['sha256'],'Mismatch with independently generated clip')
        experiments.append(dict(map=m,source_fields=[sw,sh],synthetic_origin=[x,y],
               destination=[w,h],slots=slots,frames=24,reference_match=True,sha256=out.hexdigest()))
    return dict(sensor='synthetic',firmware_code='map initialization, pitch, slot selection',
                host_code='buffer fabrication, TIFF 12-bit packing, crop, DNG sequence',
                real_time=False,tests=experiments)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('iii')
    p.add_argument('--folder',help='NEW optional output directory for synthetic DNG clips')
    opts=p.parse_args()
    print(json.dumps(run(opts.iii,opts.folder),indent=2))
