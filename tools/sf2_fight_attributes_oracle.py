"""Totals of a player by the original 0x4a6d559c (OriginalPlayer of verify-fight-attributes.py) for other verifiers."""
import importlib.util

from sf2_recovery import ROOT

spec = importlib.util.spec_from_file_location('fight_attributes', ROOT / 'tools/verify-fight-attributes.py')
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)


def player_totals(worn, level):
    """[(name, number)] of a player with the items {slot: Item}, each without an upgrade, at a level."""
    o = A.OriginalPlayer()
    items = [(A.ET.Element(i.tag, dict(i.attrib)), None) for slot, i in worn.items() if slot in A.WEARABLE]
    return [(n.encode(), v) for (_, n), v in zip(o.keys, o.totals(items, level, []))]
