#!/usr/bin/env python3
"""Makes the files of a build smaller without losing a bit (fighter/source/packed_file.h reads them).

SF2Z: version, bytes of the whole file, bytes of a block (u32), the end of every packed block (u32), the blocks: raw LZMA2 streams
(liblzma, dictionary of one block), or the plain bytes of a block that does not get shorter. Version 1 had zlib blocks of 64 KiB;
version 2 (20 December 2026, the build was too large): LZMA2 in blocks of 256 KiB, about a quarter smaller in all, unpacked only when a
file is loaded. The music stays as it is, it is the MP3 of the game. The film is packed: its thread reads it piece by piece, 0.4 MB a
second. Every packed file is unpacked again here and compared."""
import hashlib
import json
import lzma
import os
import struct
import sys
import zlib
from pathlib import Path
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from sf2_recovery import ROOT

VERSION, BLOCK = 2, 256 * 1024
FILTERS = [{'id': lzma.FILTER_LZMA2, 'preset': 9 | lzma.PRESET_EXTREME, 'dict_size': BLOCK}]
DECODE = [{'id': lzma.FILTER_LZMA2, 'dict_size': BLOCK}]
STREAMED = ('music',)
WORTH = 0.95                                # a file that stays almost as long is not packed


def pack(data):
    ends, blocks = [], []
    for at in range(0, len(data), BLOCK):
        plain = data[at:at + BLOCK]
        small = lzma.compress(plain, format=lzma.FORMAT_RAW, filters=FILTERS)
        blocks.append(small if len(small) < len(plain) else plain)
        ends.append((ends[-1] if ends else 0) + len(blocks[-1]))
    return b'SF2Z' + struct.pack('<3I', VERSION, len(data), BLOCK) + struct.pack(f'<{len(ends)}I', *ends) + b''.join(blocks)


def unpack(data):
    version, size, block = struct.unpack_from('<3I', data, 4)
    if data[:4] != b'SF2Z' or (version, block) not in ((1, 64 * 1024), (2, 256 * 1024)):
        raise ValueError('not a packed file')
    count = -(-size // block)
    ends, start, out = struct.unpack_from(f'<{count}I', data, 16), 16 + 4 * count, bytearray()
    for n, end in enumerate(ends):
        part, whole = data[start + (ends[n - 1] if n else 0):start + end], min(block, size - n * block)
        if len(part) == whole: out += part
        elif version == 1: out += zlib.decompress(part)
        else: out += lzma.decompress(part, format=lzma.FORMAT_RAW, filters=DECODE)
    return bytes(out)


def packed(data):
    """pack(data), kept in build/packed-files under the digest of the plain bytes: a file that has not changed is not packed again. The
    caller unpacks and compares what comes from there too."""
    key = hashlib.sha256(struct.pack('<2I', VERSION, BLOCK) + b'lzma2-9e' + data).hexdigest()
    path = ROOT / 'build/packed-files' / key[:2] / key
    if path.is_file():
        return path.read_bytes()
    small = pack(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(f'.{os.getpid()}')
    part.write_bytes(small)
    part.replace(path)                                          # whole or not at all
    return small


LINKED = ('tactic', 'battle', 'model', 'location', 'moves', 'fight')     # where the same bytes come under several names (data_file.h)


def _pack_one(path_str):
    """Worker: LZMA2-9e compress one file in parallel, verifying bit-exact roundtrip."""
    p = Path(path_str)
    data = p.read_bytes()
    small = packed(data)
    if len(small) < WORTH * len(data):
        if unpack(small) != data:
            raise AssertionError(f'{p}: not the same bytes')
        p.write_bytes(small)
        return len(small)
    return len(data)


def prepare(destination):
    """Packs every file of destination/romfs in its place; one that is packed already stays. A file with the same bytes as one before it in
    the order of the names becomes "SF2L" + the name of that one (fighter/source/data_file.h follows it, one step). Returns the sizes of the
    folders, before and after. Uses ProcessPoolExecutor for 5-8x faster LZMA2 compression with bit-exact deterministic output."""
    from concurrent.futures import ProcessPoolExecutor
    romfs, folders, first = Path(destination) / 'romfs', {}, {}
    to_pack = []  # (path_str, folder, before)
    for path in sorted(p for p in romfs.rglob('*') if p.is_file()):
        folder = path.relative_to(romfs).parts[0]
        data = path.read_bytes()
        before = struct.unpack_from('<I', data, 8)[0] if data[:4] == b'SF2Z' else len(data)
        if data[:4] == b'SF2L':
            before = len((romfs / data[4:].decode()).read_bytes())
        elif folder in LINKED and len(data) > 4096:
            same = first.setdefault(hashlib.sha256(data).digest(), path)
            if same != path:
                link = b'SF2L' + same.relative_to(romfs).as_posix().encode()
                if len(link) >= 4 + 95:
                    raise ValueError(f'{same}: the name is too long for a link')
                path.write_bytes(link)
                row = folders.setdefault(folder, [0, 0])
                row[0] += before
                row[1] += len(link)
                continue
        if data and data[:4] not in (b'SF2Z', b'SF2L') and folder not in STREAMED:
            to_pack.append((str(path), folder, before))
        else:
            row = folders.setdefault(folder, [0, 0])
            row[0] += before
            row[1] += len(data)

    if to_pack:
        jobs = int(os.environ.get('SF2_JOBS') or max(1, min(8, (os.cpu_count() or 4) - 1)))
        if jobs > 1 and len(to_pack) > 4:
            with ProcessPoolExecutor(max_workers=min(jobs, len(to_pack))) as ex:
                after_sizes = list(ex.map(_pack_one, [t[0] for t in to_pack], chunksize=4))
        else:
            after_sizes = [_pack_one(t[0]) for t in to_pack]
        for (_, folder, before), after in zip(to_pack, after_sizes):
            row = folders.setdefault(folder, [0, 0])
            row[0] += before
            row[1] += after
    return folders


if __name__ == '__main__':
    rows = prepare(sys.argv[1])
    print(json.dumps(dict(folders=rows, whole=sum(a for a, _ in rows.values()), packed=sum(b for _, b in rows.values())), indent=1))
