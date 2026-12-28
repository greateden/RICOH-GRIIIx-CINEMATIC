"""Lay out the Cinema and Log curves in a copy of the IIIx image."""
from fractions import Fraction
from struct import pack
from .imaging import SITE, cinema_curves
from .reader import require, sha
from .video171 import (MAP, STOCK_DECODED, VIDEO_GUARDED, VIDEO_LOOKS, VIDEO_ONLY,
                       as_bytes, branch, literal, loc)

MA3,MA4=0x55018f48,0x55054554
CM3,CM4=0x55018fec,0x55054800
LIB=0x5503785c
START,END=0x53002080,0x53004000
YELLOW,GREEN,VIVID,STD=18,19,12,11
ACTIVE=(12,18,19,22,23)
DONOR = '38352e38a626e14f599cb3df740b115b515a05a3c6bf45de55fb70b06bdd0bdf'
# The three complete look layouts used by movie.log_context and lab.trial.
LOOK_OUTPUTS = {
    STOCK_DECODED: '4f6cedfaa3736ed32e4116d78614309bb8463286426d08ea45f0b572bdec6e13',
    VIDEO_ONLY: VIDEO_LOOKS,
    VIDEO_GUARDED: 'db343fa8eae345059e1dc3def23415e3864f98c10559db4f54149cc5aa528b89',
}


def normalise(a,b,c):
    """Compute a @ inv(b) @ c with rational arithmetic, then Q13 rows."""
    d=[[Fraction(x) for x in b[p:p+3]+c[p:p+3]] for p in (0,3,6)]
    for i in range(3):
        require(d[i][i]!=0,'Unsupported standard matrix')
        d[i]=[x/d[i][i] for x in d[i]]
        for j in range(3):
            if j!=i:d[j]=[x-d[j][i]*y for x,y in zip(d[j],d[i])]
    out=[]
    for i in range(3):
        row=[round(sum(a[3*i+k]*d[k][j] for k in range(3))) for j in (3,4,5)]
        row[i]+=8192-sum(row)
        out.extend(row)
    return out


def matrix(v,table,s):
    x=v.nums(v.w(v.w(table+4*s)+4),9,'h')
    require(all(sum(x[i:i+3])==8192 for i in (0,3,6)),'Not Q13 normalised')
    return x


def selector(entry,table):
    """Select one of seven triplets, then hand back to the stock store.
    Yellow 0/1 -> CT1, 2 -> CT2, 3 -> CT3. Green 0..4/5..6/7..8.
    Unused positions default to stock neutral, including old Cross Process.
    """
    ops=[0xe351000c,0x03a00000,(0,'lookup'),             # Vivid
         0xe3510012,(1,'green'),0xe5d70786,0xe3500001,0x93a00001,
         0xe3500003,0x83a00001,(14,'lookup'),
         'green',0xe3510013,(1,'neutral'),0xe5d70787,0xe3500004,0x93a00004,
         (9,'lookup'),0xe3500006,0x93a00005,0x83a00006,
         'lookup',*literal(3,table),0xe0800080,0xe0833100,0xe8930007,
         *literal(3,LIB+9*4),0xe8830007,0xe3a02004,(14,'final'),
         'neutral',0xe3a02000,
         'final',0xe59632d0,0xe283390e,(14,0x536e16a0)]
    body=[]; labels={}
    for op in ops:
        if isinstance(op,str):labels[op]=entry+4*len(body)
        else:body.append(op)
    for k,op in enumerate(body):
        if isinstance(op,tuple):
            cc,dest=op
            body[k]=cc<<28|(branch(entry+4*k,labels.get(dest,dest),False)&0xfffffff)
    return as_bytes(*body)


class Plan:
    def __init__(self,stock):
        require(stock.model=='IIIx' and sha(stock.image)==STOCK_DECODED,'Unexpected look reference')
        self.u=stock
        self.at=START
        self.changes=[]
        self.old=list(stock.nums(LIB+12,9))
        require(stock.read(START,END-START)==bytes(END-START),'Layout not empty')
        require(len(set(self.old))==9 and all(0x53f03000<=p<0x53f05400 for p in self.old),'Old layout')
        self.cache={}
    def put(self,a,b,name):
        off=self.u.offset(a,len(b))
        self.changes.append((off,b,name))
        return a
    def add(self,b,name):
        p=self.at
        self.at+=(len(b)+3)&~3
        require(self.at<=END,'Budget exceeded')
        return self.put(p,b,name)
    def curve(self,v,name):
        require(len(v)==256 and min(v)>=0 and max(v)<=16384,'Curve format')
        b=pack('<256H',*v)
        if b not in self.cache:
            self.cache[b]=self.put(self.old.pop(0),b,name) if self.old else self.add(b,name)
        return self.cache[b]
    def apply(self,src):
        src=bytes(src)
        digest=sha(src)
        require(digest in LOOK_OUTPUTS,'Unrecognised look input')
        end=0
        out=bytearray(src)
        video=[(self.u.offset(loc(k)),region[2]) for k,region in MAP.items()]
        for p,b,name in sorted(self.changes):
            require(end<=p and src[p:p+len(b)]==self.u.image[p:p+len(b)],'Overlap '+name)
            require(all(p+len(b)<=a or p>=a+n for a,n in video),'Video overlap')
            end=p+len(b)
            out[p:end]=b
        require(len(out)==len(src) and sha(out)==LOOK_OUTPUTS[digest], 'Unexpected look output')
        return bytes(out)


def build(u,v,log):
    require(u.model=='IIIx' and v.model=='IV' and u.w(SITE)==0x159632d0,'Model/site')
    require(sha(v.image)==DONOR, 'Unexpected IV donor')
    plan=Plan(u)
    require(len({u.w(0x550190a4+k*4) for k in (STD,)+ACTIVE})==1,'Gamma profiles')
    std=u.w(CM3+4*STD)
    vivid=u.w(CM3+4*VIVID)
    require(u.read(std,4)==u.read(vivid,4) and u.read(std+8,76)==u.read(vivid+8,76),'Vivid template')
    plan.put(CM3+4*VIVID,as_bytes(std),'Log standard colour')
    common=None
    anchors=(matrix(v,CM4,STD),matrix(u,CM3,STD))
    triples=[[plan.curve(log[0],'log')]*3]
    meta={}
    for s,dests in [(YELLOW,(18,22,23)),(GREEN,(19,))]:
        name='Yellow' if s==YELLOW else 'Green'
        mat=normalise(matrix(v,CM4,s),*anchors)
        tpl=bytearray(u.read(std,84))
        tpl[4:8]=as_bytes(plan.at+84)
        cm=plan.add(bytes(tpl)+pack('<9hxx',*mat),name+' colour')
        a,b,c,_,d,e=v.nums(v.w(MA4+s*4),6)
        old=u.nums(u.w(MA3+s*4),6)
        require(v.read(e,18)==u.read(old[5],18),'YCC')
        fields=v.read(a,32),v.read(b,20),v.read(d,42)
        if common is None:
            common=fields
            bounds,indices,control=(plan.add(x,'shared MA '+str(i)) for i,x in enumerate(fields))
        require(fields==common and len(set(v.nums(c,8)))==1,'Unexpected MA components')
        ma_block=v.read(v.w(c+16),2160)
        vals=v.nums(v.w(c+16),540,'i')
        require(min(vals)>=-2048 and max(vals)<2048,'MA range')
        p=plan.add(ma_block,name+' MA matrix')
        ps=plan.add(as_bytes(*([p]*8)),name+' MA pointers')
        ma=plan.add(as_bytes(bounds,indices,ps,old[3],control,old[5]),name+' MA')
        for dest in dests:
            plan.put(CM3+dest*4,as_bytes(cm),'CM '+str(dest))
            plan.put(MA3+dest*4,as_bytes(ma),'MA '+str(dest))
        sub=[]
        for ct in (1,2,3):
            channels,steps=cinema_curves(v,s,ct)
            triples.append([plan.curve(ch,f'{name} {ct} {k}') for k,ch in enumerate(channels)])
            sub.append(dict(CT=ct,steps=steps,sha256=sha(b''.join(pack('<256H',*a) for a in channels))))
        meta[name]=dict(matrix_q13=mat,ma_sha256=sha(ma_block),curves=sub)
    table=plan.add(as_bytes(*(a for t in triples for a in t)),'triplets')
    data=selector(plan.at,table)
    entry=plan.add(data,'selector')
    plan.put(SITE,as_bytes(branch(SITE,entry,False)),'selector entry')
    require(not plan.old and len(plan.cache)==15,'Unexpected curve sharing')
    meta.update(workspace_bytes=plan.at-START,spare_bytes=END-plan.at,
                repurposed_curve_bytes=4608,regions=len(plan.changes),unique_curves=len(plan.cache))
    return plan,triples,entry,len(data),meta
