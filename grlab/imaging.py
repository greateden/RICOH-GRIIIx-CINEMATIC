"""Run selected A32 integer instructions against a mapped image and synthetic RAM."""
from struct import calcsize, unpack_from
from .reader import GR3X, GR4, require

BASE=0x53000000
RAM=0x55000000
TEMP=0x61000000
STACK=0x60000000
EXIT=0x62000000
M=0xffffffff
GAMMA=0x536ebda4
MIX=0x539476f8
SITE=0x536e1690
RATE=0x5366d9ac
PROFILE={'IIIx':(0x10870,0x54084640,0x3a300,0x10be940),'IV':(0x17d28,0x543b4900,0x58500,0x140ce00)}


class View:
    def __init__(self,b,model):
        require(model in PROFILE and len(b)==(GR3X if model=='IIIx' else GR4).image_size,
                'Unexpected model or image length')
        self.image=b=bytes(b)
        self.model=model
        self.start,self.load,self.size,self.end=PROFILE[model]
        require(b[self.start-16:self.start-12]==b'RTOS' and
                unpack_from('<I',b,self.start-4)[0]==self.end and
                unpack_from('<III',b,self.start+0x450)==(self.load,RAM,self.size),'RTOS mapping')
    def offset(self,a,n=1):
        require(type(a) is int and type(n) is int and n>=0,'Invalid image length')
        if RAM<=a<RAM+self.size:
            require(a+n<=RAM+self.size,'Data overrun')
            a=self.load+a-RAM
        require(BASE<=a and a+n<=BASE+self.end,'Invalid image coordinate '+hex(a))
        return self.start+a-BASE
    def read(self,a,n):
        p=self.offset(a,n)
        return self.image[p:p+n]
    def nums(self,a,n=1,t='I'):
        require(type(n) is int and n>0 and t in ('h','H','i','I','d'), 'Invalid numeric read')
        return unpack_from('<'+str(n)+t,self.image,self.offset(a,n*calcsize('<'+t)))
    def w(self,a):
        return self.nums(a)[0]


def signed(x):
    return x-(1<<32) if x>>31 else x


class ImageTest:
    # Only these firmware blocks are reachable. All stores go to temporary
    # test objects, irrespective of the address in the original routine.
    def __init__(self,v,ranges,library=False):
        self.v=v
        self.allowed=ranges
        self.r=[0]*16
        self.r[13:15]=[STACK+0xff00,EXIT]
        self.areas=[(STACK,bytearray(65536)),(TEMP,bytearray(0x50000))]
        if library:
            self.areas.append((RAM,bytearray(v.read(RAM,v.size))))
        self.z=self.n=self.c=self.vf=False
        self.steps=0
        self.empty_runs=0
    def read(self,a,n):
        if n<0 or a<0 or a+n>M+1:raise ValueError('Invalid read length or address')
        for start,b in self.areas:
            if start<=a and a+n<=start+len(b):return int.from_bytes(b[a-start:a-start+n],'little')
            if a<start+len(b) and start<a+n:raise ValueError('Read crosses a RAM boundary')
        return int.from_bytes(self.v.read(a,n),'little')
    def write(self,a,n,x):
        if n<=0 or a<0 or a+n>M+1:raise ValueError('Invalid store length or address')
        for start,b in self.areas:
            if start<=a and a+n<=start+len(b):
                b[a-start:a-start+n]=(x&((1<<(8*n))-1)).to_bytes(n,'little')
                return
        raise ValueError('Unexpected store '+hex(a))
    def shift(self,raw,update_carry=False):
        r=self.r
        a=r[raw&15]
        t=(raw>>5)&3
        k=(r[(raw>>8)&15]&255) if raw&16 else ((raw>>7)&31)
        if not k and (raw&16 or not t):return a
        if t==0:
            result=(a<<k)&M
            carry=(a<<(k-1))&0x80000000
        elif t in (1,2):
            value=a if t==1 else signed(a)
            result=(value>>(k or 32))&M
            carry=(value>>((k or 32)-1))&1
        elif k==0:
            result=(int(self.c)<<31)|(a>>1)
            carry=a&1
        else:
            k%=32
            result=((a>>k)|(a<<(32-k)))&M
            carry=result&0x80000000
        if update_carry:self.c=bool(carry)
        return result
    def run(self,pc,stops=None):
        r=self.r
        if stops is None:stops=(EXIT,)
        # A synthetic service returning to a stop can otherwise loop outside
        # the instruction budget without fetching a single instruction.
        self.empty_runs=self.empty_runs+1 if pc in stops else 0
        require(self.empty_runs<=64, 'Repeated stops without instruction progress')
        while pc not in stops:
            self.steps+=1
            require(self.steps<300000 and not pc%4 and any(lo<=pc and pc+4<=hi for lo,hi in self.allowed),
                    f'Unexpected control flow at {pc:#x}')
            w=self.v.w(pc)
            r[15]=pc+8
            at=pc
            pc+=4
            cc=w>>28
            if cc == 15 or w&0xffffff0 == 0x12fff30:
                raise ValueError(f'Unsupported unconditional instruction or BLX at {at:#x}')
            z,c,n,v=self.z,self.c,self.n,self.vf
            if not (z,not z,c,not c,n,not n,v,not v,c and not z,not c or z,n==v,n!=v,
                    not z and n==v,z or n!=v,True,False)[cc]:continue
            e=w&0xfffffff
            t=e>>25
            rn,rd,rm,rs=(e>>16)&15,(e>>12)&15,e&15,(e>>8)&15
            if t==5:
                if e&0x1000000:r[14]=pc
                pc=(at+8+(((e&0xffffff)^0x800000)-0x800000)*4)&M
            elif e&0xffffff0==0x12fff10:
                pc=r[rm]
            elif e&0xfff0ff0==0x16f0f10: # CLZ
                r[rd]=32-r[rm].bit_length()
            elif e&0xff0f0f0==0x1600080: # SMULBB, signed low halfwords
                x,y=((r[k]&65535)^32768 for k in (rm,rs))
                r[rn]=((x-32768)*(y-32768))&M
            elif t==4:
                regs=[k for k in range(16) if e&(1<<k)]
                require(regs and rn!=15 and not e&0x400000, 'Unsupported block transfer')
                up=bool(e&(1<<23));pre=bool(e&(1<<24));load=bool(e&(1<<20))
                size=4*len(regs)
                a=r[rn]-(0 if up else size)+(4 if pre==up else 0)
                end=r[rn]+(size if up else -size)
                for k in regs:
                    if load:
                        val=self.read(a,4)
                        if k==15:pc=val
                        else:r[k]=val
                    else:self.write(a,4,r[k])
                    a+=4
                if e&0x200000:r[rn]=end
            elif e&0xff00000 in (0x3000000,0x3400000):
                val=(rn<<12)|(e&0xfff)
                r[rd]=(r[rd]&65535)|(val<<16) if e&0x400000 else val
            elif e&0xfe00070==0x7e00050: # UBFX
                require(((e>>7)&31)+((e>>16)&31)<32 and rm!=15 and rd!=15, 'Invalid bit field')
                r[rd]=(r[rm]>>((e>>7)&31))&((2<<(e>>16&31))-1)
            elif e&0xfe00070==0x7c00010: # BFI, BFC
                lo=(e>>7)&31
                hi=(e>>16)&31
                require(hi>=lo,'Invalid bit field')
                mask=(2**(hi-lo+1)-1)<<lo
                r[rd]=(r[rd]&~mask)|(((0 if rm==15 else r[rm])<<lo)&mask)
            elif e&0xfff0ff0==0x6ef0070:
                r[rd]=r[rm]&255
            elif e&0xfff0ff0==0x6ff0070:
                r[rd]=r[rm]&65535
            elif e&0xff0f0f0 in (0x730f010,0x710f010):
                x,y=r[rm],r[rs]
                if not e&0x200000:x,y=signed(x),signed(y)
                require(y!=0,'Unexpected divide by zero')
                r[rn]=int(x/y)&M
            elif e&0xf8000f0==0x0800090:
                require(rn!=rd and 15 not in (rn,rd,rm,rs), 'Unsupported long multiply')
                a,b=r[rm],r[rs]
                if e&0x400000:a,b=signed(a),signed(b)
                x=a*b
                if e&0x200000:x+=r[rd]+(r[rn]<<32)
                r[rd],r[rn]=x&M,(x>>32)&M
                if e&0x100000:
                    self.n=bool(r[rn]&0x80000000)
                    self.z=not (r[rn] or r[rd])
            elif e&0xfc000f0==0x0000090:
                r[rn]=(r[rm]*r[rs]+(r[rd] if e&0x200000 else 0))&M
                if e&0x100000:  # MULS and MLAS update N and Z only.
                    self.n=bool(r[rn]&0x80000000)
                    self.z=r[rn]==0
            elif e&0xff000f0==0x0600090: # MLS Rd,Rn,Rm,Ra, no flags
                require(15 not in (rn,rd,rm,rs), 'Unsupported multiply subtract')
                r[rn]=(r[rd]-r[rm]*r[rs])&M
            elif e&0xff000f0==0x1d000d0: # LDRSB, positive immediate offset
                x=self.read(r[rn]+((e>>4)&240)+rm,1)
                r[rd]=(x if x<128 else x-256)&M
            elif e&0xf7000d0==0x14000d0: # LDRD/STRD, immediate without writeback
                require(rd%2==0 and rd<14 and rn!=15,'Unsupported register pair')
                delta=16*rs+rm
                a=(r[rn]+(delta if e&0x800000 else -delta))&M
                if e&32:self.write(a,8,r[rd]+(r[rd+1]<<32))
                else:r[rd:rd+2]=self.read(a,4),self.read(a+4,4)
            elif t in (2,3) or (t==0 and e&0xf0==0xb0):
                require(t!=3 or not e&16, 'Unsupported media instruction')
                if t==0:
                    delta=((e>>4)&240)|rm if e&0x400000 else r[rm]
                    size=2
                else:
                    delta=self.shift(e) if t==3 else e&4095
                    size=1 if e&0x400000 else 4
                new=(r[rn]+(delta if e&0x800000 else -delta))&M
                a=new if e&0x1000000 else r[rn]
                if e&0x100000:
                    x=self.read(a,size)
                    if rd==15:pc=x
                    else:r[rd]=x
                else:self.write(a,size,r[rd])
                if (e&0x200000) or not (e&0x1000000):r[rn]=new
            elif t in (0,1):
                op=(e>>21)&15
                require(t!=0 or e&0x90!=0x90, 'Unsupported extra transfer')
                require(op not in (8,9,10,11) or e&0x100000, 'Unsupported status instruction')
                logical_flags=bool(e&0x100000 and op in (0,1,8,12,13,14,15))
                if t==1:
                    k=rs*2
                    b=(((e&255)>>k)|((e&255)<<(32-k)))&M
                    if k and logical_flags:self.c=bool(b&0x80000000)
                else:b=self.shift(e,logical_flags)
                a=r[rn]
                if op in (2,10):x=a-b
                elif op in (4,11):x=a+b
                elif op==3:x=b-a
                elif op==13:x=b
                elif op==12:x=a|b
                elif op in (0,8):x=a&b
                elif op==1:x=a^b
                elif op==14:x=a&~b
                elif op==15:x=~b
                else:raise ValueError(f'Unhandled operation at {at:#x}')
                if e&0x100000:
                    self.z=(x&M)==0
                    self.n=bool(x&0x80000000)
                    if op in (2,10,4,11,3):
                        self.c=x>=0 if op in (2,10,3) else x>M
                        y=signed(a)+signed(b) if op in (4,11) else (signed(b)-signed(a) if op==3 else signed(a)-signed(b))
                        self.vf=not -(1<<31)<=y<1<<31
                if op not in (8,9,10,11):
                    if rd==15:pc=x&M
                    else:r[rd]=x&M
            else:raise ValueError(f'Unsupported instruction at {at:#x}')
        return pc


def tone(v,gain=0x1800):
    require(v.model=='IIIx','Wrong camera for GammaTuning')
    t=ImageTest(v,[(GAMMA,0x536ec508),(0x5313e860,0x5313e870),(0x5313e894,0x5313e8a4)])
    t.r[:3]=TEMP,TEMP,TEMP+0x800
    t.write(TEMP+0x818,4,gain)
    t.run(GAMMA)
    return [t.read(TEMP+2*i,2) for i in range(256)],t.steps


def cinema_curves(v,slot,ct):
    require(v.model=='IV' and slot in (18,19) and ct in (1,2,3),'Cinema input')
    p=v.w(0x55054158+slot*4)
    require(v.w(p+4)==257 and all(v.w(0x55054158+4*(k*38+slot))==p for k in range(3)),'Donor table')
    t=ImageTest(v,[(MIX,0x539477f4),(0x53947d2c,0x53947d48)])
    t.r[0],t.r[1]=TEMP,TEMP+0x6000
    t.write(TEMP+0x6014,4,p)
    t.write(TEMP+0x6060,2,ct-1)
    t.run(MIX,(0x539477f4,))
    raw=[v.nums(a,256,'H') for a in v.nums(p+8,3)]
    out=[[t.read(TEMP+512*(k+1)+i*2,2) for i in range(256)] for k in range(3)]
    expected=[[(ct*x+(3-ct)*g)//3 for x,g in zip(c,raw[1])] for c in raw]
    require(out==expected,'GR IV channel mixer disagrees with analytic interpolation')
    return out,t.steps
