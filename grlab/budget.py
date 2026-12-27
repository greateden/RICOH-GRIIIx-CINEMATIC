"""Input/output queue simulation. Decimal MB, not MiB. No claim of available RAM."""
import argparse
import csv
import math
from itertools import product
from pathlib import Path

SIZES=((1200,800),(1080,1080),(1500,1500),(2000,2000),(1920,1080),(2000,800),(2000,1334))


def backlog(bytes_frame,card,seconds=60,pause_ms=0,fps=24):
    """Enqueue one entire frame each tick. Card paused at start of every 2 s.
    Constant rate outside pauses. Peak includes the new frame before any drain.
    """
    debt=peak=0.0
    tick=1000/fps
    for k in range(seconds*fps):
        off=(k%(2*fps))*tick
        dt=tick-max(0,min(pause_ms-off,tick))
        debt+=bytes_frame
        peak=max(peak,debt)
        debt=max(0,debt-dt*card*1000)
    return round(peak/1e6,4),round(debt/1e6,4)


def cases(card=57):
    for (w,h),bits,ratio in product(SIZES,(10,12,14,16),(1,1.5,2)):
        row=(w*bits+7)//8
        payload=math.ceil(row*h/ratio)
        rate=24*payload/1e6
        effective=card*.8
        data=dict(width=w,height=h,fps=24,bits=bits,assumed_compression=ratio,
                  bytes_frame=payload,MBps=round(rate,6),GB_min=round(rate*.06,6),
                  minimum_compression_at_80pct=round(max(1,row*h*24/1e6/effective),4),
                  target_MBps=round(effective,4),under_target=rate<=effective,
                  MBps_no_compression_64B_stride=round(((row+63)//64)*64*h*24/1e6,6))
        for label,speed,stall in [('base',card,0),('stall',card,100),('reserve',effective,0)]:
            peak,end=backlog(payload,speed,pause_ms=stall)
            data[label+'_peak_MB']=peak
            data[label+'_end_MB']=end
        yield data


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('csv',type=Path)
    p.add_argument('--card',type=float,default=57,help='Sustained MB/s (decimal)')
    args=p.parse_args()
    if not 0<args.card<100000:p.error('Invalid MB/s')
    rows=list(cases(args.card))
    with args.csv.open('x',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader();w.writerows(rows)
