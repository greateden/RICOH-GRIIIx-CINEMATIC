"""System libtiff and FFmpeg tests, on our synthetic files only."""
import argparse
import ctypes as ct
from ctypes.util import find_library
import json
from pathlib import Path
import platform
import subprocess as sp
import numpy as np
from .bayer import chart, regrid, crop
from .reader import check_sequence, require, sample_manifest


def tiff_library():
    # On a dual Homebrew installation find_library can return the Intel copy.
    native = Path('/opt/homebrew/opt/libtiff/lib/libtiff.dylib')
    if platform.system() == 'Darwin' and platform.machine() == 'arm64' and native.is_file():
        return str(native)
    return find_library('tiff')


def check(folder):
    folder=Path(folder).resolve()
    require(folder.is_dir(),'Expected a local sample directory')
    manifest=Path(__file__).resolve().parents[1]/'evidence'/'dng-tests.json'
    clips=json.loads(manifest.read_text(encoding='utf-8'))['clips']
    for item in sample_manifest(clips):
        check_sequence(folder,item)
    library=tiff_library()
    require(library,'System libtiff not found')
    lib=ct.CDLL(library)
    for key,args,result in [('TIFFOpen',[ct.c_char_p,ct.c_char_p],ct.c_void_p),
            ('TIFFReadEncodedStrip',[ct.c_void_p,ct.c_uint32,ct.c_void_p,ct.c_ssize_t],ct.c_ssize_t),
            ('TIFFClose',[ct.c_void_p],None)]:
        func=getattr(lib,key);func.argtypes=args;func.restype=result
    results=[]
    for w,h in [(1200,800),(1080,1080),(1920,1080)]:
        path=Path(folder)/f'SYNTHETIC_{w}x{h}_24p'
        info=json.loads(sp.check_output(['ffprobe','-loglevel','error','-protocol_whitelist','file',
            '-f','image2','-framerate','24',
            '-i',str(path/'CFA_%04d.dng'),'-count_frames','-select_streams','v','-show_entries',
            'stream=width,height,pix_fmt,r_frame_rate,nb_read_frames','-of','json']))['streams'][0]
        require((info['width'],info['height'],info['nb_read_frames'],info['pix_fmt'])==
                (w,h,'24','bayer_rggb16le'),'Stream properties')
        n=w*h*3//2
        buf=ct.create_string_buffer(n)
        for k in range(24):
            file=path/f'CFA_{k:04d}.dng'
            tif=lib.TIFFOpen(bytes(file),b'rc')
            require(tif,'libtiff open failed')
            try: require(lib.TIFFReadEncodedStrip(tif,0,buf,n)==n,'Incomplete strip')
            finally:lib.TIFFClose(tif)
            # Read two 12-bit samples at a time, not using the bit-array unpacker.
            a,b,c=np.frombuffer(buf,dtype='u1').reshape(-1,3).T.astype('u2')
            f=np.empty(w*h,'u2')
            f[::2]=(a<<4)|(b>>4)
            f[1::2]=((b&15)<<8)|c
            src=chart(2000,800 if w==1200 else 1126,k)
            expected=regrid(src) if w==1200 else crop(src,w,h)
            require(np.array_equal(f.reshape(h,w),expected),'libtiff sample mismatch')
            if k==0:
                raw=sp.check_output(['ffmpeg','-nostdin','-loglevel','error','-protocol_whitelist','file',
                    '-f','image2','-i',str(file),
                    '-pix_fmt','bayer_rggb16le','-f','rawvideo','-'])
                expanded=np.frombuffer(raw,'<u2').astype('i4')>>4
                info['ffmpeg_first_frame_shift4_max_abs_code_difference']=int(abs(expanded-f).max())
        info['libtiff_samples_checked']=w*h*24
        info['libtiff_mismatches']=0
        results.append(info)
    return results


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder')
    print(json.dumps(check(p.parse_args().folder),indent=2))
