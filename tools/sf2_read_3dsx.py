#!/usr/bin/env python3
"""The romfs of a finished build back as a folder: sf2_read_3dsx.py FILE.3dsx FOLDER. For checks that read the files of a build
(tools/verify-item-files.py) and for a build of the application alone, without the preparation of the data. A 3dsx holds the third level of a
RomFS as it is: a head of ten numbers, the tables of the folders and of the files, the bytes."""
import struct
import sys
from pathlib import Path

NONE = 0xffffffff


def files(data):
    """(path, bytes) of every file."""
    at = struct.unpack_from('<I', data, 0x28)[0]                # the extended head: SMDH, its size, RomFS
    head, _, _, folders, _, _, _, rows, _, content = struct.unpack_from('<10I', data, at)
    if head != 0x28: raise ValueError('no RomFS of a 3dsx')
    text = lambda a: data[a + 4:a + 4 + struct.unpack_from('<I', data, a)[0]].decode('utf-16-le')
    todo = [(0, '')]
    while todo:
        offset, path = todo.pop()
        a = at + folders + offset
        _, _, child, row = struct.unpack_from('<4I', data, a)
        while row != NONE:
            f = at + rows + row
            _, following, begin, size = struct.unpack_from('<2I2Q', data, f)
            yield path + text(f + 28), data[at + content + begin:at + content + begin + size]
            row = following
        while child != NONE:
            f = at + folders + child
            todo.append((child, path + text(f + 20) + '/'))
            child = struct.unpack_from('<I', data, f + 4)[0]


if __name__ == '__main__':
    folder, count = Path(sys.argv[2]), 0
    for name, content in files(Path(sys.argv[1]).read_bytes()):
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        count += 1
    print(count, 'files')
