#!/usr/bin/env python3
"""What the shop shows of an enchantment (docs/SHOP_LAYOUT.md, 3): game/perks.sf2 with the Perks of <Enchantments>.

0x4a6e0f48: Alias is the name, Description the text behind it with numbers {expression of <Set>}, the picture is <Image>.png of image/enchantments; the
number of the row is <Set BarSetAttribute> + BarShift. The expressions are worked out here, with the <Set> of the definition."""
import ast
import operator
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import sf2_battles as B
import sf2_data_files as D
import sf2_fight_triggers as FT

OPERATIONS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def number(text, values):
    """One {expression}; the result has six digits, as the interpreter of the original prints it."""
    def run(n):
        if isinstance(n, ast.BinOp):
            return OPERATIONS[type(n.op)](run(n.left), run(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -run(n.operand)
        if isinstance(n, ast.Constant):
            return float(n.value)
        raise ValueError(text)
    plain = re.sub(r'_(\w+)', lambda m: f'({values[m[1]]})', text)
    return f'{run(ast.parse(plain.strip(), mode="eval").body):g}'


def definitions():
    return {p.get('Name'): p for p in FT.preprocess(ET.parse(FT.PERKS).getroot()) if p.tag == 'Perk'}


def of_items():
    """Names of the Perks some item has. RANGED_VAL17_AXE names one with a space behind it, which no definition has."""
    of_list = {p.get('Name') for i in ET.parse(B.ITEMS).getroot().iter('Item') for e in i.findall('Enchantments') for p in e}
    of_forge = {p.get('Name') for p in ET.parse(Path(B.ITEMS).with_name('forge.xml')).getroot().iter('Perk') if '_SET_' not in p.get('Name') or p.get('Name') in FT.SET}
    return sorted((of_list | of_forge) & set(definitions()))


def icons():
    ready = definitions()
    return sorted({ready[n].get('Image') for n in of_items()})


def pictures():
    """<Perks>: name and picture of every Perk of perks.xml that has one; those of the items also with Alias, Text, Aspect and Shift."""
    out, ready, seen = ET.Element('Perks'), definitions(), set()
    worn = of_items()
    for p in ET.parse(FT.PERKS).getroot().iter('Perk'):
        name = p.get('Name')
        if name in worn:
            p = ready[name]
        if not name or not p.get('Image') or name in seen:
            continue
        seen.add(name)
        row = ET.SubElement(out, 'Perk', Name=name, Image=p.get('Image'))
        if name in worn:
            values = dict(p.find('Set').attrib)
            key, *numbers = re.split(r'[{}]+', p.get('Description', '').strip('{}'))         # that of a set has no text
            row.set('Alias', p.get('Alias'))
            row.set('Text', key)
            for i, one in enumerate(n for n in numbers if n):
                row.set(f'N{i}', number(one, values))
            row.set('Aspect', values[p.get('BarSetAttribute')] if p.get('BarSetAttribute') in values else '0')
            row.set('Shift', p.get('BarShift', '0'))
    return out


if __name__ == '__main__':
    destination = Path(sys.argv[1])
    print(len(D.write_tree(destination / 'romfs/game/perks.sf2', pictures())), 'bytes; icons:', *icons())
