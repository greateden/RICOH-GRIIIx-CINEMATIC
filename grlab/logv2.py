"""GR-Log v2, neutral controls, highlight correction off. See NOTICE."""
import math
from bisect import bisect_left
from pathlib import Path
from struct import pack
from .imaging import tone
from .reader import require, sha


def inverse(y,b):
    i=bisect_left(y,b)
    if i<=0:return 0.0
    if i>=len(y):return float(len(y)-1)
    a,c=y[i-1],y[i]
    return i-1+((b-a)/(c-a) if c>a else 0)


def sample(y,x):
    if x<=0:return y[0]
    if x>=len(y)-1:return y[-1]
    k=int(x)
    return y[k]+(y[k+1]-y[k])*(x-k)


def compose(base,c):
    return [c[-1] if b>=255*64 else c[b>>6]+int((c[1+(b>>6)]-c[b>>6])*(b&63)/64) for b in base]


def generate(u):
    base,steps=tone(u)
    require(base==sorted(base) and base[-1]==16384 and base[0]==0,'Neutral gamma')
    mid=inverse(base,.46*16384)
    scale=mid*16/.18
    lo,hi=-5.5,math.log2(4095/(.18*scale))
    curve=[]
    for k in range(256):
        x=inverse(base,k*64)*16/scale
        ev=math.log2(max(x,1e-12)/.18)
        curve.append(math.floor(16383*max(0,min(1,(ev-lo)/(hi-lo)))+.5))
    y=compose(base,curve)
    require(y==sorted(y) and 16000<=y[-1]<=16383 and 0.59<sample(y,mid)/16384<0.64,'Log response')
    meta=dict(instructions=steps,neutral_gain=0x1800,mid_index=mid,linear_scale=scale,
              design_ev=[lo,hi],mid_gray=sample(y,mid)/16384,stored_peak=curve[-1],
              effective_output_codes=len(set(y)),curve_sha256=sha(pack('<256H',*curve)))
    return curve,base,y,meta


def decoder(data,v,standard=False):
    _,base,y,meta=data
    scale=meta['linear_scale']
    i=inverse(y,v*16384)
    if standard:return sample(base,i)/16384
    x=i*16/scale
    top=255*16/scale
    if x>.6:
        x=.6+.4*math.expm1(-(min(top,x)-.6)/.4)/math.expm1(-(top-.6)/.4)
    return min(1,max(0,4.5*x if x<.018 else 1.099*x**.45-.099))


def cubes(data,out,size=33):
    """Full-range RGB after video-range expansion. Red changes fastest."""
    out=Path(out)
    out.mkdir(exist_ok=False)
    for title,standard in [('Standard',True),('Rec709-shoulder',False)]:
        name=f'GRIIIx171-Log-v2_to_{title}_{size}'
        model=[decoder(data,k/(size-1),standard) for k in range(size)]
        require(model==sorted(model) and model[0]==0 and abs(model[-1]-1)<1e-6,'LUT endpoints')
        with (out/(name+'.cube')).open('x',encoding='ascii') as f:
            f.write(f'TITLE "{name}"\n# Experimental neutral curve only. Full range RGB\nLUT_3D_SIZE {size}\n')
            f.write('DOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n')
            for b in model:
                for g in model:
                    for r in model:
                        f.write(f'{r:.8f} {g:.8f} {b:.8f}\n')
