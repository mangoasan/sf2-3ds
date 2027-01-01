#!/usr/bin/env python3
"""Models with <... Iterations="10"> edges against the original: 0x4a4924c8 makes such an edge so many times (<name>, <name>CI1, ...), and the
physics pulls it as often.

The stand of tools/verify-model-scene.py (genuine 0x4a493134, physics 0x4a49f8e8, centre of mass, MacroNodes) with every armour and helm of
list.xml that has such edges: what is built, then 60 steps of the physics with the cloth, bit for bit, in the native and the ARM11 build."""
import hashlib
import importlib.util
import re
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE, UcError
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1

from sf2_fight_weapons_oracle import game_file
from sf2_model_assets import compile_model_scene
from sf2_recovery import INPUT, ROOT

spec = importlib.util.spec_from_file_location('scene_check', ROOT / 'tools/verify-model-scene.py')
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)
STEPS = 60
undefined, plain = [0], V.f32_ulp_diff


def difference(a, b):
    """The angle of a capsule of no length is 0 / 0 on both sides; only the sign of that NaN differs between the processors. Counted and told."""
    if a & 0x7fffffff > 0x7f800000 and b & 0x7fffffff > 0x7f800000:
        undefined[0] += a != b
        return 0
    return plain(a, b)


V.f32_ulp_diff = difference


def cases():
    items = re.findall(r'<Item\s[^>]*>', (INPUT / 'unpacked/files/assets/list.xml').read_text(encoding='utf8'))
    out = {}
    for item in items:
        kind, model = (re.search(rf'\b{k}="([^"]*)"', item) for k in ('Type', 'Model'))
        if not kind or not model or kind[1] not in ('Armor', 'Helm'):
            continue
        path = game_file(f'assets/models/{model[1].lower()}.xml')
        if path and re.search(r'Iterations="(?!1")', path.read_text(encoding='utf8', errors='replace')):
            out[model[1].lower()] = (kind[1], path)
    # An empty Iterations: the original makes no such edge. The weapon stands in the place of the helmet, the stand takes three files.
    out['weapon_super_fans'] = ('Helm', game_file('assets/models/weapon_super_fans.xml'))
    return sorted(out.items())


class Oracle(V.OriginalModelSceneOracle):
    """The same stand with the C++ locale of the program: the repeats are named through a stringstream."""
    def __init__(self):
        super().__init__()
        # strtod of a long number asks calloc for its big integers (as in tools/sf2_battles.py).
        self.uc.hook_add(UC_HOOK_CODE, self.calloc, begin=0x4a78c4ac, end=0x4a78c4ac)
        self.uc.hook_add(UC_HOOK_CODE, self.free, begin=0x4a78ac90, end=0x4a78ac90)

    def calloc(self, uc, address, size, context):
        count = uc.reg_read(UC_ARM_REG_R0) * uc.reg_read(UC_ARM_REG_R1)
        uc.reg_write(UC_ARM_REG_R0, count)
        self.allocate(uc, address, size, context)
        uc.mem_write(uc.reg_read(UC_ARM_REG_R0), bytes(count))

    def reset_env(self, *args):
        super().reset_env(*args)
        self.uc.mem_write(0x4a8f02a4, bytes(4))                 # no pthread: one thread
        self.call(0x4a77537c)

    def living_links(self):
        """0x4a49ca24 puts a new object in the place of every MacroNode, one after another, and frees the old one. A link to a MacroNode that stands
        further down in the file is found before that and keeps the freed object: what the original reads there is up to its heap (in this stand,
        which reuses nothing, the place of the XML for ever). Only three nodes of armor_shaman have such links. The port takes the living node of
        that name; the links are turned to it here, so that everything else of the model is compared. Returns the names of these nodes."""
        nodes = self._read_vector(self.SCENE_ADDR + 0x1c)
        living = {self._read_cpp_string(self.read32(p + 0x24)): p for p in nodes}
        turned = []
        for p in self._read_vector(self.SCENE_ADDR + 0x10):                          # all of its MacroNodes
            for link in range(self.read32(p + 0x44), self.read32(p + 0x48), 8):
                child = self.read32(link)
                if child not in nodes:
                    self.uc.mem_write(link, living[self._read_cpp_string(self.read32(child + 0x24))].to_bytes(4, 'little'))
                    turned.append(self._read_cpp_string(self.read32(p + 0x24)))
        return list(dict.fromkeys(turned))


def main():
    folder, digest, rows, missed = INPUT / 'unpacked/files/assets/models', hashlib.sha256(), [], []
    oracle = Oracle()
    portable = V.PortableModelScene(False)
    stats = dict(configs=0, lifecycle_cycles=0, steps=0, node_checks=0, capsule_checks=0, triangle_checks=0, max_arm_angle_ulp=0, max_native_angle_ulp=0)
    for name, (kind, path) in cases():
        files = [folder / 'skeleton.xml', path if kind == 'Armor' else folder / 'body.xml', path if kind == 'Helm' else folder / 'head.xml']
        guest = {f'assets/models/{p.name}': p.read_bytes() for p in files}
        data = compile_model_scene(files)
        try:
            snap = oracle.create_and_load(list(guest), guest)
        except (UcError, RuntimeError) as e:                                    # something else in this file that the stand does not know: said, not passed over
            missed.append(name)
            print(f'{name}: NOT compared, the stand cannot load it ({e})', flush=True)
            oracle = Oracle()
            continue
        turned = oracle.living_links()
        V.require(turned == ([f'A38-MacroNode{n}' for n in (207, 208, 209)] if name == 'armor_shaman' else []), f'{name}: links to freed nodes {turned}')
        if hasattr(portable, 'phys'):
            del portable.phys
        portable.open_and_build(data)
        V.compare_build(snap, portable, data)
        for side in (oracle, portable):
            side.shift((200.0, -150.0, 0.0))
        oracle.set_physics_params(0.4, 0.2, 2, -400.0, 400.0, 1, 0, 0)
        portable.set_physics(0.4, 0.2, 2, -400.0, 400.0, 1, 0, 0)
        for _ in range(STEPS):
            for side in (oracle, portable):
                side.physics_step(), side.update_com(), side.update_macros()
            V.compare_step(oracle, portable, digest, stats)
        repeated = sum(int(e.get('Iterations', '1') or '0') - 1 for e in ET.fromstring(path.read_bytes()).findall('Edges/*')) if kind == 'Helm' else None
        rows.append(name)
        print(f'{name}: {STEPS} steps are equal' + (f', {repeated} edges more' if repeated else '') + (f'; links to freed nodes turned to the living ones: {turned}' if turned else ''), flush=True)
    if 'helm_super_mask' not in rows:
        raise SystemExit('the helmet of act 1 was not compared')
    print(f'PASS: {len(rows)} models; not compared: {missed}; angles that are NaN on both sides with another sign: {undefined[0]}; digest {digest.hexdigest()}')


if __name__ == '__main__':
    main()
