#!/usr/bin/env python3
"""The brain of the opponent for the application: one Tactic, for one pack.

The Warrior of stages.xml that gives the opponent its attributes
(sf2_fight_hits.WARRIOR) names the Tactic and the BeginnerCheat. The numbers are
the words the original loaders 0x4a440fe4 / 0x4a42fbec leave, templates filled
in (OriginalFightAi.load_tactics); TacticEquivalent is the word Move +0xc8.

A Tactic of Type Tabular also needs the file of sf2_fight_tactic_tables.py, which holds its other numbers; its weights
are used as those of a Random one. Refused, because sf2/fight_ai.h has no place for them: AnimationFactors of a Random Tactic, the lists +0x48 and +0x54 of a number, names in
IgnoredEnemyAnimations.
"""
import ctypes as C
import json
import struct
import xml.etree.ElementTree as ET

from sf2_fight_ai_oracle import RANDOM_TYPE, TABULAR_TYPE, TACTIC_VALUES, OriginalFightAi, f32
from sf2_fight_cycle_oracle import TACTICS
from sf2_fight_hits import STAGES, WARRIOR
from sf2_recovery import ROOT, sha256

VALUE_WORDS = 15                        # Sf2TacticValue


def warrior():
    """(Tactic, BeginnerCheat) of the opponent; 0x4a268e70."""
    zone, battle, fight = WARRIOR
    row = ET.parse(STAGES).getroot().find(
        f"./Zones/Zone[@Name='{zone}']/Battle[@Name='{battle}']/Fight[@Name='{fight}']").findall('.//Warrior')
    if len(row) != 1 or 'NotAI' in row[0].attrib:
        raise RuntimeError(f'{WARRIOR}: {len(row)} warriors')
    return row[0].get('Tactic'), int(int(row[0].get('BeginnerCheat', 0)) > 0)


_TACTIC_SHA_CACHE = {}


def _cached_sha256(path):
    key = str(path)
    v = _TACTIC_SHA_CACHE.get(key)
    if v is None:
        v = sha256(path.read_bytes())
        _TACTIC_SHA_CACHE[key] = v
    return v


def read_tactics(world, pack):
    """After o.load_settings() and o.load_tactics()."""
    o = world.o
    name, cheat = warrior()
    t = o.read_tactic(name)
    tabular = t['type'] == TABULAR_TYPE         # sf2_fight_tactic_tables.py refuses factors of a weight that is used
    numbers = ([] if tabular else [(words, lists) for _, words, lists in t['weights']]) + [v for k in TACTIC_VALUES for v in t[k]]
    if t['type'] not in (RANDOM_TYPE, TABULAR_TYPE) or any(any(lists) for _, lists in numbers) or t['lists']['ignored_enemy']:
        raise RuntimeError(f'{name}: this Tactic is not ported')
    number = {world.moves[k]['arm']: n + 1 for n, k in enumerate(pack.chosen[0])}
    pairs = [(n, o.read32(arm + 0xc8)) for arm, n in number.items() if o.read32(arm + 0xc8)]
    if any(target not in number for _, target in pairs):
        raise RuntimeError('a TacticEquivalent is not in the pack')
    return dict(
        name=name, cheat=cheat, half_life=t['half_life'], memory=t['memory'], node=t['node'].decode(), threshold=t['threshold'],
        weights=[(n.decode(), words) for n, words, _ in t['weights']], **{k: [words for words, _ in t[k]] for k in TACTIC_VALUES},
        equivalents=[(n, number[target]) for n, target in pairs], pack_checksum=struct.unpack_from('<I', pack.data, 28)[0],
        loader='original 0x4a440fe4, 0x4a42fbec',
        sources=[dict(path=p.relative_to(ROOT).as_posix(), sha256=_cached_sha256(p)) for p in (TACTICS, STAGES)])


# ------------------------------------------------------------ the structures of sf2/fight_ai.h
def layouts(ty, ptr):
    W, I, B, P = C.c_uint32, C.c_int32, C.c_uint8, ty['P']

    def struct_of(name, fields):
        ty[name] = type(name, (C.Structure,), {'_fields_': fields})
    struct_of('TacticWeight', [('animation', ty['Text']), ('value', W * VALUE_WORDS)])
    struct_of('Tactic', [('half_life', W), ('memory', W), ('weights', P), ('weight_count', W), ('numbers', W * (6 * VALUE_WORDS))])
    struct_of('TacticState', [('words', W * 13)])
    struct_of('Mind', [('tactic', P), ('rows', P), ('node', W), ('ranged', I), ('cheat', W), ('enemy_move', W), ('own_move', W),
                       ('chances', W * 6), ('distance_error', W), ('frame_error', W), ('response', W), ('seen', W * 13), ('table', P)])
    struct_of('Ai', [('minds', P), ('registry', P), ('equivalents', P), ('equivalent_count', W), ('threshold', W), ('decisions', W)])
    struct_of('AiRules', [('pack_checksum', W), ('equivalents', P), ('equivalent_count', W), ('node', ty['Text']), ('threshold', W)])
    struct_of('SessionAi', [('rules', P), ('tactics', P * 2), ('cheat', B * 2), ('loadout', B * 2), ('tables', P), ('tables_size', P)])
    if ptr == 4:
        got = {k: C.sizeof(ty[k]) for k in AI_LAYOUTS}
        if got != AI_LAYOUTS:
            raise RuntimeError(f'AI ARM32 layouts {got}')
    return ty


AI_LAYOUTS = dict(TacticWeight=68, Tactic=376, TacticState=52, Mind=120, Ai=24, AiRules=24, SessionAi=24)
bits = lambda value: struct.unpack('<I', struct.pack('<f', value))[0]


def put_tactics(m, ty, text, data):
    """(Sf2FightAiRules, Sf2Tactic) in the memory of m."""
    def put(value):
        at = m.alloc(len(value))
        m.write(at, value)
        return at
    weights = put(b''.join(bytes(ty['TacticWeight'](text(n.encode()), (C.c_uint32 * VALUE_WORDS)(*words))) for n, words in data['weights']))
    numbers = [w for k in TACTIC_VALUES for words in data[k] for w in words]
    tactic = put(bytes(ty['Tactic'](bits(data['half_life']), bits(data['memory']), weights, len(data['weights']),
                                    (C.c_uint32 * len(numbers))(*numbers))))
    pairs = put(struct.pack(f'<{2 * len(data["equivalents"])}I', *[n for row in data['equivalents'] for n in row]) or bytes(8))
    rules = put(bytes(ty['AiRules'](data['pack_checksum'], pairs, len(data['equivalents']), text(data['node'].encode()),
                                    bits(data['threshold']))))
    return rules, tactic


# ------------------------------------------------------------ the header of the application
def tactic_lines(data):
    """The weights and errors of one Tactic: kTacticWeights, kTactic."""
    number = lambda w: f'{f32(w)!r}f'
    text = lambda s: f'{{{json.dumps(s)}, {len(s)}u}}'
    value = lambda words: '{' + ', '.join(map(number, words[:14])) + f', {words[14]}u}}'
    lines = [f'// Tactic {data["name"]} of the opponent.', 'constexpr Sf2TacticWeight kTacticWeights[] = {']
    lines += [f'    {{{text(n)}, {value(words)}}},' for n, words in data['weights']]
    lines += ['};', f'constexpr Sf2Tactic kTactic = {{{float(data["half_life"])!r}f, {float(data["memory"])!r}f, kTacticWeights, '
              f'{len(data["weights"])}u,']
    lines += [f'    {{{", ".join(map(value, data[k]))}}},' for k in TACTIC_VALUES]
    lines += ['};']
    return lines


def header_lines(data):
    text = lambda s: f'{{{json.dumps(s)}, {len(s)}u}}'
    lines = tactic_lines(data)
    if data['equivalents']:
        lines += ['constexpr Sf2TacticEquivalent kEquivalents[] = {' + ', '.join(f'{{{a}u, {b}u}}' for a, b in data['equivalents']) + '};']
    where = 'kEquivalents' if data['equivalents'] else 'nullptr'
    lines += [f'constexpr Sf2FightAiRules kAiRules = {{{data["pack_checksum"]}u, {where}, {len(data["equivalents"])}u, '
              f'{text(data["node"])}, {data["threshold"]:.9g}f}};', f'constexpr uint8_t kBeginnerCheat = {data["cheat"]}u;']
    return lines


def main():
    from sf2_fight_pack import Pack, load_world
    world = load_world(OriginalFightAi)
    world.o.load_settings()
    world.delays = world.o.read_delays()
    world.o.load_tactics()
    data = read_tactics(world, Pack(world))
    print('\n'.join(header_lines(data)))


if __name__ == '__main__':
    main()
