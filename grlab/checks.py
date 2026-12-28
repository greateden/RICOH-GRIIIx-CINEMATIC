"""Independent readback of the simulated recipe layout and mode control."""
from .imaging import ImageTest, TEMP, SITE, RATE, EXIT
from .reader import require, sha
from .recipes import CM3, MA3, MA4, LIB, matrix
from .bench import observe


def check_colour(z,v,meta):
    counts={}
    for slot in (18,19,22,23):
        donor=19 if slot==19 else 18
        name='Green' if donor==19 else 'Yellow'
        require(list(matrix(z,CM3,slot))==meta[name]['matrix_q13'],'Wrong destination matrix')
        t=ImageTest(z,[(0x536e36c4,0x536e86b0)])
        t.r[:2]=TEMP,TEMP+0x6000
        t.write(TEMP+0x600c,4,z.w(MA3+4*slot))
        t.run(0x536e36c4)
        source=v.nums(v.w(MA4+4*donor),6)
        for k,n in ((0,32),(1,20),(4,42),(5,18)):
            require(z.read(t.read(TEMP+4*k,4),n)==v.read(source[k],n),'MA parameters')
        values=v.nums(v.w(source[2]+16),540,'i')
        require(z.nums(t.read(TEMP+8,4),540,'i')==values,'MA fetch')
        regs=TEMP+0xa000
        t.r[:2]=TEMP,regs
        t.run(0x536e379c)
        for i,x in enumerate(values):
            sector,rem=divmod(i,45)
            level,k=divmod(rem,9)
            addr=regs+0x100+128*sector+20*level+2*k
            require(t.read(addr,2)&4095==x&4095,'MA packing')
        counts[str(slot)]=dict(instructions=t.steps,coefficients=len(values))
    require(matrix(z,CM3,12)==matrix(z,CM3,11) and z.w(MA3+48)==z.w(MA3+44),'Log base')
    return counts


def check_selector(z,triples,entry,length,meta,log):
    # A single mutable RAM mirror is shared across selections to check stale state.
    t=ImageTest(z,[(entry,entry+length),(SITE,SITE+20),(0x536df3c8,0x536df3dc),
                  (0x536f2cd0,0x536f2fd0),(0x536f3030,0x536f3070),
                  (0x536f34b4,0x536f3558),(0x536f367c,0x536f36c4)],True)
    obj=TEMP+0x5000
    t.r[0]=obj
    t.run(0x536f2cd0)
    require(t.read(obj+0xb8,3)==0x0b0a09,'Stock curve group')
    t.write(TEMP+0x2d0,4,TEMP+0x2000)
    cfg=TEMP+0x1000
    cases=[(12,0,0),(18,2,2),(19,6,5),(11,0,None),(21,0,None),(19,8,6),(18,1,1)]
    cases.extend((s,0,0 if s==12 else None) for s in range(256) if s not in (18,19))
    cases.extend((18,i,i if i in (2,3) else 1) for i in range(256))
    cases.extend((19,i,4 if i<=4 else (5 if i<=6 else 6)) for i in range(256))
    active=0
    for s,i,idx in cases:
        t.r[1],t.r[6],t.r[7]=s,TEMP,cfg
        t.write(cfg+0x77c,1,s)
        t.write(cfg+0x786,1,i if s==18 else 255)
        t.write(cfg+0x787,1,i if s==19 else 255)
        before=t.read(LIB+36,12)
        t.run(SITE,(SITE+20,))
        flag=t.read(TEMP+0x2000+0x38a98,1)
        if idx is None:
            require(flag==0 and before==t.read(LIB+36,12),'Neutral return')
            continue
        active+=1
        require(flag==4,'Activation flag')
        t.r[3]=flag
        t.run(0x536df3c8,(0x536df3dc,))
        require(t.r[1]==3,'Variant translation')
        t.r[8],t.r[9],t.r[4]=t.r[1],cfg,obj
        t.write(obj,1,1) # Test the refreshing path. No scheduling assumptions.
        t.run(0x536f34b4,(0x536f36c4,))
        require(t.read(obj+4,4)==obj+0xaa and t.read(obj+22,3)==0x0b0a09,'Stock triplet config')
        t.r[:4]=obj,TEMP+32,TEMP+36,TEMP+40
        t.r[14]=EXIT # independent BL to the consumer
        t.run(0x536f3030)
        pointers=[t.read(TEMP+32+k*4,4) for k in range(3)]
        require(pointers==triples[idx],'Stale selection')
        if not idx:
            require(all(list(z.nums(p,256,'H'))==log[0] for p in pointers),'Log channels')
        else:
            h=sha(b''.join(z.read(p,512) for p in pointers))
            require(h==meta['Yellow' if idx<=3 else 'Green']['curves'][(idx-1)%3]['sha256'],'RGB')
    return dict(selections=len(cases),active=active,neutral=len(cases)-active,instructions=t.steps,
                tested_refresh_path=True,full_scheduler=False)


def combined(z,triples,entry,length):
    t=ImageTest(z,[(entry,entry+length),(SITE,SITE+20)],True)
    n=0
    # Independent objects on the same image. Not a full-time RTOS trace.
    for idx in range(7):
        s=12 if idx==0 else 18 if idx<=3 else 19
        for fixed in (0,1):
            for current in (0,1):
                for setting in (1,2):
                    t.r[1],t.r[6],t.r[7]=s,TEMP,TEMP+0x1000
                    t.write(TEMP+0x2d0,4,TEMP+0x2000)
                    t.write(TEMP+0x1786,1,idx)
                    t.write(TEMP+0x1787,1,{4:4,5:5,6:8}.get(idx,0))
                    t.run(SITE,(SITE+20,))
                    require([t.read(LIB+36+k*4,4) for k in range(3)]==triples[idx],'Look')
                    result=observe(z.image,fixed=fixed,movie=1,setting=setting,saved=1-current,current=current)
                    want=int(setting==1)
                    require(result==(want,int(want!=current)),'Combined ND')
                    n+=1
    return n


def video_probe(u,v,z):
    def rates(x):
        result={}
        for fps in (24,30,60):
            t=ImageTest(x,[(RATE,0x5366da50)])
            t.r[1:3]=0,fps
            t.run(RATE)
            result[str(fps)]=t.r[0]
        return result
    stock,trial=rates(u),rates(z)
    require(list(stock.values())==[16800,21000,42000] and list(trial.values())==[33600,42000,42000],'kbps')
    def rows(x,p):
        return [x.nums(p+k*8,4,'H') for k in range(6)]
    a,b=rows(u,0x53dc5070),rows(v,0x5407acd8)
    require(a[:5]==b[:5] and a[5]==(0,)*4 and b[5]==(3840,2160)*2,'Size table')
    return dict(stock_kbps=stock,trial_kbps=trial,display_candidates_IIIx=a,
                display_candidates_IV=b,encoder_capability_proven=False)
