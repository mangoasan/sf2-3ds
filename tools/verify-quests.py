#!/usr/bin/env python3
"""Quests and experience of the port (engine/src/quest.c, account.c) vs original ARM.

Values, conditions, order and duplicates of the queue, ClearQuestQueue, SetVariable and the
experience run in the original ELF from entry to return (tools/sf2_quests_oracle.py: fixtures
and services) and in the C of the port on the host. Every result must be equal: texts and the
bits of the numbers. Then engine/tests/test_quest.c runs under ASan and UBSan.
"""
import ctypes as C
import hashlib
import json
import random
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter

import sf2_data_files as D
from sf2_quests_oracle import EVENTS, OriginalQuests
from sf2_recovery import INPUT, ROOT, sha256, temp_path

ASSETS = INPUT / 'unpacked/files/assets'
OUT = ROOT / 'build/recovery/quests'
FLAGS = ['clang', '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wconversion', '-ffp-contract=off', '-I', str(ROOT / 'engine/include')]
SOURCES = [str(ROOT / f'engine/src/{m}.c') for m in ('quest', 'account', 'data_tree')]
RELATIONS = ('Equal', 'Greater', 'GreaterEqual', 'Less', 'LessEqual')
NAN = 0x7ff8000000000000
LONGEST = 150                       # texts of the port end at 159 characters


def bits(value):
    word = struct.unpack('<Q', struct.pack('<d', value))[0]
    return NAN if value != value else word


class Port:
    """The C of the port on the host."""
    def __init__(self):
        so = temp_path('libsf2-quests.so')
        subprocess.run(FLAGS + ['-O2', '-shared', '-fPIC', *SOURCES[1:], str(ROOT / 'engine/tests/quest_bridge.c'), '-o', str(so)], check=True)
        self.lib = lib = C.CDLL(str(so))
        lib.bridge_open.argtypes = lib.bridge_progress.argtypes = [C.c_void_p, C.c_uint32]
        lib.bridge_set.argtypes = [C.c_char_p, C.c_char_p]
        lib.bridge_get.argtypes, lib.bridge_get.restype = [C.c_char_p], C.c_char_p
        lib.bridge_context.argtypes = [C.c_char_p] * 3
        lib.bridge_value.argtypes, lib.bridge_value.restype = [C.c_char_p, C.c_char_p], C.c_double
        lib.bridge_event.argtypes = lib.bridge_clear.argtypes = [C.c_char_p]
        lib.bridge_gain.argtypes, lib.bridge_gain.restype = [C.POINTER(C.c_uint32), C.POINTER(C.c_int64), C.c_int64], C.c_uint32

    @staticmethod
    def aligned(element):
        raw = D.tree(element)
        return (C.c_uint32 * (len(raw) // 4 + 1)).from_buffer_copy(raw.ljust(4 * (len(raw) // 4 + 1), b'\0')), len(raw)

    def open(self, quests):
        """quests: the <Quest> elements of the only file. Returns the number of the node of each."""
        root = ET.Element('Quests')
        root.extend(quests)
        self.memory, size = self.aligned(root)
        if not self.lib.bridge_open(self.memory, size):
            raise RuntimeError('the port refused the tree')
        nodes = {id(e): i for i, e in enumerate(root.iter())}
        return [nodes[id(q)] for q in quests]

    def value(self, text):
        out = C.create_string_buffer(160)
        number = self.lib.bridge_value(text.encode('latin1'), out)
        return out.value.decode('latin1'), bits(number)

    def queue(self):
        out = (C.c_uint32 * 64)()
        return list(out[:self.lib.bridge_queue(out)])

    def progress(self, root):
        self.table, size = self.aligned(root)
        if not self.lib.bridge_progress(self.table, size):
            raise RuntimeError('the port refused CharacterProgress')

    def gain(self, level, experience, amount):
        a, b = C.c_uint32(level), C.c_int64(experience)
        won = self.lib.bridge_gain(C.byref(a), C.byref(b), amount)
        return won, a.value, b.value


def quest(name, events=('FightEnter',), conditions=(), actions=(), **attributes):
    element = ET.Element('Quest', {'Name': name, **attributes})
    for tag, children in (('Events', [ET.Element(e) for e in events]), ('Conditions', conditions), ('Actions', actions)):
        ET.SubElement(element, tag).extend(children)
    return element


VARIABLES = {'One': '1', 'Two': '2.5', 'Word': 'ZONE_1', 'Empty': '', 'Minus': '-7', 'Big': '1000000', 'Third': '0.333333', 'Zone': 'ZONE_2', 'Odd': '1,5',
             'Name': '_One', 'Call': '?Sum(1,2)', "UpdateTo1'4'0'0Mark": '1', 'Long': '123456789', 'Dot': '.'}
CONTEXT_WORDS = ('ZONE_1|BOSS_LYNX|1', 'Win', 'Update')     # _$Fight, _$FightResult, _$ActionID
LITERALS = ['12', '1.9', '-3', '', 'ZONE_1', '1,2', '+5', '.', '0', '1', '-0', '0.1', '-1.9', '007', '-', '+', ',', '/', '1/2', '1-2', '--3', '5.5.5', '1e5',
            '1e+06', '16777217', '2147483647', '2147483648', '-2147483649', '1000000', '999999', '1234567', '99999999', '123456789012345678901234567890',
            '0.0000001', '0.333333', '0.3333334', '1000000.5', '100000.5', '2.00000017881393432617187499', 'a b', 'A', 'a', '1a', 'a1', 'nan', 'inf', '0x10',
            'ZONE_1|Tournament', 'true', '3.99999999', '-0.5', '.5', '5.', '+.5', '*', '?', '_', '_$', '_Nope', '_$Nope', ' 1', '1 ', '1 2']
NAMED = ['_' + n for n in VARIABLES] + ['_$Fight', '_$FightResult', '_$ActionID', '_$LevelUp', '_$SceneFrom', '_$SceneTo', '_$TabFrom', '_$TabTo', '_$Purchase',
                                        '_$ButtonName', '_$Iterator', '_$InLottery']
CALLS = ['?Sum(1,2)', '?Sum(1)', '?Sum()', '?Sum', '?Sub(5,3,1)', '?Multi(2,3)', '?Div(1,3)', '?Div(1,0)', '?Div(-1,0)', '?Div(1,-0)', '?Div(0,0)', '?Div(8,2,2)', '?Mod(7,3)',
         '?Mod(-7,3)', '?Mod(7,-3)', '?Mod(7,0)', '?Mod(7.9,3)', '?Mod(1)', '?Mod(1,2,3)', '?NDiv(7,2)', '?NDiv(-7,2)', '?NDiv(7,0)', '?NDiv(-7,0)', '?NDiv(0,0)',
         '?NDiv(2147483648,1)', '?NDiv(-2147483648,-1)', '?Concat(a,b,c)', '?Concat(1,2)', '?Concat(_One,b)', '?Concat(_,One)', '?Concat(_,One).X', '?Concat(?Concat(_,One),x)',
         '?Concat(01,x)', '?Concat(1.50,x)', '?Concat(1000000,x)', '?Concat(0.5000001,x)', '?Concat(a,,b)', '?Concat(,)', '?Concat()', '?Concat(a b,c)', '?Concat( a, b )',
         '?Concat(_Nope,x)', '?Concat(_Empty,x)', '?Concat(-0,x)', '?Concat(?Div(1,3),x)', '?Concat(a,?Slice(qwe,0,1))', '?Slice(abcdef,1,3)', '?Slice(abc,0,9)',
         '?Slice(abc,3,4)', '?Slice(abc,2,1)', '?Slice(abc,-1,1)', '?Slice(abc,1,1)', '?Slice(_$Fight,0,5)', '?Slice(12345,1,2)', '?Slice(abc,1)', '?Slice(abc)', '?Slice()', '?Slice(abcdef,1,3,2)', '?Concat(?Slice(abc,9,9),x)', '?Slice(abc,x,y)', '?Slice(?Concat(ab,cd),1,2)',
         '?Slice(abc,0.9,1.9)', '?Sum(0.1,0.2)', '?Sum(1234567,1)', '?Sum(1234567.5,1)', '?Sum(a,1)', '?Sum(1, 2)', '?Sum(?Sum(1,2),?Sub(4,1))', '?Sum(1,2).Foo',
         '?Sum(?Sum(1,2).A.B,1)', '?Sum(1,2', '?Sum((1),2)', '?Multi(16777217,1)', '?Multi(1000000,1000000)', '?Multi(?Multi(1000000,1000000),?Multi(1000000,1000000))',
         '?Sum(_One,_Two,_Minus)', '?Sum(_Nope,1)', '?Sum(_Call,1)', '?Sum(_Name,1)', '?Sum(1e3,1)', '?Concat(?Multi(0.5,3),|,?NDiv(9,2),|)', '?Foo(1)', '?Foo(?Sum(1,1))', '?(1)',
         '?Concat(1?Sum(2,3))', '?Concat(1?Sum(2,3),4)', '?Concat(?,x)', '?Concat(a(b)c)', '?Sum(?Sum(?Sum(?Sum(1,1),1),1),1)']


def fresh(o):
    """A new world of the original with the variables and the context of all checks."""
    o.begin()
    for name, value in VARIABLES.items():
        o.store(name, value)
    o.context(*CONTEXT_WORDS)
    o.keep()


def check_values(port, o, random_count):
    """4a208318 and 4a207bb4: text, bits of the number."""
    rng, digest, counted, shown = random.Random(20261218), hashlib.sha256(), Counter(), []
    port.open([quest('Q')])
    fresh(o)
    for name, value in VARIABLES.items():
        port.lib.bridge_set(name.encode(), value.encode())
    port.lib.bridge_context(*[w.encode() for w in CONTEXT_WORDS])

    def compare(text, kind):
        mine = port.value(text)
        word, number, _ = o.value(text)
        number = NAN if number & 0x7fffffffffffffff > 0x7ff0000000000000 else number
        o.rewind()
        counted[kind] += 1
        if port.lib.bridge_beyond() or len(word) > LONGEST or len(text.replace(' ', '')) > 2 * LONGEST:
            counted['beyond the limits of the port'] += 1
            if not kind.startswith('random'):
                raise RuntimeError(f'the limits of the port are too low for {text}')
            return
        if mine != (word, number):
            shown.append(f'value {text!r}: original {(word, hex(number))}, port {(mine[0], hex(mine[1]))}')
        digest.update(repr((text, word, number)).encode())

    for group, kind in ((LITERALS, 'literals'), (NAMED, 'variables'), (CALLS, 'calls')):
        for text in group:
            compare(text, kind)

    def number():
        kind = rng.randrange(6)
        return (str(rng.randint(-20, 20)), str(rng.randint(-3000000, 3000000)), f'{rng.uniform(-50, 50):.{rng.randint(1, 8)}f}', str(rng.randint(-2 ** 33, 2 ** 33)),
                f'{rng.uniform(-2e6, 2e6):.3f}', ''.join(rng.choice('+,-./0123456789') for _ in range(rng.randint(1, 7))))[kind]

    def plain():
        pick = rng.random()
        return number() if pick < 0.6 else rng.choice(NAMED + ['_Nope']) if pick < 0.85 else rng.choice(['a', 'ZONE_1', 'x1', '|', 'Boss'])

    def call(depth):
        name = rng.choice(('Sum', 'Sub', 'Multi', 'Div', 'Mod', 'NDiv', 'Concat', 'Slice'))
        count = 2 if name in ('Mod', 'NDiv') and rng.random() < 0.9 else 3 if name == 'Slice' and rng.random() < 0.9 else rng.randint(0, 5)
        parts = [call(depth + 1) if depth < 3 and rng.random() < 0.35 else plain() for _ in range(count)]
        if name == 'Slice' and count == 3:
            parts[1:] = [str(rng.randint(-1, 6)), str(rng.randint(-1, 12))]
        return f'?{name}({rng.choice((",", ",", ", ")).join(parts)})' + rng.choice(('', '', '', '.Zone'))

    for k in range(random_count):
        if k % 3:
            compare(call(0), 'random calls')
        else:
            compare(number() if k % 2 else plain(), 'random words')
    return digest, counted, shown


def check_texts(port, o, random_count):
    """What SetVariable 4a2f32f0 stores and what a number becomes beside a word."""
    rng, digest, counted, shown = random.Random(7), hashlib.sha256(), Counter(), []
    rows = [('V', v) for v in ('?Sum(1,2)', '?Div(1,3)', '?Div(2,3)', '?Div(1,0)', '?Div(0,0)', '1', '01', '1.50', '', '+5', 'word', 'two words', '1 2', '_One', '_Two', '_Nope', '_Empty',
                                '_$Fight', '_$ActionID', '_$LevelUp', '_Big', '1000000', '1234567.5', '123456789', '?Multi(1000000,1000000)', '?Concat(Asc_free_pass_,_Zone)',
                                '?Sum(_Counter,1)', '?Sub(0,?Div(1,8))', '?NDiv(7,2)', '?Mod(7,4)', '-0', '1,5', '.', '?Slice(_$Fight,0,5)')]
    rows += [('?Concat(Asc_,_Zone)', '0'), ('?Sum(1,2)', 'a'), ('_Word', 'b'), ('_Nope', 'c'), ('12', 'd'), ('Two', '7'), ('With space', 'e')]
    rows += [('R', f'?Div({rng.randint(-999, 999)},{rng.randint(1, 999)})') for _ in range(random_count)]
    rows += [('R', f'?Multi({rng.uniform(-5000, 5000):.2f},{rng.choice((1, 10, 1000, 100000))})') for _ in range(random_count)]
    elements = [ET.Element('SetVariable', {'Name': n, 'Value': v}) for n, v in rows]
    nodes = port.open([quest(f'Q{i}', actions=[e]) for i, e in enumerate(elements)])
    port.lib.bridge_context(*[w.encode() for w in CONTEXT_WORDS])
    for k, ((name, value), element, node) in enumerate(zip(rows, elements, nodes)):
        if k % 100 == 0:                                # what is stored stays in the heap of the original
            fresh(o)
            for known, text in VARIABLES.items():
                port.lib.bridge_set(known.encode(), text.encode())
        before = len(o.saves)
        o.set_variable(element)
        if len(o.saves) == before:
            raise RuntimeError('the original stored nothing')
        key, text = o.saves[-1]
        if o.variable(key) != text:
            raise RuntimeError('the variable of the original is not what was stored')
        port.lib.bridge_act(node)
        mine = port.lib.bridge_get(key.encode()).decode()
        counted['SetVariable'] += 1
        if mine != text:
            shown.append(f'SetVariable {name!r} = {value!r}: original {key!r} = {text!r}, port {mine!r}')
        digest.update(repr((name, value, key, text)).encode())
    return digest, counted, shown


def source_conditions():
    """Every condition of the quests of the game the port knows how to count: numbers, words, variables, arithmetic."""
    known, out = {'Sum', 'Sub', 'Multi', 'Div', 'Mod', 'NDiv', 'Concat', 'Slice'}, []
    for path in [ASSETS / 'quests.xml', *sorted((ASSETS / 'quest_extensions').rglob('*.xml'))]:
        if path.name == 'story.xml':
            continue                                    # closed by the rules of access, see docs/QUESTS.md
        for element in D.load_xml(path).iter('Conditions'):
            names = {n for e in element.iter() for k in ('Value1', 'Value2') for n in re.findall(r'\?(\w+)\(', e.get(k, ''))}
            if names <= known and len(element):
                out.append(element)
    return out


def check_conditions(port, o, random_count):
    """4a30b160 over whole <Conditions>: 4a304980, 4a3048d0, 4a304670 and the original XML loader."""
    rng, digest, counted, shown = random.Random(304670), hashlib.sha256(), Counter(), []
    texts = LITERALS + NAMED * 3 + [c for c in CALLS if 'Foo' not in c] + ['1', '0', '5', '4', '1000000', '1e+06', 'ZONE_1', '0.333333', '-0', 'inf', 'nan', '2147483647']

    def one():
        a, b = rng.choice(texts), rng.choice(texts)
        if rng.random() < 0.3:
            b = a
        elif rng.random() < 0.3:
            a, b = (str(rng.randint(-3, 3) + rng.choice((0, 0.5, 0.99))) for _ in 'ab')
        e = ET.Element(rng.choice(RELATIONS), {'Value1': a, 'Value2': b})
        if rng.random() < 0.3:
            e.set('Not', rng.choice(('1', '1', '0', 'true', 'false', '')))
        return e

    def tree(depth):
        if depth == 8 or rng.random() < 0.45 + 0.1 * depth:
            return one()
        e = ET.Element('Operator', {'Type': rng.choice(('And', 'Or'))})
        if rng.random() < 0.3:
            e.set('Not', '1')
        e.extend(tree(depth + 1) for _ in range(rng.choice((0, 1, 2, 2, 3))))
        return e

    sets = []
    for a in ('1', '2', '1.9', '-1.9', 'a', '_Nope', '_Empty', '_Big', '', '2147483648', '?Div(1,0)', '?Div(0,0)'):      # every relation over every pair
        for b in ('1', '2', '1.1', '-1', 'a', '1e+06', '_Nope', '0', '2147483647', '-2147483648', 'inf', ''):
            for relation in RELATIONS:
                sets.append(([ET.Element(relation, {'Value1': a, 'Value2': b})], 'pairs'))
    special = ['<Equal Value1="1"/>', '<Equal/>', '<Equal Value1="a b" Value2="ab"/>', '<Foo Value1="1" Value2="1"/>', '<Foo Value1="1" Value2="1" Not="1"/>', '<Foo Value1="a" Value2="a"/>',
               '<Operator Type="And"/>', '<Operator Type="Or"/>', '<Operator/>', '<Operator Not="1"/>', '<Operator><Equal Value1="1" Value2="1"/></Operator>',
               '<Operator Type="or"><Equal Value1="1" Value2="1"/></Operator>', '<Operator Type="" Not="1"><Equal Value1="1" Value2="2"/></Operator>', '<Equal Value1="1" Value2="1" Not="2"/>']
    sets += [([ET.fromstring(x)], 'special') for x in special] + [([], 'special')]
    sets += [(list(e), 'of the game') for e in source_conditions()]
    sets += [([tree(0) for _ in range(rng.choice((1, 1, 2, 3)))], 'random') for _ in range(random_count)]
    quests = [quest(f'Q{i}', conditions=c) for i, (c, _) in enumerate(sets)]
    fresh(o)
    for at in range(0, len(quests), 200):
        part = quests[at:at + 200]
        port.open(part)
        for name, value in VARIABLES.items():
            port.lib.bridge_set(name.encode(), value.encode())
        port.lib.bridge_context(*[w.encode() for w in CONTEXT_WORDS])
        for k, element in enumerate(part):
            kind = sets[at + k][1]
            theirs = o.holds(o.quest(element))
            o.rewind()
            mine = port.lib.bridge_fits(k)
            counted[kind] += 1
            counted['true'] += theirs
            if mine != theirs:
                shown.append(f'conditions ({kind}): original {theirs}, port {mine}: ' + ET.tostring(element.find('Conditions'), encoding='unicode')[:400])
            digest.update(bytes([theirs]))
    return digest, counted, shown


def check_queue(port, o, worlds):
    """4a2f82fc, 4a2f499c, 4a2f4a9c, 4a25ecf8 on small files of quests."""
    rng, digest, counted, shown = random.Random(4), hashlib.sha256(), Counter(), []
    always, never = '<Equal Value1="1" Value2="1"/>', '<Equal Value1="1" Value2="2"/>'
    for world in range(worlds):
        o.begin()
        o.context(*CONTEXT_WORDS)
        long = world % 3 == 0                           # every quest fits every event: a queue of 17 to 24
        size = rng.randint(17, 24) if long else rng.choice((3, 5, 8, 12, 15, 16, 18, 20, 22))
        spread = rng.choice((1, 2, 3, 5, 40))
        elements = []
        for k in range(size):
            attributes = {}
            if rng.random() < 0.85:
                attributes['Priority'] = str(rng.randint(-spread, spread) * rng.choice((1, 1, 100)))
            if rng.random() < 0.4:
                attributes['Group'] = '|'.join(rng.sample(('g1', 'g2', 'g3', ''), rng.randint(1, 3)))
            if not long and rng.random() < 0.15:
                attributes['AllowDoubles'] = rng.choice(('1', '0', '1'))
            events = tuple(EVENTS) if long else rng.sample(tuple(EVENTS), rng.choice((1, 1, 1, 2, 3)))
            fits = [ET.fromstring(always if rng.random() < (0.96 if long else 0.88) else never)]
            name = f'N{rng.randrange(size)}' if rng.random() < (0.03 if long else 0.15) else f'N{k}'
            elements.append(quest(name, events=events, conditions=fits, **attributes))
        nodes = port.open(elements)
        port.lib.bridge_context(*[w.encode() for w in CONTEXT_WORDS])
        place = dict(zip(nodes, range(size)))
        objects = {o.add(e): k for k, e in enumerate(elements)}
        running = None

        def compare(what):
            theirs = [objects[p] for p in o.queue()]
            mine = [place[n] for n in port.queue()]
            counted['queues'] += 1
            counted['longer than 16'] += len(theirs) > 16
            counted['longest'] = max(counted['longest'], len(theirs))
            digest.update(bytes(theirs) + b'\xff')
            if theirs != mine:
                shown.append(f'world {world}, {what}: original {theirs}, port {mine}; priorities {[e.get("Priority", "0") for e in elements]}')
            return theirs == mine

        for step in range(rng.randint(3, 7)):
            if len(o.queue()) + size > 24 and any(e.get('AllowDoubles') == '1' for e in elements):
                break                                   # the queue of the port ends at 24
            action = rng.random()
            if action < 0.6 or not o.queue():
                event = rng.choice(tuple(EVENTS))
                theirs, mine = o.event(event), port.lib.bridge_event(event.encode())
                counted['events'] += 1
                what = f'event {event}'
                if theirs != mine:
                    shown.append(f'world {world}, {what}: original says {theirs}, port {mine}')
            elif action < 0.75 and running is None:
                running = o.queue()[0]                  # as 4a30a430 leaves the first one
                o.set_running(running, True)
                port.lib.bridge_running(1)
                what = 'running'
            else:
                names = rng.choice((None, None, 'g1', 'g2', 'g1|g3', 'N0|N1|N2', 'N3', 'nobody', '|'.join(f'N{rng.randrange(size)}' for _ in range(4)), 'g1||N4'))
                element = ET.Element('ClearQuestQueue', {} if names is None else {'Name': names})
                o.clear_queue(element)
                port.lib.bridge_clear(names.encode() if names is not None else None)
                counted['clears'] += 1
                what = f'ClearQuestQueue {names}'
            if not compare(what):
                break
    return digest, counted, shown


def check_experience(port, o, random_count):
    """4a2901c8 -> 4a28fe44 with the thresholds the original loads from CharacterProgress.xml."""
    rng, digest, counted, shown = random.Random(52), hashlib.sha256(), Counter(), []
    root = ET.parse(ASSETS / 'CharacterProgress.xml').getroot()
    table = [int(t.get('Exp')) for t in root.iter('Threshold')]
    last = len(table)
    o.begin()
    if o.load_progress(root) != last:
        raise RuntimeError('the original has another number of thresholds')
    port.progress(root)
    o.keep()
    rows = []
    for level in range(1, last + 1):
        limit = table[level - 1]
        for have in {0, 1, limit - 1, limit // 2, min(limit, 30000000) - 1}:
            for gain in {0, 1, limit - have - 1, limit - have, limit - have + 1, limit - have + sum(table[level:level + 3]), 30000000, 100000000, 900000000}:
                if gain >= 0 and have + gain < 2 ** 31:
                    rows.append((level, have, gain))
    for _ in range(random_count):
        level = rng.randint(1, last)
        have = rng.randrange(table[level - 1])
        rows.append((level, have, int(10 ** rng.uniform(0, 8.9))))
    for level, have, gain in rows:
        o.set_player(level, have)
        told, new_level, now = o.gain(gain)
        o.rewind()
        won, mine_level, mine = port.gain(level, have, gain)
        counted['gains'] += 1
        counted['new levels'] += new_level - level
        counted['several at once'] += new_level > level + 1
        counted['at the last level'] += level == last
        if (new_level, now, told != 0) != (mine_level, mine, won != 0) or (won and won != new_level - level):
            shown.append(f'level {level}, {have} + {gain}: original {told} {new_level} {now}, port {won} {mine_level} {mine}')
        if ('Experience', now) not in o.saved:
            raise RuntimeError('the original saved another experience')
        digest.update(struct.pack('<5q', level, have, gain, new_level, now))
    return digest, counted, shown


def sanitizer():
    """test_quest.c: the save file, full tables, senseless expressions, a queue to its end."""
    tree = ET.Element('Quests')
    tree.extend([quest('A', actions=[ET.Element('SetVariable', Name='X', Value='?Sum(_X,1)'), ET.Element('Wait', Frames='3'), ET.Element('Activate', ActionID='Go')], Priority='2'),
                 quest('B', events=('Activate',), conditions=[ET.Element('Equal', Value1='_$ActionID', Value2='Go')], actions=[ET.Element('ForceExecution', Name='C')]),
                 quest('C', events=(), actions=[ET.fromstring('<Dialog><Button Type="Left"><SetVariable Name="L" Value="1"/></Button><Button Type="Right"/></Dialog>'),
                                                ET.Element('ClearQuestQueue', Name='g')]),
                 quest('D', actions=[ET.Element('GiveCurrency', Type='Money', Value='5'), ET.Element('ClearQuestQueue')], Priority='-5', Group='g'),
                 quest('E', actions=[ET.Element('ChangeScene', Destination='Map')], Unresumable='1'),
                 *[quest(f'F{k}', Priority=str(k % 4), Group='g' if k % 3 else 'h') for k in range(26)]])
    path = OUT / 'quests-test.sf2'
    D.write_tree(path, tree)
    out = temp_path('test-quest-sanitize')
    subprocess.run(FLAGS + ['-O1', '-g', '-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-fno-omit-frame-pointer', *SOURCES, str(ROOT / 'engine/tests/test_quest.c'),
                            '-o', str(out)], check=True)
    run = subprocess.run([str(out), str(path)], capture_output=True, text=True)
    if run.returncode:
        raise SystemExit(f'test_quest: exit {run.returncode}\n{run.stdout}{run.stderr[-3000:]}')
    return run.stdout.strip()


def main():
    scale = 0.1 if '--quick' in sys.argv else 1.0
    OUT.mkdir(parents=True, exist_ok=True)
    port, o = Port(), OriginalQuests()
    digest, measured, differences = hashlib.sha256(), {}, []
    o.begin()
    for title, check, count in (('values', check_values, 12000), ('stored', check_texts, 250), ('conditions', check_conditions, 4000), ('queue', check_queue, 700),
                                ('experience', check_experience, 1500)):
        part, counted, shown = check(port, o, int(count * scale))
        digest.update(part.digest())
        measured[title] = dict(counted)
        differences += shown
        print(f'{title}:', ', '.join(f'{k} {v}' for k, v in counted.items()), f'; differences {len(shown)}', flush=True)
        for line in shown[:12]:
            print('  ', line)
    if differences:
        raise SystemExit(f'FAIL quests: {len(differences)} differences')
    tested = sanitizer()
    unused = [hex(a) for a, n in o.entered.items() if not n]
    if unused:
        raise SystemExit(f'original functions that never ran: {unused}')
    files = ['engine/src/quest.c', 'engine/src/account.c', 'engine/src/data_tree.c', 'engine/include/sf2/quest.h', 'engine/include/sf2/account.h', 'engine/tests/quest_bridge.c',
             'engine/tests/test_quest.c', 'tools/sf2_quests_oracle.py', 'tools/sf2_fight_hud_oracle.py', 'tools/sf2_recovery.py', 'tools/verify-quests.py']
    report = dict(status='pass', quick=scale != 1.0, original_sha256=sha256((INPUT / 'ShadowFight2.elf').read_bytes()), measured=measured,
                  original_calls={hex(a): n for a, n in o.entered.items()}, sanitizer_run=tested, result_sha256=digest.hexdigest(),
                  implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in files},
                  limitations=['The C runs on the host only, not in an ARM11 ELF: quest.c is in no engine ELF yet',
                               'Quests are marked as running by their own word; Actions other than SetVariable and the body of ClearQuestQueue are not run',
                               'Functions that ask the game (Fight, Battle, Player, Item, Purchase ...) and UniformIntRandom are not compared',
                               'The queue of the port ends at 24 quests, texts at 159 characters, calls at 6 arguments; the original has no such ends'])
    (ROOT / 'build/recovery/quests-validation.json').write_text(json.dumps(report, indent=2) + '\n')
    print(tested)
    print('PASS quests; digest', digest.hexdigest())


if __name__ == '__main__':
    main()
