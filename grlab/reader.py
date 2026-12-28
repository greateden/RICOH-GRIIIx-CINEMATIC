"""Read-only GR update decoder, based on the frame format documented in
judgem00/gr3-look-editor/fwpack/grfw.py. Does not write a firmware image.
"""
import hashlib
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from struct import iter_unpack, unpack_from
from zipfile import ZipFile


def sha(b):
    return hashlib.sha256(b).hexdigest()


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def sample_manifest(clips):
    require([row['size'] for row in clips] == [[1200, 800], [1080, 1080], [1920, 1080]],
            'Unexpected sample manifest')
    return clips


def check_sequence(folder, item):
    """Check frame boundaries before trusting the historical concatenated hash."""
    w, h = item['size']
    path = folder / f'SYNTHETIC_{w}x{h}_24p'
    count = item['frames']
    require(count == 24 and item['bytes'] % count == 0, 'Unexpected sample manifest')
    length = item['bytes']//count
    frames = [path / f'CFA_{i:04d}.dng' for i in range(count)]
    require({p for p in path.iterdir() if p.suffix.lower() == '.dng'} == set(frames),
            'Unexpected sample sequence')
    digest = hashlib.sha256()
    for frame in frames:
        require(frame.is_file() and frame.stat().st_size == length, 'Unexpected sample size')
        data = frame.read_bytes()
        require(len(data) == length, 'Sample changed during read')
        digest.update(data)
    require(digest.hexdigest() == item['sha256'], 'Sample sequence differs')


def check_sum(b):
    require(len(b)%4==0,"Unaligned input")
    if sys.byteorder=="little" and memoryview(b).cast("I").itemsize==4:
        return sum(memoryview(b).cast("I")) & 0xffffffff
    return sum(v[0] for v in iter_unpack("<I",b)) & 0xffffffff


@dataclass(frozen=True)
class Model:
    name: str
    version: str
    filename: str
    project: int
    binary_size: int
    image_size: int
    bin_hash: str


GR3X = Model("GR IIIx", "1.71", "fwdc243b.bin", 0x261, 30476980, 59836420,
             "7d7e9d8173bcc8bcc8bab1df185ae66671ff2a33c870067a6f4c029c628bedc9")
GR4 = Model("GR IV", "1.21", "fwdc248b.bin", 0x27c, 38917288, 69638884,
            "bf4d6c35f6da1c16ed5f2943af570eab8fef326f7501a2b3ce5413fa55ec5c99")


def read_file(path: Path, model: Model):
    with ZipFile(path, "r") as z:
        entries = [i for i in z.infolist() if i.filename.lower()==model.filename]
        require(len(entries)==1 and entries[0].file_size==model.binary_size, "Unexpected member or length")
        data = z.read(entries[0])
    require(sha(data)==model.bin_hash, "Does not match the audited input")
    return data


def decompress(data, model):
    p, magic, kind, size, expected, _ = unpack_from("<6I",data,len(data)-24)
    project = unpack_from("<I",data,48)[0]
    require(project==model.project and p==project*65537 and magic==0xA55A5AA5 and kind==2, "Model mismatch")
    require(data[:5]==b'RICOH' and data[8:20].split(b'\0')[0].decode()==model.name, "Wrong camera")
    require(f"{data[56]}.{data[57]:02d}"==model.version, "Unexpected version")
    require(unpack_from("<2I",data,120)==(p,magic), "Header/footer mismatch")
    container_sum=check_sum(data)
    require(container_sum==0 and expected==model.image_size, "Update integrity check failed")
    stop = 128 + size
    require(stop<=len(data)-24, "Truncated data stream")
    pos = 128
    image = bytearray()
    counts = Counter()
    while pos < stop:
        require(pos+2<=stop,"Truncated frame length")
        field = int.from_bytes(data[pos:pos+2],'big')
        pos+=2
        if not field:
            break
        end = pos + (field & 32767)
        require(end<=stop, "Bad frame size")
        if field>>15:
            require(len(image)+end-pos<=expected,"Literal frame exceeds output length")
            image.extend(data[pos:end])
            pos=end
            counts["literal"] += 1
            continue
        counts["compressed"] += 1
        while pos<end:
            require(pos+2<=end,"Truncated flag word")
            flags=data[pos]*256+data[pos+1]
            pos+=2
            for bit in reversed(range(16)):
                if pos>=end:
                    break
                if not (flags & (1<<bit)):
                    require(len(image)<expected,"Literal exceeds output length")
                    image.append(data[pos])
                    pos+=1
                    continue
                require(pos+2<=end,"Truncated reference")
                lead=data[pos]
                distance=(lead>>3)*256+data[pos+1]
                pos+=2
                n=3+lead%8
                if n==10:
                    while True:
                        require(pos<end,"Truncated extension")
                        extension=data[pos]
                        pos+=1
                        n+=extension
                        if extension!=255:
                            break
                if not distance:
                    require(pos==end, "Unexpected stop marker")
                    break
                start=len(image)-distance
                require(start>=0 and len(image)+n<=expected, "Bad back reference")
                if n>distance:
                    image.extend((image[start:] * ((n+distance-1)//distance))[:n])
                else:
                    image.extend(image[start:start+n])
        require(pos==end, "Bad frame boundary")
    aligned=(pos+3)&~3
    require(pos==stop and not any(data[pos:aligned]), "Unexpected stream end")
    extra=data[aligned:-24]
    if model == GR4:
        require(len(extra)==384 and unpack_from("<I",extra)[0]==project and extra[28:34]==b"GR IV\0", "Invalid GR IV model extension")
    else:
        require(not extra,"Unexpected model extension")
    require(len(image)==expected, "Decoded length mismatch")
    image_sum=check_sum(image)
    require(image_sum==0, "Image integrity check failed")
    return bytes(image),dict(counts),container_sum,image_sum


def inspect(path, model):
    raw = read_file(path,model)
    image, counts, container_sum, image_sum = decompress(raw,model)
    summary = dict(model=model.name, version=model.version,
                   built=raw[88:112].rstrip(b'\0').decode(),
                   binary_bytes=len(raw), binary_sha256=model.bin_hash,
                   image_bytes=len(image), image_sha256=sha(image),
                   container_sum=container_sum, image_sum=image_sum,frames=counts)
    return image,summary
