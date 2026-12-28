"""Live View readout maps, sample pitch and Bayer slot selection."""
from .imaging import TEMP, EXIT, STACK, ImageTest
from .reader import require, sha


def constructor(v,start,end):
    t=ImageTest(v,[(start,end)])
    t.r[0]=TEMP
    t.run(start,(end,)) # stop before allocator
    return t


def hwords(t,a,n):
    return [t.read(a+2*i,2) for i in range(n)]


def donor(v):
    data={}
    for name,start,end in [('Kb636',0x538a9de8,0x538aab6c),('Kb588',0x538a7d08,0x538a92f4)]:
        t=constructor(v,start,end)
        data[name]={'steps':t.steps,'fields':{str(i):hwords(t,TEMP+0x58+20*i,8) for i in (2,3,18,19)}}
    require(data['Kb636']['fields']['18'][2:4]==[4592,2584] and
            not any(data['Kb588']['fields']['18']),'IV profile differences')
    return data


def byte_count(u,mode,width):
    t=ImageTest(u,[(0x53660548,0x536605c8)])
    t.r[:2]=TEMP,width
    t.write(TEMP+11,1,mode)
    stop=t.run(0x53660548,(EXIT,0x53660574))
    return t.r[0] if stop==EXIT else None


def pitches(u,i):
    result=[]
    for pc,stop,base in ((0x53664afc,0x53664b84,0x53d62e5c),(0x53664bb4,0x53664c74,0x53d62e60)):
        t=ImageTest(u,[(0x53664afc,0x53664ca4)])
        t.r[1]=i
        if t.run(pc,(stop,EXIT))!=EXIT:return None
        value,rem=divmod(t.r[0],u.w(base))
        require(rem==0 and u.w(base)==39100,'Pitch units')
        result.append(value)
    return result


def pitch_comparison(u,v):
    # Stop at the independent sensor pitch constant lookup in the IV path.
    factors={}
    for i in (3,18):
        pair=[]
        for pc,target in [(0x538aabc8,0x538f90cc),(0x538aac98,0x538f9148)]:
            t=ImageTest(v,[(0x538aabc8,0x538aadb8)])
            t.r[1]=i
            t.run(pc,(target,))
            pair.append(t.r[4])
        factors[str(i)]=pair
    require(factors=={'3':[3,3],'18':[1,1]},'IV pixel pitch')
    require(pitches(u,3)==[3,3] and pitches(u,4)==[3,5] and pitches(u,18) is None,
            'IIIx pitch range')
    return dict(IV_Kb636=factors,IIIx_index_18='out of table, error path')


def map_objects(u):
    """Initialise all 18 maps once, keeping their synthetic child objects."""
    require(u.read(0x53d5ac30,40)==b'src/ImageMapParameterSettingLiveView.cpp','Map source')
    t=constructor(u,0x53665380,0x536669f4)
    init=t.steps
    require(t.r[5]==TEMP+4 and t.r[7]==TEMP+72 and u.w(0x536650b8)==0xe3530012,'18 map records')
    # Omit allocator, real sensor, optional per-frame state and virtual methods.
    # Separate zeroed buffers for each referenced child of the 18 map objects.
    t.allowed=[(0x53664ca4,0x53665380),(0x536621d0,0x53662604)]
    t.r[13:15]=STACK+0xff00,EXIT
    p=lambda x:t.read(x,4)
    for i in range(18):
        o=TEMP+0x1000+i*0x2000
        t.write(TEMP+4*(i+1),4,o)
        for j,q in enumerate([4]+list(range(0x64,0xa4,4))):
            t.write(o+q,4,o+(j+2)*0x100)
        for j,a in enumerate([p(o+0x64)+4,p(o+0x64)+8,p(o+0x90)+0x60]):
            t.write(a,4,o+0x1c00+j*0x100)
    t.r[0]=TEMP
    t.run(0x53664ca4)
    return t,init,t.steps-init


def map_trial(u):
    t,init,desc=map_objects(u)
    p=lambda x:t.read(x,4)
    rows=[]
    for i in range(18):
        o=p(TEMP+4+4*i)
        a=hwords(t,TEMP+0x4c+i*20,10)
        b=p(o+0x94)
        w,h=hwords(t,b+2,2)
        fmt,pitch=t.read(b+11,1),t.read(b+16,2)
        require(fmt==5 and pitch==byte_count(u,fmt,w)==3*w//2,'Unexpected Bayer pitch')
        require(hwords(t,o+0xa6,2)==a[2:4],'Map width or height')
        hx,vy=pitches(u,i)
        origin=hwords(t,b+0x1c,2)
        request_bytes=diagnostic_size(t,o)
        rows.append(dict(index=i,origin_fields=origin,diagnostic_request_bytes=request_bytes,pitch_multipliers=[hx,vy],nominal_span=[hx*a[2],vy*a[3]],active_fields=a[2:4],pair=a[6:8],window_fields=a[:2],
                         bayer_fields=[w,h],format_id=fmt,pitch=pitch,
                         copy_MBps_at_24=round(pitch*h*24/1e6,6)))
    require([r['active_fields'] for r in rows[2:5]]==[[2000,1334],[2000,1126],[2000,800]],
            'Unexpected Map 2/3/4')
    require([r['bayer_fields'] for r in rows[2:5]]==[[2048,1347],[2048,1139],[2048,809]],'Bayer dimensions')
    return dict(initializer_steps=init,descriptor_steps=desc,rows=rows,
                actual_cadence_unknown=True,synthetic_subobjects=True)


def scan(u,cursor,mask):
    """Only run the slot-selection fragment. No producer or memory allocator."""
    t=ImageTest(u,[(0x534383b0,0x53438434),(0x5343849c,0x534384a8)])
    slot=0x55084ff8
    t.areas.append((slot,bytearray(4)))
    t.write(slot,4,cursor)
    t.r[0]=t.r[5]=TEMP
    t.write(TEMP+0x21c,1,1)
    for k in range(4):
        t.write(TEMP+0x38+4*k,4,TEMP+0x8000+k*0x100)
        t.write(TEMP+0x58+k,1,(mask>>k)&1)
    stop=t.run(0x534383b0,(0x53438318,0x53438424))
    if stop==0x53438424:
        require(t.read(slot,4)==cursor,'Exhausted')
        return None
    k=t.read(slot,4)
    require(k<4 and t.read(TEMP+0x58+k,1)==0,'Cursor')
    return k


def ring(u):
    """Availability flags and non-null pointers are injected, never real frames."""
    require(u.read(0x53c226c0,17)==b'Bayer Buffer Over','Buffer type')
    result={'hit':0,'exhausted':0}
    for cursor in range(4):
        for mask in range(16):
            got=scan(u,cursor,mask)
            want=next(((cursor+d)%4 for d in range(1,5) if (mask>>((cursor+d)%4))&1),None)
            require(want==got,'Slot choice')
            result['exhausted' if got is None else 'hit']+=1
    return result


def probe(u,v):
    raw=map_trial(u)
    raw['IV_comparison']=donor(v)
    raw['pitch_check']=pitch_comparison(u,v)
    raw['ring_scan']=ring(u)
    raw['dispatch']=mode_check(u)
    raw['diagnostic_gate']=one_shot(u)
    raw['width_trials']={str(w):{str(k):byte_count(u,k,w) for k in (4,5,6,8)}
                         for w in (1080,1200,1500,1920,2000,2048,3840)}
    # Shared block containing repeated UHD, FHD and other generic combinations.
    a=u.read(0x54068b54,0x3b6c)
    require(a==v.read(0x543988dc,len(a)),'Shared presets')
    raw['shared_block']=dict(bytes=len(a),sha256=sha(a),both_models_identical=True,
                  UHD_entries_fps=[u.w(0x54068b74+464*k+8) for k in range(9)])
    return raw


def mode_check(u):
    """Query the normal path of the IIIx LV map dispatcher for all its cases."""
    result={}
    for mode in range(1,47):
        t=ImageTest(u,[(0x53451f64,0x534520fc)])
        t.r[:3]=TEMP,mode,0
        stop=t.run(0x53451f64,(EXIT,0x53452048))
        if stop==EXIT:
            require(t.r[0]<18,'Unexpected new map')
            result.setdefault(str(t.r[0]),[]).append(mode)
        else:result.setdefault('error',[]).append(mode)
    return result


def one_shot(u):
    # Model only the scheduling branch, omitting the actual dump and any I/O.
    # Event 0x40 supplied by test, no second request from another task.
    t=ImageTest(u,[(0x53459c58,0x53459c70),(0x53459f34,0x53459f4c)])
    t.r[4]=TEMP
    t.write(TEMP+0x98,4,TEMP+0x400)
    t.write(TEMP+0x404,1,1)
    called=[]
    for k in range(24):
        t.r[2]=0x40
        stop=t.run(0x53459c58,(0x53459c70,0x53459a1c))
        if stop==0x53459a1c:
            called.append(k)
            t.run(t.r[14],(0x53459c70,))
    require(called==[0] and t.read(TEMP+0x404,1)==0,'Expected request to be consumed')
    return dict(request_count=1,input_events=24,scheduled_at=called,write_called=False)


def diagnostic_request(t,o,*,output=True,alternate=False,enabled=False,all_pixels=False):
    """Stop at the debug output call. Only the settings singleton is synthetic."""
    for span in [(0x53459a1c,0x53459b78),(0x5366868c,0x536686b8),(0x536577f8,0x53657804)]:
        if span not in t.allowed:
            t.allowed.append(span)
    context=TEMP+0x30000
    debug,settings,source=context+0x800,context+0x3000,context+0x2000
    t.r[0]=context
    t.r[13]=STACK+0xff00
    t.write(context+0x56c,4,o)
    t.write(context+0x535,1,int(alternate))
    t.write(context+0x98,4,debug)
    t.write(debug+14,1,int(output))
    t.write(settings+261+79,1,int(enabled))
    t.write(settings+261+64,1,int(all_pixels))
    t.write(context+0x9c,4,context+0x1000)
    t.write(context+0x1000+0x38,4,source)
    pc=0x53459a1c
    while t.run(pc,(0x53657728,0x536682f8))==0x53657728:
        t.r[0]=settings
        pc=t.r[14]
    require(t.r[3]==0,'Expected Bayer debug output')
    return t.r[1]-source,t.r[2]


def diagnostic_size(t,o):
    offset,size=diagnostic_request(t,o)
    require(offset==0,'Expected synthetic source pointer')
    return size
