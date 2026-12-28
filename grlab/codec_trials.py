"""Host only. Simulated source. Does not exercise any Ricoh codec or SD hardware."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory
import numpy as np
from .bayer import chart,crop
from .reader import require,inspect,GR3X
from .imaging import View
from .logv2 import generate


def encode(path,shape,fps,pix,options,frames):
    w,h=shape
    cmd=['ffmpeg','-v','error','-f','rawvideo','-s',f'{w}x{h}','-framerate',str(fps),'-pix_fmt',pix,
         '-i','-','-an',*options,'-threads','3',str(path)]
    digest=hashlib.sha256()
    with sp.Popen(cmd,stdin=sp.PIPE) as proc:
        for fr in frames:
            val=fr.tobytes()
            digest.update(val)
            proc.stdin.write(val)
        proc.stdin.close()
        require(proc.wait()==0,'FFmpeg encode')
    report=json.loads(sp.check_output(['ffprobe','-v','error','-count_frames','-select_streams','v:0',
             '-show_entries','stream=width,height,pix_fmt,codec_name,nb_read_frames,r_frame_rate',
             '-of','json',str(path)]))['streams'][0]
    require((report['width'],report['height'])==shape and int(report['nb_read_frames'])==fps
            and report['r_frame_rate']==f'{fps}/1','Host stream parameters')
    report['bytes_one_second']=path.stat().st_size
    if pix=='gray12le':
        raw=sp.check_output(['ffmpeg','-v','error','-i',str(path),'-f','rawvideo','-pix_fmt',pix,'-'])
        require(hashlib.sha256(raw).digest()==digest.digest(),'FFV1 decoded bytes')
        report.update(exact=True,packed_12_to_file_ratio=round(w*h*fps*1.5/path.stat().st_size,3))
    return report


def tiles(noise):
    # Rearrangement without interpolation. Grey planes store the four Bayer phases
    # in four quadrants. This is a codec experiment, not a standard CFA container.
    rng=np.random.default_rng(171)
    for k in range(24):
        a=crop(chart(2000,1126,k),1920,1080)
        if noise=='uniform':
            a=rng.integers(0,4096,a.shape,dtype='u2')
        else:
            delta=rng.normal(0,noise,a.shape).round().astype('i4')
            a=np.clip(a+delta,0,4095).astype('u2')
        b=a.reshape(540,2,960,2).transpose(1,0,3,2).reshape(a.shape).astype('<u2',copy=False)
        rev=b.reshape(2,540,2,960).transpose(1,0,3,2).reshape(a.shape)
        require(np.array_equal(rev,a),'Phase order')
        yield b


def grey_ramp(curve,fps):
    # Exact 256-entry neutral curve vs composed Log curve. No test of colour reproduction.
    x=np.arange(3840)//15
    row=np.clip(np.rint(np.array(curve)[x]*255/16384),0,255).astype('u1')
    for k in range(fps):
        img=np.broadcast_to(row,(2160,3840)).copy()
        img[800:1360,120*k:120*k+96]=170
        yield img


def run(source):
    r={'host_only':True,'source':'synthetic','ffv1_phase_quadrants':{},'UHD_gray_host':{}}
    with TemporaryDirectory() as d:
        for n in [4,32,128,'uniform']:
            print('FHD noise',n,flush=True)
            r['ffv1_phase_quadrants'][n]=encode(Path(d)/f'ffv-{n}.mkv',(1920,1080),24,
              'gray12le',['-c:v','ffv1','-level','3','-coder','1','-g','1','-slices','4','-slicecrc','1'],tiles(n))
        if source:
            b,_=inspect(source,GR3X)
            _,std,log,_=generate(View(b,'IIIx'))
            for title,curve in [('standard',std),('log',log)]:
                for fps in (24,30):
                    name=title+str(fps)
                    print('UHD host',name,flush=True)
                    r['UHD_gray_host'][name]=encode(Path(d)/(name+'.mov'),(3840,2160),fps,'gray',
                        ['-vf','format=yuv420p','-c:v','libx264','-preset','ultrafast','-crf','18'],
                        grey_ramp(curve,fps))
    return r


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--gr3x',help='original 1.71 zip, needed for optional host-only UHD grey ramp')
    p.add_argument('--out',type=Path,required=True)
    opts=p.parse_args()
    r=run(opts.gr3x)
    with opts.out.open('x') as f:print(json.dumps(r,indent=2),file=f)
