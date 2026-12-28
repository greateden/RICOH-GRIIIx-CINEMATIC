"""Pack synthetic Bayer samples into DNGs and check their values and CFA phase."""
from pathlib import Path
import argparse
import ctypes as ct
import ctypes.util
import hashlib
import json
from struct import pack
import numpy as np
from .reader import require

DIMS=[(1200,800),(1080,1080),(1500,1500),(2000,2000),(1920,1080)]


def packed(a,bits):
    # TIFF FillOrder=1: for non-byte-aligned data MSB first, row restarted.
    h,w=a.shape
    require(bits in (10,12,14,16) and min(h,w)>0 and (bits!=12 or w%2==0),'Bad packing geometry')
    require(a.dtype==np.uint16 and 0<=int(a.max())<1<<bits,'Invalid code value')
    if bits==16:return a.astype('<u2',copy=False).tobytes()
    if bits==12:
        pairs=a.reshape(h,w//2,2)
        p,q=pairs[:,:,0],pairs[:,:,1]
        z=np.empty((h,w//2,3),'u1')
        z[:,:,0]=p>>4
        z[:,:,1]=((p&15)<<4)|(q>>8)
        z[:,:,2]=q&255
        return z.tobytes()
    require(bits in (10,14),'Unsupported depth')
    v=np.unpackbits(a.astype('>u2').view('u1'),axis=1).reshape(h,w,16)[:,:,-bits:]
    return np.packbits(v.reshape(h,w*bits),axis=1).tobytes()


def unpacked(buf,w,h,bits):
    require(bits in (10,12,14,16) and min(h,w)>0 and
            memoryview(buf).nbytes==((w*bits+7)//8)*h,'Incorrect strip length')
    if bits==16:return np.frombuffer(buf,'<u2').reshape(h,w)
    # Independent general reader. Handles partial bytes, including 1500x10.
    src=np.frombuffer(buf,'u1').reshape(h,-1)
    v=np.unpackbits(src,axis=1,count=w*bits).reshape(h,w,bits)
    return np.packbits(np.pad(v,((0,0),(0,0),(16-bits,0))),axis=2).view('>u2').reshape(h,w)


def dng(a,bits=12):
    """One uncompressed, single-strip synthetic RGGB DNG. Test camera
    approximation with XYZ -> linear sRGB coefficients, D65 and neutral WB.
    24 fps sequence metadata, no audio, no Ricoh sensor calibration.
    """
    h,w=a.shape
    pixels=packed(a,bits)
    entries={}
    def add(tag,kind,*nums):
        if kind in (1,2):
            buf=nums[0]; count=len(buf)
        else:
            count=len(nums)
            code={3:'H',4:'I',5:'II',10:'ii'}[kind]
            buf=b''.join(pack('<'+code,*x) if isinstance(x,tuple) else pack('<'+code,x) for x in nums)
        entries[tag]=(kind,count,buf)
    add(254,4,0)
    add(256,4,w);add(257,4,h)
    add(258,3,bits);add(259,3,1);add(262,3,32803)
    add(270,2,b'SYNTHETIC Bayer test. Not a camera capture.\x00')
    add(271,2,b'Synthetic\x00');add(272,2,b'CFA test 24p\x00')
    add(273,4,0);add(274,3,1);add(277,3,1);add(278,4,h);add(279,4,len(pixels))
    add(284,3,1);add(33421,3,2,2);add(33422,1,bytes([0,1,1,2]))
    add(50706,1,bytes([1,4,0,0]));add(50707,1,bytes([1,3,0,0]))
    add(50708,2,b'Synthetic CFA test 24p\x00');add(50710,1,bytes([0,1,2]));add(50711,3,1)
    add(50714,3,0);add(50717,4,(1<<bits)-1)
    add(50718,5,(1,1),(1,1));add(50719,4,0,0);add(50720,4,w,h)
    add(50721,10,*[(i,10000) for i in (32405,-15371,-4985,-9693,18760,415,556,-2040,10572)])
    add(50728,5,(1,1),(1,1),(1,1));add(50778,3,21)
    add(50829,4,0,0,h,w);add(51044,10,(24,1))
    head=b'II'+pack('<HIH',42,8,len(entries))
    start=len(head)+12*len(entries)+4
    def serialise(offset):
        extra=bytearray();table=bytearray()
        for tag,(kind,count,val) in sorted(entries.items()):
            if tag==273:val=pack('<I',offset)
            if len(val)>4:
                address=start+len(extra)
                extra.extend(val)
                if len(extra)%2:extra.append(0)
                val=pack('<I',address)
            table.extend(pack('<HHI4s',tag,kind,count,val))
        return head+table+bytes(4)+extra
    hdr=serialise(0)
    return serialise(len(hdr))+pixels


def libraw_validator():
    name=ctypes.util.find_library('raw') or ctypes.util.find_library('raw_r')
    require(name,'LibRaw unavailable')
    lib=ct.CDLL(name)
    c=ct.c_void_p
    for key,args,result in [('init',[ct.c_uint],c),('open_buffer',[c,c,ct.c_size_t],ct.c_int),
            ('unpack',[c],ct.c_int),('get_raw_width',[c],ct.c_int),('get_raw_height',[c],ct.c_int),
            ('close',[c],None),('version',[],ct.c_char_p)]:
        f=getattr(lib,'libraw_'+key);f.argtypes=args;f.restype=result
    def check(buf,w,h):
        ctx=lib.libraw_init(0)
        require(ctx,'LibRaw init')
        try:
            rc=lib.libraw_open_buffer(ctx,buf,len(buf))
            require(rc==0,'LibRaw open code '+str(rc))
            rc=lib.libraw_unpack(ctx)
            require(rc==0,'LibRaw unpack code '+str(rc))
            require((lib.libraw_get_raw_width(ctx),lib.libraw_get_raw_height(ctx))==(w,h),'LibRaw shape')
        finally:
            lib.libraw_close(ctx)
    return check,lib.libraw_version().decode()


def chart(w,h,n=0):
    """Mathematical moving test chart, RGGB, 12-bit. Not a photograph."""
    y,x=np.ogrid[:h,:w]
    grey=((x//2*2)*3280//w+200).astype('i4')
    bands=np.array([[3300,600,410],[390,2600,990],[350,600,3090],[3500,2280,440],
                    [680,2850,3300],[3100,700,2750],[2200,2200,2200],[180,180,180]],'i4')
    planes=(y&1)+(x&1)
    sig=np.where(y<h//3,bands[(x*8//w),planes],grey)
    sig=np.where(y>h*3//4,300+3100*((x//(2+((x*6//w)*2))+y//8)&1),sig)
    cx=w*(n+3)//30
    sig=np.where((x-cx)**2+(y-h//2)**2<(h//9)**2,3900-1600*planes,sig)
    return sig.astype('u2')


def regrid(a,filtering=False):
    """2000 -> 1200 columns. Always preserve each of four Bayer phases.
    Default selects original samples. Optional plane-area filtering creates
    a derived mosaic. This is not a 1:1 readout or a claim of open gate.
    """
    h,w=a.shape
    require((w,h)==(2000,800),'Map 4 active dimensions')
    if not filtering:
        idx=(10*np.arange(200)[:,None]+[0,1,4,5,8,9]).ravel()
        require(np.array_equal(idx%2,np.arange(1200)%2),'Bayer parity')
        return np.ascontiguousarray(a[:,idx])
    out=np.empty((800,1200),'u2')
    for x in range(2):
        c=a[:,x::2].reshape(h,-1,5).astype('u4')
        l,b,m,d,r=c.transpose(2,0,1)
        f=np.stack([3*l+2*b,b+3*m+d,2*d+3*r],axis=2)
        out[:,x::2]=((f+2)//5).reshape(h,-1)
    return out


def crop_origin(sx,sy,w,h):
    require(sx>=w>0 and sy>=h>0 and not(w%2 or h%2),'Bad crop')
    return (sx-w)//2&~1, (sy-h)//2&~1


def crop(a,w,h):
    x,y=crop_origin(a.shape[1],a.shape[0],w,h)
    return np.ascontiguousarray(a[y:y+h,x:x+w])


def test(libraw=False,folder=None):
    validate,version=libraw_validator() if libraw else (None,None)
    rng=np.random.default_rng(171121)
    cases=[]
    # Exercise all four CFA phases on each of the two algorithms.
    pattern=np.tile(np.array([[109,801],[1014,3033]],'u2'),(400,1000))
    for filtered in [False,True]:
        require(np.array_equal(regrid(pattern,filtered),pattern[:,:1200]),'Colour phase leak')
    bad=int(np.count_nonzero(pattern[:,np.arange(1200)*5//3]!=pattern[:,:1200]))
    require(bad>0,'Negative control')
    if folder:Path(folder).mkdir(exist_ok=False)
    for w,h in DIMS:
        for bits in (10,12,14,16):
            a=rng.integers(0,1<<bits,(h,w),dtype='u2')
            buf=dng(a,bits)
            n=((w*bits+7)//8)*h
            require(np.array_equal(unpacked(buf[-n:],w,h,bits),a),'Packing mismatch')
            if validate:validate(buf,w,h)
            cases.append(dict(size=[w,h],bits=bits,frame_bytes=len(buf),payload_bytes=n,
                             MBps_24=round(len(buf)*24/1e6,6),exact_round_trip=True))
    clips=[]
    for w,h in [(1200,800),(1080,1080),(1920,1080)]:
        hh=800 if w==1200 else 1126
        if folder:
            sub=Path(folder)/f'SYNTHETIC_{w}x{h}_24p'
            sub.mkdir()
        hsh=hashlib.sha256()
        total=0
        for i in range(24):
            src=chart(2000,hh,i)
            dest=regrid(src) if w==1200 else crop(src,w,h)
            buf=dng(dest)
            if validate:validate(buf,w,h)
            if folder:
                with (sub/f'CFA_{i:04d}.dng').open('xb') as f:
                    f.write(buf)
            hsh.update(buf);total+=len(buf)
        clips.append(dict(size=[w,h],frames=24,sha256=hsh.hexdigest(),bytes=total))
    return dict(synthetic_only=True,reader=version,roundtrips=cases,clips=clips,
                cfa_bad_positions_naive=bad,cfa_bad_positions_tested=0)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--libraw',action='store_true')
    ap.add_argument('--clips',help='Optional NEW folder for three sequences (about 152 MB)')
    args=ap.parse_args()
    print(json.dumps(test(args.libraw,args.clips),indent=2))
