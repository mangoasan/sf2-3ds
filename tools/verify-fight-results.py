#!/usr/bin/env python3
"""Counters of the score, prize of a fight and the results dialog vs original ARM, host and ARM11.

Counters: whole 4a405e40 over the genuine HUD. Prize: the caller 4a7091b4 of one Reward from
entry to return (it reads the genuine obfuscated numbers and calls 4a3f8fe8), also twice over
one score. Dialog: EndFightDialog 4a367ab8 and every frame of the original action manager
4a0236b4, with and without the press 4a36a568 that shows everything: visibility, place and
text of each label, number and coin match bit for bit, and every glyph of the last frame.
"""
import ctypes as C
import hashlib
import importlib.util
import random
import struct
import xml.etree.ElementTree as ElementTree

from sf2_recovery import INPUT, ROOT
from sf2_fight_hud_oracle import ASSETS, OBJECTS, POSITION, SCALE, SIZE, bits, f32
from sf2_fight_results_oracle import FONT_VTABLE, LOSS, TIMEOUT, WIN, OriginalFightResults
from sf2_hud_check import Check

_spec = importlib.util.spec_from_file_location('verify_fight_timer', ROOT / 'tools/verify-fight-timer.py')
timer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(timer)
WORDS = INPUT / 'unpacked/files/assets/localizations/eng.xml'
ROWS = ('goldPrize', 'goldPerfect', 'goldFirstStrike', 'goldCombo', 'goldShock', 'style', None)
STYLE_WORDS = ('goldTurtleStyle', 'goldHardStyle', 'goldBrutalStyle', 'goldAgressiveStyle', 'goldCrazyStyle', 'goldFantasticStyle')
GOLD = ('prize', 'perfect', 'first', 'combo', 'shock', 'style', 'total')
COUNTS = ('perfect', 'first', 'combo', 'shock')
PICTURES = {WIN: 'Label_Win.png', LOSS: 'Label_Lose.png', TIMEOUT: 'Label_Timesup.png'}
SCORE, PRIZE, FACTORS, RESULTS, ROW, LABEL, FONT = 16, 56, struct.Struct('<5f'), 216, struct.Struct('<IIi5f'), 8 + 12 * 36, struct.Struct('<i3f')
COLOURS = {0: bytes((0xff, 0xfc, 0xc7)), 1: bytes((0x87, 0xee, 0xfa))}      # labels 4a804dd8, numbers 4a804dd4


class Label(C.Structure):
    _fields_ = [('width', C.c_float), ('count', C.c_uint32), ('sprites', timer.Sprite * 36)]


def main():
    check = Check('fight-results', __doc__, extra=('fight_timer', 'fight_names'))
    lib, arm, o = check.lib, check.arm, OriginalFightResults()
    words = {r.get('Title'): r.text for r in ElementTree.parse(WORDS).getroot().iter('Word')}
    o.words_of = {t: words[t] for t in (*ROWS[:5], *STYLE_WORDS)}
    file, scale, height, shift_y, shift_x = o.fonts['sakkal']
    line_height, glyphs = timer.read_font(ASSETS / file)
    raw = b''.join(timer.GLYPH.pack(*g, 0) for g in glyphs)
    table, font_row = C.create_string_buffer(raw, len(raw)), FONT.pack(line_height, scale, height, shift_y)
    factors_of = lambda style: FACTORS.pack(*(o.factors[k] for k in (0, 1, 2, 5)), o.styles[style])
    P, U, F, I64 = C.c_void_p, C.c_uint32, C.c_float, C.c_int64
    for name, *types in (('score_hit', P, U, U, U), ('prize_add', P, C.c_char_p, P, I64, I64), ('results_init', P, P), ('results_update', P),
                         ('results_finish', P), ('results_shade', P), ('results_row', P, U, P), ('result_text', C.c_char_p, U, F, F, F, F, P)):
        getattr(lib, 'sf2_fight_' + name).argtypes = types
    lib.sf2_fight_result_coin.argtypes, lib.sf2_fight_result_coin.restype = [C.c_char_p, F, F], F
    lib.sf2_fight_prize_base.argtypes, lib.sf2_fight_prize_base.restype = [F, I64, F], I64
    lib.sf2_fight_result_label.argtypes = [P, U, C.c_int32, C.c_char_p, C.c_int32, C.POINTER(Label)]
    lib.sf2_font_line.argtypes = [P, U, C.c_int32, C.c_char_p, C.POINTER(timer.Line)]
    used = lib.sf2_fight_name_line_height(font_row)
    at = {k: arm.BASE + 0x400 * i for i, k in enumerate(('score', 'prize', 'factors', 'results', 'row', 'font', 'place', 'word', 'label'))}
    glyph_at = arm.BASE + 0x8000
    arm.write(at['font'], font_row)
    arm.write(glyph_at, raw)
    rng, digest, worst = random.Random(1000109), hashlib.sha256(), 0.0
    counted = dict(hits=0, prizes=0, accumulated=0, dialogs=0, frames=0, rows=0, glyphs=0, transforms=0, pressed=0, short_lines=0)
    score, prize, results, row, place = (C.create_string_buffer(n) for n in (SCORE, PRIZE, RESULTS, ROW.size, 12))
    pair = lambda v: struct.unpack('<2I', struct.pack('<q', v))

    # ------------------------------------------------------------ counters of the hits
    for _ in range(4):
        o.begin()
        hud, move = o.screen(99), OBJECTS + 0xf000          # the Move of the hit: the style bar reads its weight +0xa0
        o.put(move, *[0] * 64)
        o.uc.mem_write(hud + 0x158, b'\1')
        nodes = [o.read32(o.read32(hud + 0x140 + 4 * side) + 0x170) for side in (0, 1)]
        mine = [C.create_string_buffer(SCORE), C.create_string_buffer(SCORE)]
        for side in (0, 1):
            arm.fill(at['score'] + 0x40 * side, SCORE)
            arm.write(at['score'] + 0x40 * side, bytes(SCORE))
        for _ in range(40):
            victim = rng.randrange(2)
            shock, critical, blocked, first, head = (rng.random() < p for p in (.3, .3, .4, .3, .4))
            o.run(0x4a405e40, hud, move, 0, 1 - victim, int(first), int(head), int(critical), int(blocked), int(shock))
            before = [bytes(m.raw) for m in mine]
            got = [o.words(n + 0x128 + 0x0c, 8) for n in nodes]
            striker = next((s for s in (0, 1) if [got[s][k] for k in (3, 7)] != list(struct.unpack('<4i', before[s]))[1::2]), None)
            if striker is None and (shock or (first and not blocked)):
                raise RuntimeError('a counter of the original did not change')
            striker = victim if striker is None else striker
            lib.sf2_fight_score_hit(mine[striker], shock, blocked, first)
            arm.call('sf2_fight_score_hit', at['score'] + 0x40 * striker, int(shock), int(blocked), int(first))
            for s in (0, 1):
                check.same(mine[s].raw, arm.read(at['score'] + 0x40 * s, SCORE), 'score')
                if [got[s][k] for k in (3, 7)] != list(struct.unpack('<4i', mine[s].raw))[1::2]:
                    raise RuntimeError(f'counters of fighter {s} differ from the original: {got[s]} {mine[s].raw}')
            counted['hits'] += 1
            digest.update(mine[0].raw + mine[1].raw)

    # ------------------------------------------------------------ prizes
    def counts(limit=12):
        return dict(perfect=rng.randrange(4), first=rng.randrange(4), combo=rng.randrange(limit), shock=rng.randrange(4), style=rng.randrange(6))

    def port(values, rewards):
        factors = factors_of(values['style'])
        arm.write(at['factors'], factors)
        score.raw = struct.pack('<4i', *(values[k] for k in COUNTS))
        prize.raw = bytes(PRIZE)
        arm.fill(at['prize'], PRIZE)
        arm.write(at['prize'], bytes(PRIZE))
        arm.write(at['score'], score.raw)
        for money, prize_base in rewards:
            share = o.factors[4]
            base = lib.sf2_fight_prize_base(prize_base, money, share)
            low, high = pair(money)
            other = arm.call('sf2_fight_prize_base', prize_base, *((low, high) if arm.hard else (0, low, high)), share)
            check.same(base & 0xffffffff, other, 'base')
            lib.sf2_fight_prize_add(prize, factors, score, money, base)
            arm.call('sf2_fight_prize_add', at['prize'], at['factors'], at['score'], 0, low, high, *pair(base))
        check.same(prize.raw, arm.read(at['prize'], PRIZE), 'prize')
        return dict(zip(GOLD, struct.unpack('<7q', prize.raw)))

    o.begin()
    cases = [((70, -1.0),), ((0, 1.0),)] + [tuple((rng.choice((0, rng.randrange(300), rng.randrange(200000), rng.randrange(2 ** 24, 2 ** 30))),
                                                  rng.choice((-1.0, -1.0, 1.0, 2.0, float(rng.randrange(1, 400))))) for _ in range(rng.choice((1, 1, 2))))
                                             for _ in range(400)]
    for rewards in cases:
        values = counts(30)
        original = o.score(**values)
        for money, prize_base in rewards:
            want = o.reward(original, money, prize_base)
        if port(values, rewards) != want:
            raise RuntimeError(f'prize of {rewards} {values} differs from the original: {port(values, rewards)} {want}')
        counted['prizes'] += 1
        counted['accumulated'] += len(rewards) > 1
        digest.update(prize.raw)

    # ------------------------------------------------------------ the coins behind a <Denomination>: 5 digits in the interlude, 10 in act 7
    lib.sf2_fight_prize_add_unit.argtypes, lib.sf2_fight_prize_add_unit.restype = [P, C.c_char_p, P, I64, I64, I64], None
    coins, dice = hashlib.sha256(), random.Random(5)
    for digits in (0, 5, 10):
        o.denominate(digits)
        unit = 10 ** digits
        for _ in range(300):
            values = {k: dice.randrange(n) for k, n in (('perfect', 4), ('first', 4), ('combo', 30), ('shock', 4), ('style', 6))}
            money, prize_base = dice.choice((0, 1, dice.randrange(10 ** 7), dice.randrange(10 ** 9, 3 * 10 ** 11), dice.randrange(10 ** 11, 13 * 10 ** 12))), dice.choice((-1.0, -1.0, float(dice.randrange(1, 4 * 10 ** 9))))
            want = o.reward(o.score(**values), money, prize_base)
            factors = factors_of(values['style'])
            score.raw = struct.pack('<4i', *(values[k] for k in COUNTS))
            prize.raw = bytes(PRIZE)
            base = lib.sf2_fight_prize_base(prize_base, money, o.factors[4])
            lib.sf2_fight_prize_add_unit(prize, factors, score, money, base, unit)
            mine = dict(zip(GOLD, struct.unpack('<7q', prize.raw)))
            if any(v % unit for v in mine.values()) or {k: v // unit for k, v in mine.items()} != want:
                raise RuntimeError(f'{digits} digits, prize of {money} {prize_base} {values}: {mine}, the original {want}')
            arm.write(at['factors'], factors)
            arm.write(at['score'], score.raw)
            arm.write(at['prize'], bytes(PRIZE))
            arm.call('sf2_fight_prize_add_unit', at['prize'], at['factors'], at['score'], 0, *pair(money), *pair(base), *pair(unit))
            check.same(prize.raw, arm.read(at['prize'], PRIZE), 'prize in new coins')
            coins.update(prize.raw)
    o.denominate(0)
    print('coins of 0, 5 and 10 digits: 900 prizes as in the original;', coins.hexdigest())

    # ------------------------------------------------------------ dialogs
    plan = [(WIN, dict(perfect=1, first=2, combo=6, shock=1, style=1), 70, None), (LOSS, dict(perfect=0, first=1, combo=3, shock=0, style=0), 0, None),
            (TIMEOUT, counts(), 1234567, 70), (WIN, counts(), 98765, 1), (LOSS, counts(), 0, 33), (WIN, dict(perfect=2, first=2, combo=17, shock=3, style=5), 990, 200)]
    for outcome, values, money, press in plan:
        o.begin()
        original = o.score(**values)
        prize_base = 1.0 if not money else -1.0
        want = o.reward(original, money, prize_base)
        if port(values, ((money, prize_base),)) != want:
            raise RuntimeError('prize of the dialog differs')
        before = set(o.textures)
        dialog = o.dialog(original, outcome)
        rows, button = o.rows(dialog), o.read32(dialog + 0x180)
        picture = o.read32(dialog + 0x254)
        shadow = o.read32(dialog + 0x15c)
        if (o.words(shadow + SIZE, 2) != [bits(64.0), bits(1.0)] or o.words(shadow + SCALE, 2) != [bits(26.0), bits(768.0)] or
                o.words(shadow + POSITION, 2) != [0, 0]):
            raise RuntimeError('shadow of the dialog differs')
        size = [f32(w) for w in o.words(picture + SIZE, 2)]
        if (len(rows) != 7 or o.words(picture + POSITION, 2) != [0, bits(280.0)] or size != [397.0, 135.0] or
                'textures/fight/popups/result/' + PICTURES[outcome] not in set(o.textures) - before):
            raise RuntimeError('label of the dialog differs')
        lib.sf2_fight_results_init(results, prize)
        arm.fill(at['results'], RESULTS)
        arm.call('sf2_fight_results_init', at['results'], at['prize'])
        for frame in range(1, 279):
            if frame == press:
                o.run(0x4a36a568, dialog)
                lib.sf2_fight_results_finish(results)
                arm.call('sf2_fight_results_finish', at['results'])
                counted['pressed'] += 1
            o.frame(dialog)
            lib.sf2_fight_results_update(results)
            arm.call('sf2_fight_results_update', at['results'])
            check.same(results.raw, arm.read(at['results'], RESULTS), 'results')
            finished = struct.unpack_from('<2I', results.raw, 7 * 24 + 32)[1]
            shade = lib.sf2_fight_results_shade(results)
            check.same(shade, arm.call('sf2_fight_results_shade', at['results']), 'shade')
            if o.uc.mem_read(o.read32(dialog + 0x15c) + 0xf4, 1)[0] != shade:
                raise RuntimeError(f'the shadow differs from the original in frame {frame}: {shade}')
            if bool(finished) != bool(o.visible(button)):
                raise RuntimeError(f'the button differs from the original in frame {frame}')
            for i, nodes in enumerate(rows):
                lib.sf2_fight_results_row(results, i, row)
                arm.fill(at['row'], ROW.size)
                arm.call('sf2_fight_results_row', at['results'], i, at['row'])
                check.same(row.raw, arm.read(at['row'], ROW.size), 'row')
                label_on, number_on, number, x, y, *sizes = ROW.unpack(row.raw)
                state = o.row_state(nodes)
                if (state[0], state[3], state[5]) != (label_on, number_on, number_on) or (label_on and i < 6 and state[1:3] != (bits(x), bits(y))):
                    raise RuntimeError(f'row {i} differs from the original in frame {frame}: {state} {ROW.unpack(row.raw)}')
                if number_on:
                    line = timer.Line()
                    if state[4] != str(number) or lib.sf2_font_line(table, len(glyphs), line_height, state[4].encode(), C.byref(line)):
                        raise RuntimeError(f'number of row {i} differs from the original in frame {frame}: {state[4]} {number}')
                    coin = bits(lib.sf2_fight_result_coin(font_row, sizes[1], line.width))
                    other = arm.call_float('sf2_fight_result_coin', at['font'], sizes[1], line.width) if arm.hard else \
                        arm.call('sf2_fight_result_coin', at['font'], sizes[1], line.width)
                    check.same(coin, other, 'coin')
                    if state[6] != coin:
                        raise RuntimeError(f'coin of row {i} differs from the original in frame {frame}')
                counted['rows'] += 1
                digest.update(row.raw)
            counted['frames'] += 1
        # every glyph of the finished dialog
        for i, (label, number, coin) in enumerate(rows):
            lib.sf2_fight_results_row(results, i, row)
            label_on, number_on, value, x, y, *sizes = ROW.unpack(row.raw)
            coin_scale = f32(bits(f32(bits(sizes[2])) / 47.0))
            if o.words(coin + SCALE, 2) != [bits(coin_scale)] * 2 or o.read32(coin + POSITION + 4) != bits(y):
                raise RuntimeError('coin of the original differs')
            for side, node in ((0, label), (1, number)):
                font = next(c for c in o.children(node) if o.read32(c) == FONT_VTABLE)
                out = Label()
                if side:
                    line = timer.Line()
                    lib.sf2_font_line(table, len(glyphs), line_height, str(value).encode(), C.byref(line))
                    sprites, width, count = line.sprites, line.width, line.count
                else:
                    word = (words[STYLE_WORDS[values['style']] if i == 5 else ROWS[i]] if ROWS[i] else '').encode('latin1')
                    number_of = values[COUNTS[i - 1]] if 1 <= i <= 4 else -1
                    if lib.sf2_fight_result_label(table, len(glyphs), used, word, number_of, C.byref(out)):
                        raise RuntimeError(f'label {word} refused')
                    arm.fill(at['label'], LABEL)
                    arm.write(at['word'], word + b'\0')
                    if arm.call('sf2_fight_result_label', glyph_at, len(glyphs), used, at['word'], number_of & 0xffffffff, at['label']):
                        raise RuntimeError('ARM11 refused a label')
                    data = arm.read(at['label'], LABEL)
                    n = struct.unpack_from('<I', data, 4)[0]
                    base = C.addressof(table)
                    host = (bits(out.width), out.count, [(bits(s.x), bits(s.y), s.glyph - base) for s in out.sprites[:out.count]])
                    got = struct.unpack_from('<2I', data) + ([(*struct.unpack_from('<2I', data, 8 + 12 * k),
                                                               struct.unpack_from('<I', data, 16 + 12 * k)[0] - glyph_at) for k in range(n)],)
                    check.same(host, got, 'label')
                    sprites, width, count = out.sprites, out.width, out.count
                shown = [c for c in o.children(font) if o.visible(c)]
                if len(shown) != count:
                    raise RuntimeError(f'glyphs of row {i} differ from the original: {len(shown)} {count}')
                if not count:
                    continue
                lib.sf2_fight_result_text(font_row, side, sizes[side], 315.0 if side else x, y, width, place)
                arm.fill(at['place'], 12)
                arm.call('sf2_fight_result_text', at['font'], side, sizes[side], 315.0 if side else x, y, width, at['place'])
                check.same(place.raw, arm.read(at['place'], 12), 'text place')
                px, py, s = struct.unpack('<3f', place.raw)
                lx, ly, fx, fy = (f32(w) for w in o.words(node + POSITION, 2) + o.words(font + POSITION, 2))
                drop = 0.0
                if side and o.read32(font + SIZE + 4) == bits(float(used)):
                    # The text that was squeezed last is laid out once with CustomHeightScale: the node is higher and
                    # its glyphs are lower by the same amount, which the transforms below confirm.
                    if not s < scale * sizes[1] / line_height:
                        raise RuntimeError('an unsqueezed number has the line of a label')
                    drop = float(line_height - used)
                    py = f32(bits(y + f32(bits(f32(bits(drop * 0.5 + shift_y)) * s))))
                    counted['short_lines'] += 1
                if [bits(lx + fx), bits(ly + fy)] != [bits(px), bits(py)] or o.words(font + SCALE, 2) != [bits(s)] * 2 or o.read32(font + SIZE) != bits(width):
                    raise RuntimeError(f'text place of row {i} differs from the original: {lx + fx} {ly + fy} {f32(o.read32(font + SCALE))} {px} {py} {s}')
                base = C.addressof(table)
                for node_of, sprite in zip(shown, sprites[:count]):
                    rect = [bits(float(v)) for v in glyphs[(sprite.glyph - base) // timer.GLYPH.size][1:5]]
                    if o.words(node_of + POSITION, 2) != [bits(sprite.x), bits(sprite.y - drop)] or o.words(node_of + timer.RECT, 4) != rect:
                        raise RuntimeError(f'glyph of row {i} differs from the original')
                    if bytes(o.uc.mem_read(node_of + 0xf6, 3)) != COLOURS[side]:
                        raise RuntimeError(f'colour of row {i} differs from the original')
                    cx, cy, sx, sy = o.place(node_of, dialog)
                    py = struct.unpack_from('<f', place.raw, 4)[0]        # where the port draws it
                    worst = max(worst, abs(cx - px - s * (sprite.x - width / 2)), abs(cy - py - s * (sprite.y - (line_height if side else used) / 2)), abs(sx - s), abs(sy - s))
                    counted['transforms'] += 1
                    counted['glyphs'] += 1
                digest.update(place.raw)
        counted['dialogs'] += 1
    bound = 1.0 / 4096.0
    if worst > bound:
        raise RuntimeError(f'places differ from the original transforms by {worst}')
    check.report(digest, ['0x4a405e40', '0x4a7091b4', '0x4a27f0c0', '0x4a3f8fe8', '0x4a6b1228', '0x4a79d948', '0x4a3fa618', '0x4a367ab8', '0x4a31a734',
                          '0x4a31ba7c', '0x4a366328', '0x4a36c414', '0x4a36b8e0', '0x4a368818', '0x4a36956c', '0x4a3672dc', '0x4a366e28', '0x4a0236b4',
                          '0x4a021d24', '0x4a3665c8', '0x4a36aa84', '0x4a36a450', '0x4a36a568', '0x4a36a0f4'],
                 {'Sf2FightScore': SCORE, 'Sf2FightPrizeFactors': FACTORS.size, 'Sf2FightPrize': PRIZE, 'Sf2FightResults': RESULTS,
                  'Sf2FightResultRow': ROW.size, 'Sf2FightResultLabel': LABEL},
                 ['Amounts below 2^31; rounding 0x4a6b1228 with 0 digits, as 0x4a292218 sets it; no items, immunities or experience in the Reward',
                  'The schedule holds for 1/60 s a frame; the original measures real time',
                  'Fixtures: RewardsPrize rows, English words, account fields, result structure; s3e device call 0x4a000fa4 and _calloc_r 0x4a7910ac are services',
                  'Pixels are drawn by citro2d, not by the original renderer; the button of the touch screen is not drawn'],
                 **counted, place_bound=bound, place_max_difference=worst)


if __name__ == '__main__':
    main()
