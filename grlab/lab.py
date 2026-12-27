"""Run the 1.71 + 1.21 experiment. Outputs JSON and optionally local LUTs only."""
import argparse
import json
from pathlib import Path
from .reader import inspect,GR3X,GR4,sha,require
from .imaging import View
from .video171 import experiment,apply_group,ND,movie_only,check_links
from . import logv2, recipes, checks, liveview, bench


def trial(iii,iv,luts=None):
    a,aa=inspect(iii,GR3X)
    b,bb=inspect(iv,GR4)
    u,v=View(a,'IIIx'),View(b,'IV')
    log=logv2.generate(u)
    plan,triples,ep,n,meta=recipes.build(u,v,log)
    video,direct,baseline=experiment(a)
    prior=bench.run_tests(a,video,direct)
    guard=movie_only()
    img=plan.apply(apply_group(a,video,ND,guard))
    rev=apply_group(a,plan.apply(video),ND,guard)
    require(img==rev,'Order dependence')
    del rev
    merged=View(img,'IIIx')
    links=check_links(img)
    tests=dict(nd_guard=bench.test_movie_guard(a,video,direct,img),
               benchmark_direct_nd_count=prior['nd_combinations'],
               branch_targets=links,orders_identical=True,
               MA=checks.check_color(merged,v,meta),
               selector=checks.check_selector(merged,triples,ep,n,meta,log),
               look_nd_combinations=checks.combined(merged,triples,ep,n))
    rates=checks.video_probe(u,v,merged)
    raw=liveview.probe(merged,v)
    require(raw==liveview.probe(u,v),'Live View observations changed')
    result=dict(inputs=[aa,bb],bench_only=True,model='GR IIIx with physical ND',
                simulated_image_sha256=sha(img),color=meta,log=log[-1],
                tests=tests,video=rates,liveview=raw,simulated_only=True,
                packed_update=False,camera_tested=False,raw_recorder=False,uhd_recording=False)
    if luts:logv2.cubes(log,luts)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('gr3x_171_zip')
    p.add_argument('gr4_121_zip')
    p.add_argument('--luts',type=Path,help='Create a NEW directory for the two local 33-point LUTs')
    p.add_argument('--out',type=Path,help='NEW results JSON file, defaults to stdout')
    args=p.parse_args()
    report=trial(args.gr3x_171_zip,args.gr4_121_zip,args.luts)
    text=json.dumps(report,indent=2,sort_keys=True)
    if args.out:
        with args.out.open('x',encoding='utf8') as f:print(text,file=f)
        print('PASS. In-memory only.',args.out)
    else:print(text)
