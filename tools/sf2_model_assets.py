"""Compile multi-file original SF2 ModelScene XML sets into portable SFM1."""

import hashlib
import re
import struct
import xml.etree.ElementTree as ET


def scene_root(data):
    """Some files of the original write an attribute twice with the same value (head_lynx.xml): once is enough."""
    def once(tag):
        seen = {}
        for name, value in re.findall(rb'([\w.:-]+)\s*=\s*("[^"]*")', tag[0]):
            if seen.setdefault(name, value) != value:
                raise ValueError(f'two values of {name.decode()} in {tag[0][:80]!r}')
        for name, value in seen.items():
            pattern = rb'\s' + re.escape(name) + rb'\s*=\s*' + re.escape(value)
            first = re.search(pattern, tag[0])
            tag = [tag[0][:first.end()] + re.sub(pattern, b'', tag[0][first.end():])]
        return tag[0]
    try:
        return ET.fromstring(data)
    except ET.ParseError as e:
        if 'duplicate attribute' not in str(e):
            raise
        return ET.fromstring(re.sub(rb'<[\w.:-]+\s[^<>]*>', once, data))


def _boolean(value):
    return int(bool(value) and value[0] in "1yYtT")


def edge_names(edge):
    """0x4a4924c8: the names of the edges one element makes. An empty Iterations is 0 (0x4a238160), and such an edge is not made at all
    (WSF1-Edge2_1 of weapon_super_fans)."""
    return [edge.tag + (f'CI{k}' if k else '') for k in range(int(edge.get('Iterations', '1') or '0'))]


def compile_model_scene(paths, primary_name="NPivot"):
    """Compile an ordered list of original model XML Paths into SFM1 bytes.

    Matches FUN_4a493134:
      - skips empty model sentinel 'assets/models/.xml' (or None)
      - loads Nodes -> MacroNodes -> Edges -> Capsules -> Triangles per file
      - records skeleton_node_count (+0xe0) after the first file with nodes
      - resolves Capsule Edge by first-match across edges loaded so far (4a49c61c)
      - resolves Triangle Node1..3 by first-match across nodes loaded so far (4a49c3f0)
      - resolves primary_node (+0x00) by primary_name (4a49c99c, 'NPivot')
    """
    nodes, edges, links, capsules, triangles = [], [], [], [], []
    strings, string_ids = bytearray(), {}
    node_names = {}
    edge_first_index = {}
    skeleton_node_count = 0
    com_first_link = 0
    com_link_count = 0
    source_hash = hashlib.sha256()

    def text(value):
        encoded = value.encode("utf-8")
        if any(b >= 128 for b in encoded):
            raise ValueError(f"non-ASCII identifier: {value!r}")
        if value not in string_ids:
            string_ids[value] = (len(strings), len(encoded))
            strings.extend(encoded)
        return string_ids[value]

    def end_of(value):
        """The node of an edge, or SF2_SCENE_OUTSIDE: 0x4a49c47c looks for a name that is not here in the scene of the parent."""
        if value in node_names:
            return node_names[value]
        offset, length = text(value)
        if length > 0x7f or offset > 0xffffff:
            raise ValueError(f"no room for the outside node {value}")
        return 0x80000000 | length << 24 | offset

    for path in paths:
        if path is None:
            continue
        data = path.read_bytes()
        source_hash.update(path.name.encode("utf-8") + b"\0" + data)
        root = scene_root(data)
        if root.tag != "Scene":
            raise ValueError(f"expected Scene in {path}")

        # 1. Nodes (FUN_4a49238c -> FUN_4a491234 + FUN_4a49ca24)
        source_nodes = list(root.find("Nodes") or [])
        base_node_index = len(nodes)
        for offset, node in enumerate(source_nodes):
            if node.tag in node_names:
                raise ValueError(f"duplicate node name {node.tag!r} in {path}")
            node_names[node.tag] = base_node_index + offset

        for node in source_nodes:
            kind = {"Node": 0, "CenterOfMass": 1, "MacroNode": 2}[node.attrib["Type"]]
            count = int(node.get("NodesCount", "0")) if kind else 0
            first = len(links)
            if kind == 1:
                # CenterOfMass links accumulate into scene+0x28
                if com_link_count == 0:
                    com_first_link = first
                elif com_first_link + com_link_count != first:
                    raise ValueError("non-contiguous COM links")
                for i in range(1, count + 1):
                    links.append(struct.pack("<If", node_names[node.attrib[f"ChildNode{i}"]], 0.0))
                com_link_count += count
            elif kind == 2:
                for i in range(1, count + 1):
                    links.append(struct.pack(
                        "<If",
                        node_names[node.attrib[f"ChildNode{i}"]],
                        float(node.get(f"LCC{i}", "0")),
                    ))
            values = [float(node.get(key, "0")) for key in ("X", "Y", "Z", "Mass", "Attenuation")]
            flags = [_boolean(node.get(key, "0")) for key in
                     ("Fixed", "Visible", "Shock", "Collisible", "Weak", "Cloth")]
            nodes.append(struct.pack("<5I5f6B18x", *text(node.tag), kind, first, count, *values, *flags))

        if skeleton_node_count == 0 and len(nodes) > 0:
            skeleton_node_count = len(nodes)

        # 2. Edges (FUN_4a4924c8 -> FUN_4a48f2a8)
        for edge in root.findall("Edges/*"):
            # 0x4a4924c8 makes the whole edge Iterations times, the later ones as <name>CI1, CI2...: the physics pulls it so many times in a pass.
            names = edge_names(edge)
            kind = {"Edge": 0, "Muscle": 1}[edge.attrib["Type"]]
            subtype = {"": 0xffffffff, "None": 0, "Blade": 1}[edge.get("SubType", "")]
            values = [float(edge.get(key, "0")) for key in ("Length", "Radius", "Margin1", "Margin2")]
            flags = _boolean(edge.get("Blood", "0")) | (_boolean(edge.get("Shock", "0")) << 1)
            edge_idx = len(edges)
            if edge.tag not in edge_first_index:
                edge_first_index[edge.tag] = edge_idx
            edges.extend([struct.pack(
                "<8I4f4I",
                *text(name),
                end_of(edge.attrib["End1"]),
                end_of(edge.attrib["End2"]),
                kind,
                subtype,
                int(edge.get("Collisible", "0")),
                flags,
                *values,
                *text(edge.get("BodyPart", "")),
                *text(edge.get("Defense", "")),
            ) for name in names])

        # 3. Capsule Figures (FUN_4a48e0dc)
        for fig in root.findall("Figures/*"):
            if fig.attrib.get("Type") != "Capsule":
                continue
            edge_name = fig.attrib.get("Edge", "")
            if edge_name not in edge_first_index:
                continue
            r1 = float(fig.get("Radius1", "0"))
            r2 = float(fig.get("Radius2", "0"))
            m1 = float(fig.get("Margin1", "0"))
            m2 = float(fig.get("Margin2", "0"))
            capsules.append(struct.pack(
                "<3I4fI",
                *text(fig.tag),
                edge_first_index[edge_name],
                r1, r2, m1, m2,
                0,
            ))

        # 4. Triangle Figures (FUN_4a48e660)
        for fig in root.findall("Figures/*"):
            if fig.attrib.get("Type") != "Triangle":
                continue
            n1 = fig.attrib.get("Node1", "")
            n2 = fig.attrib.get("Node2", "")
            n3 = fig.attrib.get("Node3", "")
            if n1 not in node_names or n2 not in node_names or n3 not in node_names:
                continue
            triangles.append(struct.pack(
                "<5I",
                *text(fig.tag),
                node_names[n1],
                node_names[n2],
                node_names[n3],
            ))

    primary_node = node_names.get(primary_name, 0xffffffff)

    nodes_offset = 120
    edges_offset = nodes_offset + len(nodes) * 64
    links_offset = edges_offset + len(edges) * 64
    capsules_offset = links_offset + len(links) * 8
    triangles_offset = capsules_offset + len(capsules) * 32
    strings_offset = triangles_offset + len(triangles) * 20
    total_size = strings_offset + len(strings)

    header = struct.pack(
        "<4s17I32s16x",
        b"SFM1",
        total_size,
        len(nodes),
        len(edges),
        len(links),
        len(capsules),
        len(triangles),
        skeleton_node_count,
        primary_node,
        com_first_link,
        com_link_count,
        nodes_offset,
        edges_offset,
        links_offset,
        capsules_offset,
        triangles_offset,
        strings_offset,
        len(strings),
        source_hash.digest(),
    )
    assert len(header) == 120
    return (
        header
        + b"".join(nodes)
        + b"".join(edges)
        + b"".join(links)
        + b"".join(capsules)
        + b"".join(triangles)
        + bytes(strings)
    )
