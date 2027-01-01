#!/usr/bin/env python3
"""Messages about hits (shock, critical, first strike, head hit, combo) vs original ARM.

The original 0x4a406ad4 builds the HUD with the lists 0x4a3fab28. Then whole sequences
run the original bodies from entry to return: new messages 0x4a402310, 0x4a4022f0,
0x4a4022f8, 0x4a402300, the combo 0x4a40607c -> 0x4a3fbe30, the round start 0x4a403bcc
(its list part) and each frame 0x4a405e18 -> 0x4a3f8c28. After every frame the whole
list matches bit for bit: nodes, frames left, flags, number, its scale, combo counter
and what the listener is told. Places on the screen match the original transforms.
"""
import ctypes as C
import hashlib
import importlib.util
import random
import struct

from sf2_recovery import ROOT
from sf2_fight_hud_oracle import ASSETS, POSITION, SCALE, SIZE, OriginalFightHud, bits, f32
from sf2_hud_check import Check

_spec = importlib.util.spec_from_file_location('verify_fight_timer', ROOT / 'tools/verify-fight-timer.py')
timer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(timer)

MAX, MESSAGE, HEAD = 24, 36, 48
LIST = HEAD + MAX * MESSAGE
SHOCK, CRITICAL, FIRST, HEAD_HIT, COMBO = 5, 2, 0, 1, 3
ADD = {SHOCK: 0x4a402310, CRITICAL: 0x4a4022f0, FIRST: 0x4a4022f8, HEAD_HIT: 0x4a402300}
PICTURES = {0: 'First_Strike.png', 1: 'Head_Hit.png', 2: 'Critical.png', 3: 'Combo.png', 5: 'shock.png'}


def scripts(rng):
    """(side, [(event, ...) per frame]); events: ('hit', shock, critical, blocked, first, head), ('combo', n, extra), ('round',)."""
    # A fight: first strike, a combo of five with a critical hit and a head hit, then a quiet time.
    fight = [[('hit', 0, 0, 0, 1, 0)]] + [[]] * 25
    for n in range(2, 6):
        fight += [[('hit', int(n == 5), int(n == 3), 0, 0, int(n == 4)), ('combo', n, 0)]] + [[]] * (18 + n)
    fight += [[]] * 220 + [[('round',)]] + [[]] * 5
    yield 0, fight
    yield 1, fight
    # A combo that grows while its message leaves, and one with a longer Combo.Time.
    yield 1, [[('combo', 3, 0)]] + [[]] * 112 + [[('combo', 4, 0)]] + [[]] * 60 + [[('combo', 12, 45)]] + [[]] * 300
    yield 0, [[('combo', 3, -200)]] + [[]] * 40 + [[('combo', 2, 0)]] + [[]] * 120 + [[('round',), ('hit', 1, 1, 1, 1, 1)]] + [[]] * 120
    for k in range(10):
        steps, combo = [], 0
        for _ in range(260):
            events = []
            if rng.random() < 0.07:
                events.append(('hit', *(int(rng.random() < p) for p in (0.2, 0.4, 0.2, 0.1, 0.4))))
            if rng.random() < 0.06:
                combo = combo + 1 if rng.random() < 0.8 else rng.randrange(0, 120)
                events.append(('combo', combo, rng.choice((0, 0, 0, 30, -60, -500))))
            if rng.random() < 0.01:
                events.append(('round',))
            steps.append(events)
        yield k & 1, steps


def main():
    check = Check('fight-messages', __doc__, extra=('fight_timer',))
    lib, arm, o = check.lib, check.arm, OriginalFightHud()
    line_height, glyphs = timer.read_font(ASSETS / 'fonts/Carter_one_45.fnt')
    table = C.create_string_buffer(b''.join(timer.GLYPH.pack(*g, 0) for g in glyphs))
    lib.sf2_font_line.argtypes = [C.c_void_p, C.c_uint32, C.c_int32, C.c_char_p, C.POINTER(timer.Line)]
    font_scale = 90.0 / line_height                         # size 90 of 4a3f9f00
    lib.sf2_fight_messages_init.argtypes = [C.c_void_p, C.c_uint32, C.c_float, C.c_int32, C.c_int32, C.c_int32]
    lib.sf2_fight_messages_hit.argtypes = [C.c_void_p] + [C.c_uint32] * 5
    lib.sf2_fight_messages_combo.argtypes = [C.c_void_p, C.c_int32, C.c_int32]
    lib.sf2_fight_messages_round.argtypes = lib.sf2_fight_messages_update.argtypes = [C.c_void_p]
    lib.sf2_fight_message_place.argtypes = [C.c_void_p, C.c_uint32, C.c_float, C.c_void_p]
    host, place = C.create_string_buffer(LIST), C.create_string_buffer(16)
    at, place_at = arm.BASE, arm.BASE + 0x1000
    counted = dict(sequences=0, frames=0, messages=0, hits=0, combos=0, finished_combos=0, transforms=0, digits=0, most_messages=0)
    kinds, digest, worst = {name: 0 for name in PICTURES.values()}, hashlib.sha256(), 0.0
    told = []
    o.hook(0x4a202560, lambda: told.append((o.reg(0), *o.words(o.reg(2), 2))))    # observes, changes nothing

    def both(name, *args):
        a, b = getattr(lib, name)(host, *args), arm.call(name, at, *(v & 0xffffffff if isinstance(v, int) else v for v in args))
        if name != 'sf2_fight_messages_update' and name != 'sf2_fight_messages_round' and (a or b):
            raise RuntimeError(f'{name} refused')

    for side, steps in scripts(random.Random(1000109)):
        o.begin()
        hud = o.screen(99)
        o.uc.mem_write(hud + 0x158, b'\1')                  # the panel runs: 4a406994 clears it, the round start sets it
        panel = o.read32(hud + 0x140 + 4 * side)
        node = o.read32(panel + 0x170)
        arm.fill(at, LIST)
        both('sf2_fight_messages_init', side, 1280.0, 60, 90, 3)
        counted['sequences'] += 1

        def compare(finished, places):
            nonlocal worst
            check.same(host.raw, arm.read(at, LIST), 'messages')
            head = struct.unpack_from('<2f8i2I', host.raw)
            items = [struct.unpack_from('<3IiIIIi2B', host.raw, HEAD + MESSAGE * i) for i in range(head[11])]
            begin, end = o.words(node + 0x1e8, 2)
            got = []
            for m in o.words(begin, (end - begin) // 4) if end > begin else []:
                n, index, frames, flags, kind = o.words(m, 5)
                label = o.read32(n + 0x12c)
                wanted, shown = o.string_value(n + 0x148), o.text(o.read32(o.read32(label + 0x128) + 0x120))
                got.append((*o.words(n + POSITION, 2), o.read32(label + SCALE + 4), C.c_int32(frames).value, kind, int(wanted or 0),
                            int(shown or 0), C.c_int32(o.read32(n + 0x144)).value, flags & 0xff, o.uc.mem_read(n + 0x140, 1)[0]))
                if (flags >> 8) & 0xff != 1 or index >= MAX:
                    raise RuntimeError('unexpected message flags')
            if got != items:
                raise RuntimeError(f'messages of side {side} differ from the original: {got} {items}')
            counters = [C.c_int32(w).value for w in (o.read32(node + 0x208), o.read32(node + 0x20c), o.read32(node + 0x210), o.read32(node + 0x14c))]
            rest = bits(f32(o.read32(node + 0x1f4)) + f32(o.read32(node + 0x1f8)))
            if counters != list(head[6:10]) or [rest, o.read32(node + 0x1fc), o.read32(node + 0x204)] != \
                    [bits(head[0]), bits(head[1]), head[2] & 0xffffffff] or finished != head[10]:
                raise RuntimeError(f'combo counter differs from the original: {counters} {finished} {head}')
            check.settle()
            if places:
                for i, m in enumerate(o.words(begin, (end - begin) // 4) if end > begin else []):
                    n = o.read32(m)
                    picture, label = o.read32(n + 0x130), o.read32(n + 0x12c)
                    width = f32(o.read32(picture + SIZE))
                    lib.sf2_fight_message_place(host, i, width, place)
                    arm.fill(place_at, 16)
                    arm.call('sf2_fight_message_place', at, i, width, place_at)
                    check.same(place.raw, arm.read(place_at, 16), 'place')
                    check.settle()
                    px, py, nx, ny = struct.unpack('<4f', place.raw)
                    cx, cy, sx, sy = o.place(picture, hud)
                    worst = max(worst, abs(cx - px), abs(cy - py), abs(sx - 1), abs(sy - 1))
                    counted['transforms'] += 1
                    if items[i][6]:
                        font = o.read32(label + 0x128)
                        cx, cy, sx, sy = o.place(font, hud)
                        half = f32(o.read32(font + SIZE)) * sx / 2
                        worst = max(worst, abs(cx + (half if side else -half) - nx), abs(cy - ny))
                        counted['transforms'] += 1
                        line = timer.Line()
                        if lib.sf2_font_line(table, len(glyphs), line_height, str(items[i][6]).encode(), C.byref(line)):
                            raise RuntimeError('number refused')
                        shown = [c for c in o.children(font) if o.visible(c)]
                        if len(shown) != line.count:
                            raise RuntimeError('digits of the number differ from the original')
                        centre = nx + (-1 if side else 1) * line.width * font_scale / 2
                        grow = f32(items[i][2])
                        for c, s in zip(shown, line.sprites[:line.count]):
                            cx, cy, sx, sy = o.place(c, hud)
                            worst = max(worst, abs(cx - centre - font_scale * (s.x - line.width / 2)),
                                        abs(cy - ny - grow * font_scale * (s.y - line.height / 2)), abs(sx - font_scale),
                                        abs(sy - grow * font_scale))
                            counted['digits'] += 1
            counted['messages'] += len(items)
            counted['most_messages'] = max(counted['most_messages'], len(items))
            digest.update(host.raw[:HEAD + MESSAGE * head[11]])

        compare(0, False)
        for frame, events in enumerate(steps):
            for event in events:
                if event[0] == 'hit':
                    shock, critical, blocked, first, head = event[1:]
                    both('sf2_fight_messages_hit', *event[1:])
                    for kind, on in ((SHOCK, shock), (CRITICAL, critical), (FIRST, first and not blocked), (HEAD_HIT, head and not blocked)):
                        if on:                                  # the order of 4a405e40
                            o.run(ADD[kind], panel)
                            kinds[PICTURES[kind]] += 1
                    counted['hits'] += 1
                elif event[0] == 'combo':
                    told.clear()
                    both('sf2_fight_messages_combo', *event[1:])
                    o.run(0x4a40607c, hud, 1 - side, event[1], event[2])
                    if [t for t in told if t[0] == node + 0x114] and event[1] < 3:
                        raise RuntimeError('a short combo was announced')
                    kinds['Combo.png'] += event[1] >= 3
                    counted['combos'] += 1
                else:
                    both('sf2_fight_messages_round')
                    o.run(0x4a403bcc, panel)
            told.clear()
            both('sf2_fight_messages_update')
            o.run(0x4a405e18, hud)
            mine = [t[1] for t in told if t[0] == node + 0x114]
            if any(t[2] != 2 for t in told if t[0] == node + 0x114) or len(mine) > 1:
                raise RuntimeError('unexpected signal')
            counted['frames'] += 1
            counted['finished_combos'] += len(mine)
            compare(mine[0] if mine else 0, frame % 7 == 0)
    bound = 1.0 / 4096.0
    if worst > bound:
        raise RuntimeError(f'places differ from the original transforms by {worst}')
    check.report(digest, ['0x4a406ad4', '0x4a40309c', '0x4a3fab28', '0x4a402310', '0x4a3fa254', '0x4a4022f0', '0x4a3fa1f0', '0x4a4022f8',
                          '0x4a3fa2b8', '0x4a402300', '0x4a3fa31c', '0x4a3f9f00', '0x4a3f8854', '0x4a40607c', '0x4a3fbe30', '0x4a3fb5a8',
                          '0x4a403bcc', '0x4a405e18', '0x4a3f8c28', '0x4a3f8650', '0x4a3f82b4', '0x4a3f81c0', '0x4a3f8a60', '0x4a02855c'],
                 {'Sf2FightMessage': MESSAGE, 'Sf2FightMessages': LIST, 'Sf2FightMessagePlace': 16},
                 ['The order of the messages of one hit is read from 0x4a405e40; that caller also runs the style bar, so the bodies are called one by one',
                  'hot_ground.png (timer of a battle rule) is not ported; at most 24 messages at once',
                  'Screen width 1280 units (400 x 240); Announcements 60, Combo 90 / MinHits 3 of internalSettings.xml are fixtures of 0x4a6aec94..',
                  'Pixels are drawn by citro2d, not by the original renderer'],
                 **counted, kinds=kinds, place_bound=bound, place_max_difference=worst)


if __name__ == '__main__':
    main()
