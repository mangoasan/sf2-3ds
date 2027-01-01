"""The location of the fight for the application: textures and the table of pictures.

The original loader (tools/sf2_fight_scene_oracle.py) builds the Location of the Battle in
stages.xml; layers, factors, places, scales and colours are read from its nodes. Pixels of
the atlases are copied with the plist rotation and trim undone, never resampled.

SimpleEffect pictures keep their tracks (place, angle, opacity) and NewParticleEffect its rules, both
as the original loader leaves them in memory (tools/sf2_scene_effects_oracle.py). A beam of light is half
empty: its table of strips gives the opaque columns of its rows, so that little of nothing is blended. Every strip is a
draw call for each eye, so neighbours stay together while the empty pixels between them cost less than a call.

A SimpleEffect of Type Sequention is a picture with a mover too; kSceneSequences says how its pictures (parts in a row from the one
named by kScenePictures) follow each other. Particles of several files share one texture, kSceneEmitterLooks gives the part and the
blending. Both tables are written only for a location that needs them (sf2_battle_files.py knows what is meant without them).
"""
import json
import plistlib
import struct
import zlib
import xml.etree.ElementTree as ElementTree

from PIL import Image

from sf2_fight_hits import STAGES, WARRIOR
from sf2_fight_hud_assets import pack, plist_frame, tile
from sf2_fight_hud_oracle import ASSETS, POSITION, SCALE, SETTINGS, SIZE, f32
from sf2_scene_effects_oracle import PARTICLES, PICTURE, SEQUENCE, OriginalSceneEffects
from sf2_recovery import INPUT, ROOT, sha256

BATCH, SPRITE = 0x4a8b2340, 0x4a8b2af0
STRIP = 16
CALL = 250                              # pixels of the screen the GPU blends while the CPU prepares one call
ARROW = 'textures/fight/pointers/arrow.png'
BLENDS = {(0x302, 0x303): 0, (1, 1): 1, (0x301, 1): 2, (0x304, 0x303): 3, (0x304, 1): 1}     # usual, added, added but not over itself (a colour c gives
# c - c * c), DST_ALPHA / ONE_MINUS_SRC_ALPHA (ZONE_3 BOSS_BUTCHER) and DST_ALPHA / ONE (the snow of ZONE_5): drawn as ONE / ONE_MINUS_SRC_ALPHA and
# ONE / ONE, what they are on a screen without alpha (assumed for the Android surface of the original, not seen)


def join(rows, scale):
    """rows: (y, height, left, right), left = right without an opaque pixel. The cheapest split into rectangles;
    scale: pixels of the screen per pixel of the picture."""
    def box(part):
        full = [r for r in part if r[3] > r[2]]
        return (full[0][0], full[-1][0] + full[-1][1] - full[0][0], min(r[2] for r in full), max(r[3] for r in full)) if full else None

    best = [(0.0, [])]
    for end in range(1, len(rows) + 1):
        options = []
        for begin in range(end):
            b = box(rows[begin:end])
            options.append((best[begin][0] + (CALL + b[1] * (b[3] - b[2]) * scale if b else 0.0), best[begin][1] + ([b] if b else [])))
        best.append(min(options, key=lambda o: o[0]))
    return best[-1][1]


# Locations of the first steps, seen on the console: their tables stay as they were.
WHOLE = ('dojo', 'bamboo_grove', 'arena')


def leaf_sheet(destination, looks):
    """looks: (texture, blend) in order; one texture with all of them and the part of each. The original reads its PNG premultiplied
    (4a05fe34) and an adding blend leaves the opacity alone, so those pictures are multiplied here."""
    images = []
    for name, blend in looks:
        image = Image.open(ASSETS / name).convert('RGBA')
        if blend:
            image = Image.merge('RGBA', [Image.composite(band, Image.new('L', image.size), image.getchannel('A')) for band in image.split()[:3]] + [image.getchannel('A')])
        images.append(image)
    x, places = 0, []
    for image in images:
        places.append((x, 0, *image.size))
        x += image.width + 8                                # so far apart that the smaller levels do not mix
    size = tuple(1 << (n - 1).bit_length() for n in (x - 8, max(i.height for i in images)))
    canvas = Image.new('RGBA', size)
    for image, place in zip(images, places):
        canvas.paste(image, place[:2])
    raw = tile(canvas)
    (destination / 'romfs/fight/leaf.rgba8').write_bytes(raw)
    return places, dict(file='romfs:/fight/leaf.rgba8', width=size[0], height=size[1], bytes=len(raw), crc32=zlib.crc32(raw), sha256=sha256(raw), frames=[],
                        sources=[dict(path=(ASSETS / n).relative_to(ROOT).as_posix(), sha256=sha256((ASSETS / n).read_bytes())) for n in dict.fromkeys(n for n, _ in looks)])


def by_order(layer, order):
    """The application draws the pictures of a layer (sprite animations among them, in their order) and then its particles. A layer with
    pictures over particles becomes several with the same factor. order: the children, how many pictures each of them has; None: particles."""
    parts, picture, emitters = [], layer['first'], list(layer['emitters'])
    for k, count in enumerate(order):
        if not k or count is not None and order[k - 1] is None:
            parts.append(dict(layer, first=picture, count=0, emitters=[]))
        if count is None:
            parts[-1]['emitters'].append(emitters.pop(0))
        else:
            parts[-1]['count'] += count
            picture += count
    if emitters or picture != layer['first'] + layer['count']:
        raise RuntimeError('parts of a layer are left')
    return parts


def prepare(destination):
    zone, battle, fight = WARRIOR[:3]
    group = ElementTree.parse(STAGES).getroot().find(f"./Zones/Zone[@Name='{zone}']/Battle[@Name='{battle}']")
    one = group.find(f"Fight[@Name='{fight}']")
    name = (one.get('Location') if one is not None else None) or group.get('Location')      # some fights stand elsewhere (Challenge/15 of ZONE_6)
    params = INPUT / f'assets/locations/{name}/params.xml'
    o = OriginalSceneEffects()
    o.stage(name)
    centred = sum(float(i.get('X', 0)) == 0.0 == float(i.get('Y', 0)) for i in ElementTree.parse(params).iter('Image'))     # they stand at 0, 0
    controller, location = o.controller, o.location
    textures = {at: n for n, at in o.textures.items()}
    begin, end = o.words(o.read32(location + 0x64), 2)
    layers, pictures, frames = [], [], {}
    movers, emitters, effect_of, sequences, sequence_of = [], [], {}, [], {}
    for k, effect in o.effects:
        if o.kind(effect) in (PICTURE, SEQUENCE):
            effect_of[o.read32(effect + 4)] = len(movers)
            if o.kind(effect) == SEQUENCE:
                sequence_of[o.read32(effect + 4)] = len(sequences)
                sequences.append(dict(o.sequence(effect), mover=len(movers)))
            movers.append(o.picture(effect))
        elif o.kind(effect) == PARTICLES:
            node = o.read32(effect + 8)
            emitters.append(dict(layer=k, rules=list(struct.unpack('<75I', o.rules(effect))), texture=textures[o.read32(node + 0x268)],
                                 at=[f32(w) for w in o.words(node + POSITION, 2)], blend=o.words(node + 0x26c, 2)))
        else:
            raise RuntimeError(f'an effect of kind {o.kind(effect)}')
    def frame_at(atlas, corner):
        rows = plistlib.loads((ASSETS / atlas).with_suffix('.plist').read_bytes())['frames']
        return next((k for k, v in rows.items() if [int(x) for x in v['frame'].replace('{', '').replace('}', '').split(',')[:2]] == corner), None), rows

    for number, node in enumerate(o.words(begin, (end - begin) // 4)):
        kind = o.read32(node + 0x12c)
        layers.append(dict(factor=f32(o.read32(node + 0x130)), scales=int(kind == 2 or bool(o.uc.mem_read(node + 0x154, 1)[0])),
                           models=int(kind == 2), first=len(pictures), emitters=[i for i, e in enumerate(emitters) if e['layer'] == number]))
        order = []                                              # of the children: by_order
        for batch in o.children(node):
            order.append(0 if o.read32(batch) == BATCH or batch in sequence_of else None)
            if batch in sequence_of:
                q = sequences[sequence_of[batch]]
                names = [(textures[at], frame_at(textures[at], corner)) for at, corner in q['pictures']]
                q['keys'] = [(atlas, name) for atlas, (name, _) in names]
                for atlas, (name, rows) in names:
                    frames.setdefault((atlas, name), tuple(int(v) for v in rows[name]['sourceSize'].strip('{}').split(',')))
                base = movers[q['mover']]['base']
                pictures.append(dict(atlas=q['keys'][0][0], frame=q['keys'][0][1], x=base[0], y=base[1], scale=[f32(w) for w in o.words(batch + SCALE, 2)],
                                     colour=list(o.uc.mem_read(batch + 0xf6, 3)), effect=q['mover']))
                order[-1] = 1
            if o.read32(batch) != BATCH:
                continue
            for s in o.children(batch):
                if o.read32(s) != SPRITE:
                    raise RuntimeError('unexpected node in a layer')
                atlas = textures[o.read32(s + 0x134)]
                frame, _ = frame_at(atlas, [int(f32(w)) for w in o.words(s + 0x138, 2)])
                x, y = (f32(w) for w in o.words(s + POSITION, 2))
                effect = effect_of.get(s, -1)
                if effect < 0 and (x, y) == (0.0, 0.0):
                    centred -= 1
                    if centred < 0:
                        raise RuntimeError('a picture without a place')
                size = tuple(int(f32(w)) for w in o.words(s + SIZE, 2))
                frames.setdefault((atlas, frame), size)
                one = dict(atlas=atlas, frame=frame, x=x, y=y, scale=[f32(w) for w in o.words(s + SCALE, 2)],
                           colour=list(o.uc.mem_read(s + 0xf6, 3)), effect=effect)
                if size == (1, 1) and pictures and pictures[-1] == one:
                    continue                                    # the same rectangle of one colour once more (autumn)
                pictures.append(one)
                order[-1] += 1
        layers[-1]['count'] = len(pictures) - layers[-1]['first']
        if kind != 2 and any(a is None and b is not None for a, b in zip(order, order[1:])):      # smoke, fire, smoke, fire (battlefield)
            layers += by_order(layers.pop(), order)
    # One texture per picture of at least 256 pixels, the small ones together.
    records, part_of = {}, {}
    played = {k for q in sequences for k in q['keys']}
    large = [k for k, size in frames.items() if size[0] >= 256 and k not in played]
    small = [k for k, size in frames.items() if (size[0] < 256 or k in played) and size != (1, 1)]
    for i, (atlas, frame) in enumerate(large):
        size = tuple(1 << (n - 1).bit_length() for n in frames[atlas, frame])       # the GPU takes powers of two
        records[f'scene{i}'] = pack(destination, f'scene{i}', size, [((atlas[:-4], frame), None, 0, 0)], border=size != frames[atlas, frame])
        part_of[atlas, frame] = (i, 0)
    def shelves(keys):
        sheets, places, x, y, row = [[]], {}, 2, 2, 0       # 512 x 512 each; a new one when the shelves are full
        for key in keys:
            w, h = frames[key]
            if x + w + 2 > 512:
                x, y, row = 2, y + row + 4, 0
            if y + h + 2 > 512:
                sheets.append([])
                x, y, row = 2, 2, 0
            sheets[-1].append(((key[0][:-4], key[1]), None, x, y))
            places[key] = (len(large) + len(sheets) - 1, len(sheets[-1]) - 1)
            x, row = x + w + 4, max(row, h)
        return sheets, places

    def in_a_row(places):
        return all(all(k in places for k in q['keys']) and [places[k] for k in q['keys']] == [(places[q['keys'][0]][0], places[q['keys'][0]][1] + i) for i in range(q['count'])] for q in sequences)

    def grouped():
        """Every sprite animation in its own order and whole on one sheet (a new sheet before one that would not fit), the still pictures behind."""
        sheets, places, x, y, row, boxes_of, atlases, high = [[]], {}, 2, 2, 0, {}, {}, 512
        still = {(p['atlas'], p['frame']) for p in pictures if p['effect'] < 0}
        def box(key):
            """A frame of an animation only, by the box of its pixels and one more around for linear filtering (bridge_reflection of ZONE_3:
            152 x 64 of 256 x 64): its part keeps left and top, the application draws it there (FightScene::bird)."""
            if key not in boxes_of:
                size, found = frames[key], None
                if key in played and key not in still and size != (1, 1):
                    if key[0] not in atlases:
                        atlases[key[0]] = Image.open(ASSETS / key[0]).convert('RGBA')
                    found = plist_frame(atlases[key[0]], frame_at(key[0], None)[1][key[1]]).getchannel('A').getbbox()
                boxes_of[key] = (max(found[0] - 1, 0), max(found[1] - 1, 0), min(found[2] + 1, size[0]), min(found[3] + 1, size[1])) if found else None
            return boxes_of[key]
        def put(key, start):
            nonlocal x, y, row, high
            b = box(key)
            w, h = (b[2] - b[0], b[3] - b[1]) if b else frames[key]
            if x + w + 2 > 512:
                x, y, row = 2, y + row + 4, 0
            if y + h + 2 > high:
                if not start:
                    return False
                sheets.append([])
                x, y, row, high = 2, 2, 0, 512
            sheets[-1].append(((key[0][:-4], key[1]), b, x, y))
            places.setdefault(key, (len(large) + len(sheets) - 1, len(sheets[-1]) - 1))
            x, row = x + w + 4, max(row, h)
            return True
        for q in sequences:
            if q['keys'][0] in places:
                if run_of(sheets, places, q):
                    continue                                # another animation laid down the same pictures
                raise RuntimeError('two sprite animations begin with the same picture')
            keys, before = list(q['keys']), dict(places)     # in its order, repeated pictures included (several empty frames at one corner)
            first = len(sheets[-1])                         # put(k, False) never opens a sheet
            if not all(put(k, False) for k in keys):        # it does not fit behind the others: all of it on a new sheet
                places.clear()
                places.update(before)
                sheets[-1][first:] = []
                if sheets[-1]:
                    sheets.append([])
                x, y, row, high = 2, 2, 0, 512
                if not all(put(k, False) for k in keys):        # 13 pictures of 128 x 128 (fire_town): a sheet twice as high
                    places.clear()
                    places.update(before)
                    sheets[-1][:] = []
                    x, y, row, high = 2, 2, 0, 1024
                    if all(put(k, False) for k in keys):
                        continue
                    raise RuntimeError(f'a sprite animation larger than one sheet: {q["count"]} pictures of {keys[0][1]}')
        for k in sorted((k for k in small if k not in places), key=lambda k: -frames[k][1]):
            put(k, True)
        return sheets, places

    def run_of(sheets, places, q):
        """Part first + i of the sheet of its first picture is picture i: what the application draws."""
        texture, part = places[q['keys'][0]]
        sheet = sheets[texture - len(large)]
        return part + q['count'] <= len(sheet) and all(sheet[part + i][0] == (k[0][:-4], k[1]) for i, k in enumerate(q['keys'][:q['count']]))

    small.sort(key=lambda k: -frames[k][1])
    sheets, places_of = shelves(small)
    if not in_a_row(places_of):                             # one sheet holds a whole sprite animation
        sheets, places_of = shelves(sorted(small, key=lambda k: k not in played))
        if not in_a_row(places_of):
            sheets, places_of = grouped()
            if not all(run_of(sheets, places_of, q) for q in sequences):
                raise RuntimeError('the pictures of a sprite animation do not stand in a row')
    part_of.update(places_of)
    for i, places in enumerate(sheets):
        records[f'scene{len(large) + i}'] = pack(destination, f'scene{len(large) + i}', (512, 512 if all(y + (box[3] - box[1] if box else frames[path[0] + '.png', path[1]][1]) <= 510
                                                                                                    for path, box, _, y in places) else 1024), places, border=True)
    def alpha_of(p):
        return plist_frame(Image.open(ASSETS / p['atlas']).convert('RGBA'), frame_at(p['atlas'], None)[1][p['frame']]).getchannel('A')

    # The pictures at the start of the first layer that hide everything: written without blending.
    opaque = 0
    for p in pictures[layers[0]['first']:layers[0]['first'] + layers[0]['count']]:
        if p['effect'] >= 0 or (frames[p['atlas'], p['frame']] != (1, 1) and alpha_of(p).getextrema()[0] < 250):
            break
        opaque += 1
    # A still picture with much nothing around it is drawn by the box of its pixels: one more part after the others of its texture.
    boxes = {}
    for p in pictures if name not in WHOLE else ():
        key, size = (p['atlas'], p['frame']), frames[p['atlas'], p['frame']]
        if p['effect'] >= 0 or size == (1, 1):
            continue
        if key not in boxes:
            box = alpha_of(p).getbbox()
            box = (max(box[0] - 1, 0), max(box[1] - 1, 0), min(box[2] + 1, size[0]), min(box[3] + 1, size[1]))     # linear filtering reaches one further
            w, h = box[2] - box[0], box[3] - box[1]
            boxes[key] = None
            if size[0] * size[1] - w * h >= 2000:
                texture, part = part_of[key]
                rows = records[f'scene{texture}']['frames']
                rows.append(dict(rows[part], name=f'{key[1]}, its box', x=rows[part]['x'] + box[0], y=rows[part]['y'] + box[1], width=w, height=h, left=box[0], top=box[1]))
                boxes[key] = (box, (texture, len(rows) - 1))
        if boxes[key]:
            box, p['part'] = boxes[key]
            p['x'] += ((box[0] + box[2]) / 2 - size[0] / 2) * p['scale'][0]
            p['y'] -= ((box[1] + box[3]) / 2 - size[1] / 2) * p['scale'][1]
    looks = list(dict.fromkeys((e['texture'], BLENDS[tuple(e['blend'])]) for e in emitters))
    width, height, floor = (f32(o.read32(location + k)) for k in (0x38, 0x3c, 0x2c))
    strips, strip_of = [], {}
    for p in pictures:
        key = (p['atlas'], p['frame'])
        if p['effect'] < 0 or key in strip_of or key in played:
            continue
        rows = plistlib.loads((ASSETS / key[0]).with_suffix('.plist').read_bytes())['frames']
        alpha = plist_frame(Image.open(ASSETS / key[0]).convert('RGBA'), rows[key[1]]).getchannel('A')
        first, mine = len(strips), []
        for y in range(0, alpha.height, STRIP):
            box = alpha.crop((0, y, alpha.width, min(y + STRIP + 1, alpha.height))).getbbox()
            # one column more on both sides: linear filtering reaches into it
            mine.append((y, min(STRIP, alpha.height - y), *((max(box[0] - 1, 0), min(box[2] + 1, alpha.width)) if box else (0, 0))))
        strips += join(mine, abs(p['scale'][0] * p['scale'][1]) * (240.0 / height) ** 2)
        strip_of[key] = (first, len(strips) - first)
    lines = ['// Generated from the original location loader; pixels copied losslessly from SF2 1.9.38.', '#pragma once',
             '#include "generated_panel_assets.h"', '#include "sf2/scene_effects.h"', 'struct SceneLayer { float factor; uint32_t scales, models, first, count, emitter, emitters; };',
             '/* texture -1: a rectangle of the colour; places are centres in the space of the layer, Y up. */',
             'struct ScenePicture { int32_t texture; uint32_t part; float x, y, scale_x, scale_y; uint8_t red, green, blue; int8_t mover; };',
             '/* A moving picture: its tracks in kScenePoints (first, count, start), speed, base, bounds; rows of its strips. */',
             'struct SceneMover { struct { uint32_t first, count, at; float time; } tracks[4]; float speed[2], base[2]; Sf2SceneBounds bounds[2]; uint32_t strip, strips; };',
             'struct SceneStrip { uint16_t y, height, left, right; };',
             'struct SceneEmitter { float x, y; union { uint32_t words[75]; float floats[75]; }; };']
    for title, r in records.items():
        lines.append(f'constexpr HudPart k{title.capitalize()}Parts[] = {{')
        lines += ['    {' + ', '.join(str(f[k]) for k in ('x', 'y', 'width', 'height', 'left', 'top', 'source_width', 'source_height')) + '},  // ' +
                  f['name'] for f in r['frames']]
        lines.append('};')
    lines.append('constexpr HudTextureSpec kSceneTextures[] = {')
    lines += [f'    {{{json.dumps(r["file"])}, {r["width"]}, {r["height"]}, {r["bytes"]}u, {r["crc32"]}u}},' for r in records.values()]
    lines += ['};', 'constexpr const HudPart *kSceneParts[] = {' + ', '.join(f'k{t.capitalize()}Parts' for t in records) + '};',
              'constexpr SceneLayer kSceneLayers[] = {']
    lines += [f'    {{{r["factor"]!r}f, {r["scales"]}u, {r["models"]}u, {r["first"]}u, {r["count"]}u, {(r["emitters"] or [0])[0]}u, {len(r["emitters"])}u}},' for r in layers]
    lines += ['};', 'constexpr ScenePicture kScenePictures[] = {']
    for p in pictures:
        texture, part = p.get('part') or part_of.get((p['atlas'], p['frame']), (-1, 0))
        lines.append('    {%d, %du, %rf, %rf, %rf, %rf, %d, %d, %d, %d},' % (texture, part, p['x'], p['y'], *p['scale'], *p['colour'], p['effect']))
    arrow = pack(destination, 'arrow', (128, 32), [(ARROW, None, 4, 6)])        # 4a4ac208: child of the view after every layer
    flashing = int(next(ElementTree.parse(SETTINGS).getroot().iter('ArrowFlashingFrames')).get('Value'))
    number = lambda v: repr(float(v)) + 'f'
    points, rows = [], []
    for k, m in enumerate(movers):
        tracks = []
        for track, (time, at) in zip(m['tracks'], m['clocks']):
            tracks.append(f'{{{len(points)}u, {len(track)}u, {at}u, {number(f32(time))}}}')
            points += track
        p = next(p for p in pictures if p['effect'] == k)
        strip, count = strip_of.get((p['atlas'], p['frame']), (0, 0))
        rows.append(f'    {{{{{", ".join(tracks)}}}, {{{", ".join(map(number, m["speed"]))}}}, {{{", ".join(map(number, m["base"]))}}}, '
                    f'{{{", ".join(f"{{{on}u, {number(low)}, {number(high)}}}" for on, low, high in m["bounds"])}}}, {strip}u, {count}u}},')
    empty = lambda what, kind: [f'constexpr const {kind} *{what} = nullptr;']
    table = lambda what, kind, body: [f'constexpr {kind} {what}[] = {{', *body, '};'] if body else empty(what, kind)
    lines += ['};', *table('kScenePoints', 'Sf2ScenePoint', ['    {' + ', '.join(map(number, p)) + '},' for p in points]),
              *table('kSceneMovers', 'SceneMover', rows), f'constexpr uint32_t kSceneMoverCount = {len(movers)}u, kSceneEmitterCount = {len(emitters)}u;',
              *table('kSceneStrips', 'SceneStrip', ['    {' + ', '.join(map(str, r)) + '},' for r in strips]),
              *table('kSceneEmitters', 'SceneEmitter', ['    {%s, %s, {{%s}}},' % (*map(number, e['at']), ', '.join(f'{w:#x}u' for w in e['rules'])) for e in emitters])]
    lines += [f'constexpr HudTextureSpec kArrowTexture = {{{json.dumps(arrow["file"])}, {arrow["width"]}, {arrow["height"]}, {arrow["bytes"]}u, {arrow["crc32"]}u}};',
              f'constexpr HudPart kArrowPart = {{4, 6, 120, 19, 0, 0, 120, 19}};', f'constexpr int32_t kArrowFlashing = {flashing};']
    records['arrow'] = arrow
    if emitters:
        if len(looks) == 1 and not looks[0][1]:
            size = Image.open(ASSETS / emitters[0]['texture']).size
            leaf = pack(destination, 'leaf', tuple(1 << (n - 1).bit_length() for n in size), [(emitters[0]['texture'], None, 0, 0)])
        if len(looks) > 1 or looks[0][1] or size != (leaf['width'], leaf['height']):
            places, leaf = leaf_sheet(destination, looks)
            lines += table('kSceneEmitterLooks', 'SceneEmitterLook', ['    {%d, %d, %d, %d, %du},' % (*places[k], looks[k][1]) for k in
                                                                        (looks.index((e['texture'], BLENDS[tuple(e['blend'])])) for e in emitters)])
        records['leaf'] = leaf
        lines.append(f'constexpr HudTextureSpec kEmitterTexture = {{{json.dumps(leaf["file"])}, {leaf["width"]}, {leaf["height"]}, {leaf["bytes"]}u, {leaf["crc32"]}u}};')
    if opaque != layers[0]['count']:
        lines.append(f'constexpr uint32_t kSceneOpaque = {opaque}u;                             // pictures of the first layer without blending')
    if sequences:
        lines += table('kSceneSequences', 'SceneSequence', ['    {%du, %du, %s, %s, %s},' % (q['mover'], q['count'], *(number(q[k]) for k in ('speed', 'offset', 'pause')))
                                                            for q in sequences])
        lines.append(f'constexpr uint32_t kSceneSequenceCount = {len(sequences)}u;')
    start = [f32(w) for w in o.words(controller + 0x1b8 + 0xc, 3)]
    colour = list(o.uc.mem_read(location + 0x60, 3))
    lines += ['/* Color of the Root: 4a3f0e4c gives it to the fighters, 4a4aa2e8 to the drops. */',
              'constexpr uint32_t kSceneColour = 0xff%02x%02x%02xu;  // A B G R' % tuple(reversed(colour)), f'constexpr float kSceneWidth = {width!r}f, kSceneHeight = {height!r}f, kSceneFloor = {floor!r}f;',
              'constexpr float kSceneCentre[3] = {%rf, %rf, %rf};' % tuple(start)]
    (destination / 'source/generated_scene_assets.h').write_text('\n'.join(lines) + '\n')
    return dict(name=name, params=params.relative_to(ROOT).as_posix(), params_sha256=sha256(params.read_bytes()), width=width, height=height, colour=colour,
                floor=floor, layers=layers, pictures=pictures, movers=movers, sequences=[{k: v for k, v in q.items() if k != 'pictures'} for q in sequences], emitters=emitters, strips=strips, textures=records, loader='original 0x4a42b458')
