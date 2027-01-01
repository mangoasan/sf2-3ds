"""Offline conversion of original <Transitions> XML into typed records.

The conversion follows the original parsers so that the verifier can prove
it against them record by record (tools/verify-move-transition.py):

  0x4a47a7e0  every child element of <Transitions> is a 0x14-byte record
              (0x4a47fe68 zeroes it); first <Conditions> child -> 0x4a47a3e4;
              FirstFrame present -> byte 0, as_int; FrameShift present ->
              byte 1, as_int (checked second, so it wins)
  0x4a47a3e4  factory 0x4a465374 per child element, then the base parse
              0x4a458ab0: Not (as_bool), Player (default "Me", 0x4a704424).
              The enum 0x4a474dd0 maps a name missing from its map to 0x15,
              so an unknown tag constructs the event condition 0x4a45aee0
              ("MovesParser::eventsParse - unknown event"); nothing is skipped
  0x4a45999c  CurrentAnimation (kind 10): Name present -> string (may be
              empty), "$NoAnimation$" flag; Physics as_bool
  0x4a45b4f4  CurrentInterval (kind 9): Name as_string(""); Type absent 0,
              Attack 4, Block 5, Invulnerable 6; any other present Type
              leaves +0x14 unwritten and is refused here
  0x4a45d088  Operator (kind 8): Type "Or" -> 1, otherwise 0; children by
              0x4a465254 (factory + base parse)

  0x4a463624  RoundStage (kind 1): Name as_string("")
  0x4a45d630  ModExists (kind 0x14): Name as_string(""), Perk as_string("")
              (the only kind carrying a 'perk' key)
  0x4a4624d8  Name (kind 0x11): Value as_string("") into 'name'
  0x4a463294  Player (kind 6): byte +0x14 = (Number as_int(1) == 1) into 'type'
  0x4a463b6c  RoundResult (kind 0xc): Name Victory 1 / Defeat 2 / else 0 into
              'type', Type Timeout 1 / Ringout 2 / else 0 into 'round_type'
  0x4a459320  Bullets (kind 0xe): Type MagicBullet 0 / RaidChargeBullet 1 into
              'type' (other types are refused), Min as_int(0) / Max
              as_int(2000000000) into 'range_min' / 'range_max'; the ctor
              zeroes Min when the global byte 0x4a90ca34 is set (bss, 0 at
              parse time; the oracle asserts it)
  0x4a45b150  Health (kind 7): Min / Max as_float(0.0) into 'min_bits' /
              'max_bits' (binary32 bits)
  0x4a46300c  PhysicsFrameNumber (kind 0xb): Min / Max as_float(-1.0) into
              'min_bits' / 'max_bits'
  0x4a45c628  Keys (kind 4): direct and mirrored KeyInfo of
              sf2_input_keys_assets.condition_keys (the only kind carrying a
              'keys' key); an unknown key Type is refused

Every other tag (other kinds, unknown names) is refused: not ported.
"""
import re
import struct

from sf2_input_keys_assets import condition_keys

PLAYER = {'Me': 1, 'Enemy': 2, 'Parent': 3, 'Child': 4, 'Both': 5, 'Null': 0}
INTERVAL_TYPE = {'Attack': 4, 'Block': 5, 'Invulnerable': 6}
KIND = {'CurrentAnimation': 10, 'CurrentInterval': 9, 'Operator': 8, 'RoundStage': 1, 'ModExists': 0x14,
        'Keys': 4, 'Name': 0x11, 'Player': 6,
        'RoundResult': 0xc, 'Bullets': 0xe, 'Health': 7, 'PhysicsFrameNumber': 0xb}
class Unsupported(ValueError):
    pass


def as_bool(value):
    """pugixml xml_attribute::as_bool(false)."""
    return 1 if value and value[0] in '1tTyY' else 0


def as_int(value):
    """pugixml xml_attribute::as_int(0), restricted to plain decimal input."""
    if not re.fullmatch(r'-?[0-9]+', value or ''):
        raise Unsupported(f'non-decimal integer attribute {value!r}')
    number = int(value)
    if not -0x80000000 <= number <= 0x7fffffff:
        raise Unsupported(f'integer attribute out of range {value!r}')
    return number


def as_float_bits(value, default):
    """pugixml xml_attribute::as_float(default) as binary32 bits, restricted
    to plain decimal input (strtod then a float conversion)."""
    if value is None:
        return struct.unpack('<I', struct.pack('<f', default))[0]
    if not re.fullmatch(r'-?[0-9]+(\.[0-9]+)?', value):
        raise Unsupported(f'non-decimal float attribute {value!r}')
    return struct.unpack('<I', struct.pack('<f', float(value)))[0]


def player_type(value):
    """0x4a704424 on as_string("Me"); unknown names log and give 0."""
    return PLAYER.get('Me' if value is None else value, 0)


def condition(element):
    tag = element.tag
    if tag not in KIND:
        raise Unsupported(f'Move Condition {tag!r} is not ported')
    out = dict(kind=KIND[tag], negate=as_bool(element.get('Not')), player=player_type(element.get('Player')),
               type=0, name=b'', has_name=0, no_animation=0, physics=0, children=[])
    if tag == 'CurrentAnimation':
        name = element.get('Name')
        if name is not None:
            out['name'] = name.encode()
            out['has_name'] = 1
            out['no_animation'] = int(name == '$NoAnimation$')
        out['physics'] = as_bool(element.get('Physics'))
    elif tag == 'CurrentInterval':
        out['name'] = element.get('Name', '').encode()
        kind = element.get('Type')
        if kind is not None:
            if kind not in INTERVAL_TYPE:
                raise Unsupported(f'CurrentInterval Type {kind!r} leaves +0x14 unwritten')
            out['type'] = INTERVAL_TYPE[kind]
    elif tag == 'RoundStage':
        out['name'] = element.get('Name', '').encode()
    elif tag == 'ModExists':
        out['name'] = element.get('Name', '').encode()
        out['perk'] = element.get('Perk', '').encode()
    elif tag in ('Health', 'PhysicsFrameNumber'):
        default = 0.0 if tag == 'Health' else -1.0
        out['min_bits'] = as_float_bits(element.get('Min'), default)
        out['max_bits'] = as_float_bits(element.get('Max'), default)
    elif tag == 'RoundResult':
        out['type'] = {'Victory': 1, 'Defeat': 2}.get(element.get('Name', ''), 0)
        out['round_type'] = {'Timeout': 1, 'Ringout': 2}.get(element.get('Type', ''), 0)
    elif tag == 'Bullets':
        kind = element.get('Type', '')
        if kind not in ('MagicBullet', 'RaidChargeBullet'):
            raise Unsupported(f'Bullets Type {kind!r} is not ported')
        out['type'] = int(kind == 'RaidChargeBullet')
        out['range_min'] = as_int(element.get('Min', '0'))
        out['range_max'] = as_int(element.get('Max', '2000000000'))
    elif tag == 'Name':
        out['name'] = element.get('Value', '').encode()
    elif tag == 'Player':
        number = element.get('Number')
        out['type'] = int((1 if number is None else as_int(number)) == 1)
    elif tag == 'Keys':
        try:
            out['keys'] = condition_keys(element)
        except KeyError as error:
            raise Unsupported(f'Keys Type {error} is not mapped') from None
    else:
        out['type'] = int(element.get('Type', '') == 'Or')
        out['children'] = conditions(element)
    return out


def conditions(parent):
    return [condition(child) for child in parent]


def transition(element):
    frame_shift, frame = 0, 0
    if element.get('FirstFrame') is not None:
        frame_shift, frame = 0, as_int(element.get('FirstFrame'))
    if element.get('FrameShift') is not None:
        frame_shift, frame = 1, as_int(element.get('FrameShift'))
    found = element.find('Conditions')
    return dict(frame_shift=frame_shift, frame=frame, conditions=conditions(found) if found is not None else [])


def transitions(element):
    """One <Transitions> element -> list of records (MoveInfo +0x40 order)."""
    return [transition(child) for child in element]


def walk(tree):
    """Every condition of a record list or condition list, depth first."""
    stack = list(reversed(tree))
    while stack:
        item = stack.pop()
        if 'conditions' in item:
            stack.extend(reversed(item['conditions']))
            continue
        yield item
        stack.extend(reversed(item['children']))
