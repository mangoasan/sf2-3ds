"""Move <Events> element -> the portable Sf2MoveEventSpec fields.

Checked against the genuine 0x4a47a2ac / 0x4a4693f4 / 0x4a46608c objects by
tools/verify-move-event.py for every event of the expanded moves.xml and the
fixtures. Not a general pugixml re-implementation: unknown tags (logged and
dropped by the factory), IntervalStart (its post-parse static guard is not run
by the oracle) and unknown Player strings raise Unsupported.
"""

TYPES = {'RoundStageStart': 1, 'KeyPressed': 2, 'KeyReleased': 3, 'Hit': 6, 'Strike': 7, 'AnimationStart': 9,
         'AnimationEnd': 10, 'IntervalEnd': 12, 'EveryFrame': 13, 'Birth': 14, 'ModExpires': 15}
PLAYERS = {'Null': 0, 'Me': 1, 'Enemy': 2, 'Parent': 3, 'Child': 4, 'Both': 5}
STAGES = {'StartStance': 1, 'Fight': 2, 'EndStance': 3, 'PeacefulStart': 4, 'ShopPurchase': 5, 'PeacefulRestore': 6,
          'TryOn': 7}   # 0x4a4c562c; others log and give 0


class Unsupported(Exception):
    pass


def as_bool(text):
    """pugixml xml_attribute::as_bool(false): first character 1/t/T/y/Y."""
    return int(bool(text) and text[0] in '1tTyY')


def event_spec(element):
    if element.tag not in TYPES:
        raise Unsupported(element.tag)
    player = element.get('Player', 'Me')
    if player not in PLAYERS:
        raise Unsupported(f'Player {player!r}')
    kind = TYPES[element.tag]
    name = element.get('Name', '').encode()
    return dict(type=kind, name=name, type_name=element.get('Type', '').encode(),
                negate=as_bool(element.get('Not', '')), player=PLAYERS[player],
                stage=STAGES.get(name.decode(), 0) if kind == 1 else 0,
                stage_logged=int(kind == 1 and name.decode() not in STAGES))
