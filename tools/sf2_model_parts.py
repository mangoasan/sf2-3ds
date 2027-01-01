#!/usr/bin/env python3
"""model/<name>.sf2 (PART): one model file of the original, names not resolved, for engine/src/model_join.c.

The reading of every field is the one of sf2_model_assets.compile_model_scene; tools/verify-model-join.py compares the joined parts with it.
"""
import struct
from pathlib import Path

import sf2_data_files as D
from sf2_model_assets import _boolean, edge_names, scene_root

VERSION = 1


def compile_part(path):
    root = scene_root(path.read_bytes())
    if root.tag != 'Scene':
        raise ValueError(f'expected Scene in {path}')
    strings, pairs, ids = bytearray(), [], {}

    def word(value):
        if value not in ids:
            data = value.encode('ascii')
            ids[value] = len(pairs)
            pairs.append((len(strings), len(data)))
            strings.extend(data)
        return ids[value]

    def floats(element, keys):
        return [float(element.get(k, '0')) for k in keys]

    nodes, links, edges, capsules, triangles = [], [], [], [], []
    for node in list(root.find('Nodes') if root.find('Nodes') is not None else []):
        kind = {'Node': 0, 'CenterOfMass': 1, 'MacroNode': 2}[node.attrib['Type']]
        count, first = int(node.get('NodesCount', '0')) if kind else 0, len(links)
        for i in range(1, count + 1):
            links.append(struct.pack('<If', word(node.attrib[f'ChildNode{i}']), float(node.get(f'LCC{i}', '0')) if kind == 2 else 0.0))
        flags = [_boolean(node.get(k, '0')) for k in ('Fixed', 'Visible', 'Shock', 'Collisible', 'Weak', 'Cloth')]
        nodes.append(struct.pack('<5I5f6B18x', word(node.tag), 0, kind, first, count, *floats(node, ('X', 'Y', 'Z', 'Mass', 'Attenuation')), *flags))
    for edge in root.findall('Edges/*'):
        edges.extend([struct.pack('<8I4f4I', word(name), 0, word(edge.attrib['End1']), word(edge.attrib['End2']), {'Edge': 0, 'Muscle': 1}[edge.attrib['Type']],
                                 {'': 0xffffffff, 'None': 0, 'Blade': 1}[edge.get('SubType', '')], int(edge.get('Collisible', '0')),
                                 _boolean(edge.get('Blood', '0')) | _boolean(edge.get('Shock', '0')) << 1, *floats(edge, ('Length', 'Radius', 'Margin1', 'Margin2')),
                                 word(edge.get('BodyPart', '')), 0, word(edge.get('Defense', '')), 0)
                      for name in edge_names(edge)])      # 0x4a4924c8
    for fig in root.findall('Figures/*'):
        if fig.get('Type') == 'Capsule':
            capsules.append(struct.pack('<3I4fI', word(fig.tag), 0, word(fig.get('Edge', '')), *floats(fig, ('Radius1', 'Radius2', 'Margin1', 'Margin2')), 0))
        elif fig.get('Type') == 'Triangle':
            triangles.append(struct.pack('<5I', word(fig.tag), 0, *(word(fig.get(f'Node{i}', '')) for i in (1, 2, 3))))
    head = struct.pack('<8I', len(pairs), len(nodes), len(edges), len(links), len(capsules), len(triangles), len(strings), 0)
    return head + b''.join(struct.pack('<2I', *p) for p in pairs) + b''.join(nodes + edges + links + capsules + triangles) + bytes(strings)


def write_part(path, source):
    return D.write(path, 'PART', VERSION, compile_part(source))


def prepare(destination, models):
    """model/<name>.sf2 for every name that can be read. Returns the sizes and the names that cannot, with the reason."""
    from sf2_fight_weapons_oracle import game_file
    sizes, missing = {}, {}
    for name in sorted({m.lower() for m in models}):
        path = game_file(f'assets/models/{name}.xml')
        if path is None:
            missing[name] = 'no file'
            continue
        try:
            sizes[name] = len(write_part(Path(destination) / f'romfs/model/{name}.sf2', path))
        except (ValueError, KeyError) as e:
            missing[name] = f'{type(e).__name__}: {e}'.replace(str(path.parent) + '/', '')
    return sizes, missing
