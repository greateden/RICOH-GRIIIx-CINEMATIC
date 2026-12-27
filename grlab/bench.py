"""Purpose-limited A32 interpreter for the GR IIIx 1.71 video and ND experiment.
No native execution, OS, hardware models or firmware output. Only the listed
basic blocks run. All data inputs / in-flight AE states are artificial.
"""
from __future__ import annotations
from itertools import product
from .video171 import REF171, dest, loc, word, require

AE, PREFS, MODEL, SAVED, INFO = 0x10000, 0x20000, 0x30000, 0x40000, 0x50000
END = 0x11111110


class Trace:
    def __init__(self, image, movie, present=True):
        self.image=image
        self.mem={REF171.user_slot:PREFS if present else 0, MODEL+4:PREFS,
                  PREFS+0x44:movie}
        self.r=[0]*16
        self.r[14]=END
        self.z=self.gt=self.hi=False
        self.stack=[]
        self.visited=[]

    def run(self, start, stops, skip=None, osd_mocks=False):
        pc=start
        skip = skip or {}
        for _ in range(100):
            if pc in stops:
                require(not self.stack, "Unbalanced helper stack")
                return pc
            if pc in skip:
                pc=skip[pc]
                continue
            if osd_mocks and pc in (REF171.factory,REF171.user_model):
                self.r[0]=MODEL if pc==REF171.user_model else 0x9999
                pc=self.r[14]
                continue
            self.visited.append(pc)
            w=word(self.image,pc)
            cond,op=w>>28,w & 0xFFFFFFF
            allow={0:self.z, 1:not self.z, 8:self.hi, 9:not self.hi, 12:self.gt, 14:True}
            require(cond in allow,f"Unhandled condition {pc:#x}")
            here,pc=pc,pc+4
            if not allow[cond]:
                continue
            r=self.r
            kind,rn,rd,imm=op>>20,op>>16&15,op>>12&15,op&4095
            if op==0x320F000:
                continue
            if op==0x12FFF1E:
                pc=r[14]
            elif op in (0x52DE004,0x92D4002,0x92D4010):
                save={0x52DE004:None,0x92D4002:1,0x92D4010:4}[op]
                self.stack.append((save,r[save] if save else None,r[14]))
            elif op in (0x49DF004,0x8BD4002,0x8BD4010,0x8BD8010):
                reg,value,lr=self.stack.pop()
                require(reg=={0x49DF004:None,0x8BD4002:1,0x8BD4010:4,0x8BD8010:4}[op],
                        "Stack restore mismatch")
                if reg:
                    r[reg]=value
                if op in (0x49DF004,0x8BD8010):
                    pc=lr
                else:
                    r[14]=lr
            elif op>>24 in (10,11):
                if op>>24==11:
                    r[14]=pc
                pc=dest(here,w,w>>24)
            elif kind==0x30:
                r[rd]=(rn<<12)|imm
            elif kind==0x34:
                r[rd]=(r[rd]&65535)|(((rn<<12)|imm)<<16)
            elif kind in (0x59,0x5D):
                r[rd]=self.mem[r[rn]+imm]
                if kind==0x5D:
                    r[rd]&=255
            elif kind==0x5C:
                self.mem[r[rn]+imm]=r[rd]&255
            elif kind in (0x35,0x15):
                # HI compares unsigned. GT is signed for the stock length check.
                rhs=imm if kind==0x35 else r[imm]
                self.z=r[rn]==rhs
                self.hi=r[rn]>rhs
                self.gt=(r[rn]^0x80000000)>(rhs^0x80000000)
            elif kind==0x22:
                r[rd]=r[rn]^imm
            elif kind==0x26:
                r[rd]=(imm-r[rn])&0xffffffff
            elif kind==0x31:
                self.z=(r[rn]&imm)==0
            elif kind==0x3A:
                r[rd]=imm
            elif kind==0x1A:
                r[rd]=r[imm]
            elif kind==0x28:
                rot=((imm>>8)&15)*2
                v=imm&255
                r[rd]=r[rn]+(((v>>rot)|(v<<(32-rot)))&0xFFFFFFFF)
            elif op==0x1D332B2:
                r[3]=self.mem[r[3]+0x22]&65535
            elif op==0x1CC38BE:
                self.mem[r[12]+0x8e]=r[3]&65535
            else:
                raise ValueError(f"Unhandled operation {w:#x} at {here:#x}")
        raise ValueError("Trace left tested blocks")


def observe(image, *, fixed, movie, setting, saved, current, present=True,
            lock=0, flags=0, busy=0, settings_present=True, requested=None):
    t=Trace(image,movie,present)
    if requested is None:
        requested=current
    t.r[0],t.r[8]=AE,AE+0x4000
    t.mem[AE+0x428b]=int(fixed)
    t.mem.update({PREFS+0x530:setting, AE+0x5544:SAVED if settings_present else 0,
                  SAVED+0x38:saved, AE+0x562C:current, AE+0x555B:lock,
                  AE+0x5694:flags, AE+0x5690:current, AE+0x5684:busy,
                  AE+0x5558:requested, AE+0x5691:requested, AE+0x555A:0,AE+0x5559:0})
    # Execute the real choice of path, with its flag supplied by the test.
    # Skip only unrelated instructions (stack checks, other exposure fields).
    path=t.run(0x53456CE8,{0x53456D24,0x53456D98},
               {0x53456CEC:0x53456CF0,0x53456CF8:0x53456D00,0x53456D08:0x53456D10,
                0x53456D14:0x53456D20})
    require((path==0x53456D24)==fixed and t.r[7]==1,"Unexpected path selection")
    if fixed:
        t.run(0x53456D3C,{0x53456D60},{0x53456D40:loc("nd_fixed_site")})
        require(t.mem[AE+0x562C]==requested,"Fixed bookkeeping lost")
    else:
        require(settings_present,"The stock getter needs its AE settings object")
        # Real argument setup + actual 1.71 getter, not a stubbed getter.
        t.run(0x53456E00,{0x53456E14})
        require(t.visited.count(REF171.nd_getter)==1,"Stock getter must run once")
        # Omit unrelated loads/stores in the following block. Run the real
        # stock gate at 0x5366a060, which returns zero on this build.
        t.run(0x53456E5C,{0x53456D60,0x53456E88,0x53456F30,0x53456EEC},
              {0x53456E60:0x53456E6C,0x53456E74:0x53456E78,0x53456E98:0x53456EA0,
               0x53456EA4:0x53456EB4,0x53456EB8:0x53456EBC})
    require(t.r[4:6]==[AE+0x5000,AE], "AE context changed")
    require(t.mem[AE+0x5558]==t.mem[AE+0x5691], "Requested values disagree")
    require(t.mem[AE+0x5559]==t.mem[AE+0x555A], "Change flags disagree")
    return t.mem[AE+0x5558],t.mem[AE+0x555A]


def movie_checks(before, after):
    counts={"mode_selection":0,"live_mode":0,"overlay":0}
    for image,patched in [(before,False),(after,True)]:
        for movie in (0,1):
            t=Trace(image,movie)
            t.r[3]=PREFS
            pc=t.run(0x53273A2C,{0x53273A9C,0x53273A38})
            require((pc==0x53273A9C)==(movie==1 and not patched),"P selection")
            counts["mode_selection"]+=1
    for movie,mode,previous in product((0,1), (0,1,2,3,5), (0,5)):
        t=Trace(after,movie)
        t.r[0]=AE
        t.mem.update({AE+0x10:INFO,INFO+0x3a:movie,INFO+0x122:mode,INFO+0x8e:previous})
        t.run(loc('ae_call'),{REF171.frame_ae})
        require(t.r[14]==loc('ae_call')+4 and t.mem[INFO+0x8e]==(5 if movie and mode==5 else previous),
                "Unexpected per-frame mode")
        counts["live_mode"]+=1
    for movie,site in product((0,1),('osd_tv','osd_av')):
        t=Trace(after,movie)
        t.r[0],t.r[4]=AE,23
        pc=t.run(loc(site),{REF171.osd_predicate,loc(site)+4},osd_mocks=True)
        require(t.r[4]==23 and (pc,t.r[0])==((loc(site)+4,1) if movie else (REF171.osd_predicate,AE)),
                "Unexpected shutter/aperture visibility predicate")
        counts["overlay"]+=1
    return counts


def run_tests(stock,video,merged):
    counts=movie_checks(stock,merged)
    nd_counts={"settings_path":0,"fixed_path":0,"missing_ae_object_fixed":0}
    examples=[]
    for fixed in (False,True):
        for setting in (1,2):
            stale=1-int(setting==1)
            situation=dict(fixed=fixed,movie=1,setting=setting,saved=stale,current=stale)
            start=observe(video,**situation)
            result=observe(merged,**situation)
            require(start==(stale,0) and result==(1-stale,1),"Stale movie ND regression")
            examples.append(dict(path="fixed" if fixed else "settings",choice="On" if setting==1 else "Off",
                                 prior=stale,video_only=list(start),video_plus_nd=list(result)))
        for movie,present,setting,saved,current,lock,flags,busy in product(
                (0,1),(False,True),(1,2),(0,1),(0,1),(0,1),(0,1,2,4,5),(0,1)):
            args=dict(fixed=fixed,movie=movie,present=present,setting=setting,saved=saved,current=current,
                      lock=lock,flags=flags,busy=busy)
            ok=not lock and not (flags&5)
            wanted=int(setting==1) if movie and present else saved
            expected=wanted if ok else current
            flag=int(ok and not busy and current!=wanted)
            require(observe(merged,**args)==(expected,flag),f"AE mismatch {args}")
            nd_counts["fixed_path" if fixed else "settings_path"]+=1
    for movie,present,setting,current in product((0,1),(False,True),(1,2),(0,1)):
        want=int(setting==1) if movie and present else current
        result=observe(merged,fixed=True,movie=movie,present=present,setting=setting,saved=0,
                       current=current,settings_present=False)
        require(result==(want,int(want!=current)),"Missing settings object")
        nd_counts["missing_ae_object_fixed"]+=1
    return dict(nd_combinations=sum(nd_counts.values()), nd_breakdown=nd_counts,
                video_control_cases=counts, stale_examples=examples,
                observation=["requested_nd","request_flag"], actuators_simulated=False,
                continuous_recording_tested=False, full_ae_loop_tested=False)


def test_movie_guard(stock,video,direct,guarded):
    """Compare the stricter policy against the unmodified behavior of each
    branch, including stale values, mode transitions, locks, and missing data.
    """
    require(movie_checks(stock,guarded)==movie_checks(stock,direct),"Video controls differ")
    checks=dict(valid_movie=0,fallback=0,all_byte_values=0,missing_settings=0)
    for fixed in (False,True):
        for movie,present,setting,saved,current,requested,lock,flags,busy in product(
                (0,1),(False,True),(1,2),(0,1),(0,1),(0,1),(0,1),(0,1,2,4,5),(0,1)):
            args=dict(fixed=fixed,movie=movie,present=present,setting=setting,saved=saved,current=current,
                      requested=requested,lock=lock,flags=flags,busy=busy)
            actual=observe(guarded,**args)
            if movie and present:
                wanted=int(setting==1)
                locked=bool(lock or flags&5)
                expected=(requested,0) if locked else (wanted,int(not busy and current!=wanted))
                require(actual==expected==observe(direct,**args), f"Valid movie state {args}")
                checks["valid_movie"]+=1
            else:
                require(actual==observe(video,**args)==observe(stock,**args), f"Fallback {args}")
                checks["fallback"]+=1
        for setting,saved,current in product(range(256),(0,1),(0,1)):
            args=dict(fixed=fixed,movie=1,present=True,setting=setting,saved=saved,current=current)
            if setting in (1,2):
                wanted=int(setting==1)
                expected=(wanted,int(current!=wanted))
            else:
                expected=observe(stock,**args)
            require(observe(guarded,**args)==expected, f"Invalid setting {args}")
            checks["all_byte_values"]+=1
    for movie,present,setting,current in product((0,1),(False,True),(1,2),(0,1)):
        args=dict(fixed=True,movie=movie,present=present,setting=setting,saved=0,current=current,
                  settings_present=False)
        wanted=int(setting==1) if movie and present else current
        require(observe(guarded,**args)==(wanted,int(current!=wanted)), "Absent settings")
        checks["missing_settings"]+=1
    example=dict(fixed=True,movie=0,setting=1,saved=1,current=0)
    note={k:list(observe(img,**example)) for k,img in
          (("stock",stock),("video_only",video),("direct",direct),("movie_only",guarded))}
    require(note["stock"]==note["movie_only"]==[0,0] and note["direct"]==[1,1],"Still case")
    return dict(test_cases=sum(checks.values()),tests=checks,still_example=note)
