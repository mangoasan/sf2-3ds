"""Files of the port with data of the original game: one header, checksums, the same bytes for the same input.

write(path, type, version, payload) puts the header of engine/include/sf2/data_tree.h in front of a payload;
tree(element) turns an XML element into the payload of a TREE file, sf2_tree_open reads it on the console.
"""
import re
import struct
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

TREE_VERSION = 1


def pack(kind, version, payload):
    kind = kind.encode()
    if len(kind) != 4:
        raise ValueError('a file type has four letters')
    return struct.pack('<4s4s3I12x', b'SF2D', kind, version, len(payload), zlib.crc32(payload)) + payload


def write(path, kind, version, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = pack(kind, version, payload)
    path.write_bytes(data)
    return data


class Strings:
    def __init__(self):
        self.at, self.data = {'': 0}, bytearray(b'\0')

    def __call__(self, text):
        if text not in self.at:
            raw = text.encode()
            if b'\0' in raw:
                raise ValueError('a zero inside of a string')
            self.at[text] = len(self.data)
            self.data += raw + b'\0'
        return self.at[text]


def tree(root):
    """Comments are left out, the text of an element without the spaces around it."""
    strings, nodes, attributes = Strings(), [], []

    def add(element, parent):
        n = len(nodes)
        nodes.append(None)
        first = len(attributes)
        for name, value in element.attrib.items():
            attributes.append((strings(name), strings(value)))
        tag, text = strings(element.tag), strings((element.text or '').strip())
        for child in element:
            if isinstance(child.tag, str):
                add(child, n)
        nodes[n] = (tag, text, first, len(nodes), parent)

    add(root, 0xffffffff)
    nodes.append((0, 0, len(attributes), 0, 0))
    out = struct.pack('<3I', len(nodes) - 1, len(attributes), len(strings.data))
    out += b''.join(struct.pack('<5I', *n) for n in nodes) + b''.join(struct.pack('<2I', *a) for a in attributes)
    return out + bytes(strings.data)


def write_tree(path, root):
    return write(path, 'TREE', TREE_VERSION, tree(root))


def load_xml(path):
    """The root of an XML table; a file with several roots (usersDefault.xml) gets <Document> around them."""
    text = Path(path).read_text(encoding='utf-8-sig')
    try:
        return ET.fromstring(text.encode())
    except ET.ParseError:
        return ET.fromstring(('<Document>' + re.sub(r'<\?xml.*?\?>', '', text) + '</Document>').encode())


def write_words(path, words):
    strings = Strings()
    rows = [(strings(k), strings(v)) for k, v in sorted(words.items(), key=lambda kv: kv[0].encode())]
    return write(path, 'WORD', 1, struct.pack('<2I', len(rows), len(strings.data)) + b''.join(struct.pack('<2I', *r) for r in rows) + bytes(strings.data))


def write_mp3(path, rate, frames, data):
    """MUSC 2: rate, channels, frames, bytes, then the MP3 of the game as it is. The console decodes it while it plays."""
    return write(path, 'MUSC', 2, struct.pack('<4I', rate, 2, frames, len(data)) + data)


def write_music(path, rate, samples):
    """MUSC: rate, channels, frames, 0, then 16-bit stereo samples. The console streams it."""
    return write(path, 'MUSC', 1, struct.pack('<4I', rate, 2, len(samples) // 4, 0) + samples)
