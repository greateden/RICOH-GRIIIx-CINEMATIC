"""GR IIIx optics lab. Builds a temporary, non-installable comparison in memory.
Functional port of the manual video groups in judgem00/gr3-look-editor,
core/src/video.rs (MIT, see NOTICE). No file or device output.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from struct import pack, unpack_from
import json
from .reader import sha, require, GR3X

BIAS = 0x52FEF790
STOCK_DECODED = "3d91125318fb3c1dd19012292dd99b5053139302b05f1d9d1bfe22d620e046ac"
EXPECTED_TEMPLATE = "306610ded34cd7849658e84b02e24e888a453e23b462deb54664800393cdb53a"
DIRECT = "3cabffde002c73160d259ee400f63d7657f2d48e7ff1aef68fc0102384ba8681"
GUARDED = "8831fa11830af375e09d0d20efc8e61ffd7dd0d183afe835a990a703342a4352"
_table = Path(__file__).with_name("regions.json").read_bytes()
require(sha(_table.replace(b"\r\n",b"\n"))=="6f1dcc5f1f041b4740701b5087f1bf8f58dd17944fc03dfe66f8323409c4c06c",
        "Unexpected region profile")
MAP = json.loads(_table)
NAMES = tuple(MAP)
ND = NAMES[-4:]
VIDEO = NAMES[:-4]


@dataclass(frozen=True)
class References:
    factory: int
    user_model: int
    movie_flag: int
    osd_predicate: int
    frame_ae: int
    user_slot: int
    nd_getter: int


REF160 = References(0x5320AD88, 0x5320B31C, 0x53243E40, 0x5317904C,
                    0x53472E30, 0x55063F34, 0x5356C688)
REF171 = References(0x5320D160, 0x5320D6F4, 0x532465C8, 0x5317A1C0,
                    0x53475870, 0x55064204, 0x5356F1F0)


def loc(name, version=171):
    require(version in (160, 171), "Unknown reference")
    return int(MAP[name][int(version == 171)], 16)


def read(image, va, size):
    pos = va - BIAS
    require(0 <= pos and pos + size <= len(image), "Outside decoded image")
    return image[pos:pos+size]


def word(image, va):
    return unpack_from("<I", read(image, va, 4))[0]


def branch(pc, dst, link=True):
    distance = dst - pc - 8
    require(distance % 4 == 0 and -(1<<25) <= distance < (1<<25), "Branch range")
    return (0xEB000000 if link else 0xEA000000) | ((distance // 4) & 0xFFFFFF)


def dest(pc, w, kind=0xEB):
    require(w >> 24 == kind, f"Branch kind at {pc:#x}")
    return pc + 8 + int.from_bytes(pack('<I', w)[:3], "little", signed=True) * 4


def literal(reg, n):
    def half(code, part):
        return code | (reg << 12) | ((part & 0xF000) << 4) | (part & 4095)
    return half(0xE3000000, n), half(0xE3400000, n >> 16)


def as_bytes(*ops):
    return pack("<" + "I"*len(ops), *ops)


def assemble(version):
    """Two independent layouts. 160 is only for matching the upstream table.
    All addresses and operands for 171 are separately validated in preflight.
    """
    a = {k: loc(k, version) for k in NAMES}
    ref = REF171 if version == 171 else REF160
    nop = as_bytes(0xE320F000)
    out = dict(manual=nop, bitrate=as_bytes(0xE30A3410),
               dial1=nop, dial2=as_bytes(0xEA00000E), dial3=nop)
    v = a["mlive7"]
    # Carry M over into the per-frame AE state only for movies in M.
    out["mlive7"] = as_bytes(0xE590C010, 0xE5DC303A, 0xE3530000, 0x0A000003,
                            0xE28C3C01, 0xE1D332B2, 0xE3530005, 0x01CC38BE,
                            branch(v+32, ref.frame_ae, False))
    o = a["osd"]
    out["osd"] = as_bytes(0xE92D4010, 0xE1A04000,
                          branch(o+8, ref.factory), branch(o+12, ref.user_model),
                          branch(o+16, ref.movie_flag), 0xE3500001, 0x03A00001,
                          0x08BD8010, 0xE1A00004, 0xE8BD4010,
                          branch(o+40, ref.osd_predicate, False))
    # Fixed exposure. Preserve original bookkeeping, respect request locks,
    # fall back to the AE object in stills and when no user data is available.
    slot = literal(0, ref.user_slot)
    out["nd_fixed"] = as_bytes(
        0xE52DE004, 0xE5C4162C, 0xE5D4355B, 0xE3530000, 0x1A00001C,
        0xE5943694, 0xE3130005, 0x1A000019, *slot, 0xE5900000,
        0xE3500000, 0x0A000006, 0xE5D03044, 0xE3530001, 0x1A000003,
        0xE5D02530, 0xE3520001, 0x13A02000, 0xEA000003, 0xE5940544,
        0xE3500000, 0x0A00000A, 0xE5D02038, 0xE5C42558, 0xE5C42691,
        0xE5D43690, 0xE1520003, 0x0A000004, 0xE5D43684, 0xE3530000,
        0x03A03001, 0x05C4355A, 0x05C43559, 0xE49DF004)
    # Ordinary path. Call the model-specific stock getter before substituting
    # On/Off for a stale movie setting. Original movie policy covers P/Av/Tv too.
    out["nd_get"] = as_bytes(
        0xE92D4002, branch(a["nd_get"] + 4, ref.nd_getter), 0xE8BD4002,
        *slot, 0xE5900000, 0xE3500000, 0x012FFF1E, 0xE5D03044, 0xE3530001,
        0x112FFF1E, 0xE5D03530, 0xE3530001, 0x13A03000, 0xE5C13000, 0xE12FFF1E)
    for site, routine in (("osd_tv","osd"), ("osd_av","osd"), ("ae_call","mlive7"),
                          ("nd_fixed_site","nd_fixed"), ("nd_get_site","nd_get")):
        out[site] = as_bytes(branch(a[site], a[routine]))
    require(set(out) == set(NAMES), "Missing component")
    return out


def fingerprint(layout, version):
    return sha(b''.join(pack('<II', loc(k,version), len(layout[k])) + layout[k]
                        for k in NAMES))


def check_reference():
    old = assemble(160)
    require(fingerprint(old, 160) == EXPECTED_TEMPLATE, "Look Editor template mismatch")
    require(len(MAP)==14 and ND==("nd_fixed","nd_fixed_site","nd_get","nd_get_site"),
            "Section ordering changed")
    return EXPECTED_TEMPLATE


def preflight(stock):
    require(len(stock) == GR3X.image_size and sha(stock) == STOCK_DECODED, "Only GR IIIx 1.71 stock")
    require(read(stock, 0x53000000-16, 4) == b'RTOS', "RTOS layout")
    check_reference()
    entries = {}
    cursor = 0
    for name in sorted(MAP, key=loc):
        old, new = loc(name,160), loc(name)
        length, ref_hash, new_hash = MAP[name][2:]
        require(new >= cursor and (new | length) % 4 == 0 and length>0, "Overlap or alignment")
        cursor = new + length
        require(sha(read(stock,new,length))==new_hash, "Unexpected 1.71 site " + name)
        entries[name] = dict(same_at_old_location=sha(read(stock,old,length))==ref_hash,
                             same_at_new_location=new_hash==ref_hash, measured_shift=new-old)
    # A few semantic anchors outside the 14 regions are just as important.
    r = REF171
    for pc, target in [(loc("ae_call"), r.frame_ae), (loc("nd_get_site"), r.nd_getter),
                       (loc("osd_tv"), r.osd_predicate), (loc("osd_av"), r.osd_predicate),
                       (loc("dial1")-8, r.movie_flag), (loc("dial2")-8, 0x5326E93C),
                       (loc("dial3")-8, 0x5326E93C), (0x5336A774, r.factory),
                       (0x5336A778, r.user_model), (0x5336A77C, 0x53247BCC),
                       (0x5330BFBC,0x53255F0C), (0x5330BFD4,0x53255F0C), (0x53456EC0,0x5366A060)]:
        require(dest(pc, word(stock, pc)) == target, f"Unexpected stock call {pc:#x}")
    require(dest(loc("manual"),word(stock,loc("manual")),10)==0x53273A9C,
            "Unexpected movie program branch")
    for pc, ops in [
        (0x53273A2C,(0xE5D32044,0xE3520001)), (0x53273A9C,(0xE3A00000,)),
        (0x53273A38,(0xE5D34142,)), (0x5320D714,literal(0,r.user_slot-4)),
        (0x5320D730,literal(0,r.user_slot-4)), (r.movie_flag,(0xE5903004,0xE5D30044,0xE12FFF1E)),
        (0x53247BCC,(0xE5903004,0xE5D30530,0xE12FFF1E)),
        (0x53255F28,(0xE5DC5530,0xE5CC4530)), (0x53255F40,(0xE5DC3044,0xE3530001)),
        (0x5330BFB8,(0xE3A01002,)), (0x5330BFD0,(0xE3A01001,)),
        (0x53456D04,(0xE3A07001,)), (0x5366A060,(0xE3A00000,0xE12FFF1E)), (0x53456E00,(0xE5940544,0xE2851C56,0xE1A02007,0xE281102C)),
        (r.nd_getter,(0xE3520000,0xC5D03038,0xC5C13000,0xE12FFF1E)),
        (0x53456E5C,(0xE5D4155B,)), (0x53456E70,(0xE5D47690,)),
        (0x53456E7C,(0xE5943694,0xE3130005)), (0x53456EA0,(0xE5D4262C,)),
        (0x53456EB4,(0xE5C42558,)), (0x53456EBC,(0xE5C42691,)),
        (0x53456ED8,(0xE5D43684,)), (0x53456EE4,(0x05C4355A,0x05C43559)),
        (0x53493D50,(0xE1C018BE,)), (0x534941AC,(0xE3003122,0xE18010B3))]:
        require(read(stock,pc,4*len(ops))==as_bytes(*ops), f"Field check failed {pc:#x}")
    require(read(stock,0x53B27318,8)==b'On\0\0Off\0', "ND labels")
    return entries


def compare_ranges(previous, after, names, layout):
    """Prove that every byte outside the given windows is unchanged."""
    require(len(previous)==len(after)==GR3X.image_size, "Unexpected size")
    start = changed = 0
    for name in sorted(names, key=loc):
        p = loc(name)-BIAS
        q = p+len(layout[name])
        require(start<=p and previous[start:p]==after[start:p], "Stray change before "+name)
        require(after[p:q]==layout[name], "Substitution mismatch at "+name)
        changed += sum(x != y for x,y in zip(previous[p:q],after[p:q]))
        start = q
    require(previous[start:]==after[start:], "Stray change at end")
    return changed


def apply_group(stock, source, names, layout):
    """Compare with the pinned stock image, then substitute on a private copy.
    This deliberately leaves the original checksum untouched. Bench use only.
    """
    require(names in (VIDEO, ND), "Only complete reviewed groups")
    require(len(stock)==len(source)==GR3X.image_size and sha(stock)==STOCK_DECODED,
            "Wrong source or length")
    require(fingerprint(layout,171) in (DIRECT, GUARDED),
            "Unexpected 1.71 component fingerprint")
    if names == VIDEO:
        require(stock==source, "Base must be untouched stock")
    else:
        for k in VIDEO:
            require(read(source,loc(k),len(layout[k]))==layout[k], "Unexpected video base: "+k)
    windows=[]
    end=0
    for name in sorted(names,key=loc):
        n, digest = MAP[name][2], MAP[name][4]
        start=loc(name)-BIAS
        require(end<=start and start+n<=len(source)-4 and len(layout[name])==n, "Layout")
        end=start+n
        require(sha(stock[start:end])==digest and source[start:end]==stock[start:end],
                "Collision at "+name)
        windows.append((start,end,layout[name]))
    result=bytearray(source)
    for p,q,value in windows:
        result[p:q]=value
    return bytes(result)


def check_links(merged):
    r=REF171
    a=loc("osd")
    edges=[(loc("ae_call"),loc("mlive7"),0xEB),
           (loc("mlive7")+32,r.frame_ae,0xEA),
           (loc("osd_tv"),a,0xEB),(loc("osd_av"),a,0xEB),
           (a+8,r.factory,0xEB),(a+12,r.user_model,0xEB),
           (a+16,r.movie_flag,0xEB),(a+40,r.osd_predicate,0xEA),
           (loc("nd_fixed_site"),loc("nd_fixed"),0xEB),
           (loc("nd_get_site"),loc("nd_get"),0xEB),
           (loc("nd_get")+4,r.nd_getter,0xEB)]
    for pc,target,op in edges:
        require(dest(pc,word(merged,pc),op)==target, f"Unexpected call {pc:#x}")
    return len(edges)


def experiment(stock):
    sites=preflight(stock)
    code=assemble(171)
    video=apply_group(stock, stock, VIDEO, code)
    merged=apply_group(stock, video, ND, code)
    stats=dict(reference_template_sha256=EXPECTED_TEMPLATE,
               candidate_template_sha256=fingerprint(code,171),
               original_positions_matching=sum(e["same_at_old_location"] for e in sites.values()),
               nd_original_positions_matching=sum(sites[n]["same_at_old_location"] for n in ND),
               inspected_regions=sites,
               video_bytes_changed=compare_ranges(stock,video,VIDEO,code),
               nd_bytes_changed=compare_ranges(video,merged,ND,code),
               nd_window_bytes=sum(len(code[n]) for n in ND),
               video_and_nd_bytes_changed=compare_ranges(stock,merged,NAMES,code),
               checked_destinations=check_links(merged),
               changes_outside_nd_vs_video=0, simulation_only=True,
               cinema_log_merged=False, camera_tested=False, packed=False)
    return video,merged,stats


def movie_only():
    """Variant for the 1.71 bench. Intervene only for a known movie value.
    Fixed branch: leave the original bookkeeping alone in still mode, during
    initialization, or for any value other than 1 and 2. Getter: same policy,
    retaining the original read. No new code space or extra fields required.
    """
    code=assemble(171)
    fixed=list(unpack_from("<35I",code["nd_fixed"]))
    end=34
    def exit_when(index,cond):
        # All local helper branches are forward, to the existing return.
        return (cond<<28) | 0x0A000000 | (end-index-2)
    fixed[12]=exit_when(12,0)                 # missing user data
    fixed[15]=exit_when(15,1)                 # not a movie
    fixed[17:24]=[0xE2622002,0xE3520001,     # unsigned (2-setting) <= 1
                  exit_when(19,8)]+[0xE320F000]*4
    code["nd_fixed"]=as_bytes(*fixed)
    getter=list(unpack_from("<16I",code["nd_get"]))
    getter[12:15]=[0xE2633002,0xE3530001,0x95C13000]  # conditional byte store
    code["nd_get"]=as_bytes(*getter)
    return code
