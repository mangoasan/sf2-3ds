#!/usr/bin/env python3
"""The difficulty rating of a fight (engine/src/difficulty.c) against the original ARM code, bit for bit.

For every player and fight the original runs from entry to return, as its two readers call it: 0x4a6bdc2c for the quests and 0x4a6c2f0c
for the panel of the map, both with 0x4a2a7114 inside (tools/sf2_difficulty_assets.py: what is genuine, what is a fixture). The C reads
game/ratings.sf2, items.sf2 and progress.sf2 made here from the same data. Compared: the rating, the two sides R when the original
counts them (0x4a6d9644), the attributes of the player. Builds: the host, the host under ASan and UBSan, ARM11 softfp and hardfp.

  all the fights of the played zones x 3 players, those of the eclipse and of the Ascension included, and every rule their battle can draw; 300 random
  players x 6 fights; made-up fights for the branches no fight of these zones has; the functions of the library over all whole numbers the formula can meet; damaged files; mutants that must be caught.
The original runs in several machines at once, each with a part of the fights (sf2_difficulty_assets.PARTS).
"""
import copy
import ctypes as C
import json
import multiprocessing
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R0

import sf2_battles as B
import sf2_data_files as D
import sf2_difficulty_assets as A
from sf2_recovery import ROOT, Arm11Reader, sha256

MODULES = ('pow2', 'fight_player', 'shop', 'account', 'data_tree', 'quest')         # difficulty.c is inside of the test
HOST = ['clang', '-std=c11', '-g', '-Wall', '-Wextra', '-Werror', '-Wconversion', '-fno-fast-math', '-I', str(ROOT / 'engine/include')]
IMAGE = 'devkitpro/devkitarm@sha256:116afba8df8453961de2936ffab20dd441edf4d682856c1ec8b0e53d7ed0bbf5'
JOB, RESULT = struct.Struct('<3Ii56s336s6I336sI'), struct.Struct('<5I7i')
PLAYERS, FIGHTS_OF_A_PLAYER = 300, 6
MUTANTS = {
    'no shift of the attack': ('strength = strength + shifts[a];', ''),
    'no limit of one blow': ('if (!(value < 1.0f)) value = 1.0f;', ''),
    'the correction counts once': ('    x = x + x;\n', ''),
    'the panel forgets the lent items': ('if (reader == SF2_DIFFICULTY_PANEL)', 'if (0 && reader == SF2_DIFFICULTY_PANEL)'),
    'the eclipse makes nothing harder': ('sf2_quests_eclipse(account) ? 1u : 0u', '0u * (uint32_t)sf2_quests_eclipse(account)'),
    'the first opponent leveling': ('if (now < best) best = now;', 'if (now < best && !i) best = now;'),
}
# Branches no fight of the two zones has. The base is a fight with one opponent.
MADE_UP = {
    'deltas': '''<Rules><Attributes ApplyTo="Player" WeaponDamage="7.5" RangedDamage="3.25" BodyDefense="4" DamageFactor="1234.7"/>
        <Attributes ApplyTo="Bot" UnarmedDamage="-4.25" HeadDefense="9.9" DamageFactor="-801.2"/><Attributes ApplyTo="All" MagicDamage="2" BodyDefense="-6.5"/></Rules>''',
    'resistance': '<Rules><Resistance Name="Resistance_2" Value="300"/><RatingEvaluation RatingCorrection="1.5"/></Rules>',
    'resistances': '<Rules><Resistance Name="Resistance_2" Value="250"/><Resistance Name="Resistance_2" Value="1000"/><RatingEvaluation EnemyRating="3"/></Rules>',
    'ratings': '<Rules><RatingEvaluation PlayerRating="2.5" EnemyRating="-1" RatingCorrection="-3"/></Rules>',
    'lent': '<Rules><EquipItem Name="WEAPON_SUPER_AXES"/><EquipItem Name="RANGED_THROWING_DAGGERS" ApplyTo="All"/><EquipItem Name="NoMagic" ApplyTo="Bot"/></Rules>',
    'eclipse': '''<Rules><Attributes ApplyTo="Bot" Eclipse="1" WeaponDamage="32.5" BodyDefense="32" DamageFactor="4000"/>
        <Attributes ApplyTo="Player" Eclipse="0" UnarmedDamage="3.25" HeadDefense="-7"/><Attributes ApplyTo="All" Eclipse="1" BodyDefense="-6.5"/>
        <Attributes ApplyTo="Bot" WeaponDamage="2"/></Rules>''',
    'lent for nothing': '<Rules><EquipItem Name="ARMOR_BLOOD_MASTER" NoAttributeChange="1"/><EquipItem Name="HELM_TAIL" ApplyTo="Bot"/></Rules>',
}


def require(ok, what):
    if not ok:
        raise SystemExit(f'FAIL: {what}')


def say(text):
    print(f'{time.time() - STARTED:6.0f} s  {text}', flush=True)


# ------------------------------------------------------------ the builds
def host(folder, name, extra=(), source=None):
    """An executable of the test; source: another text of difficulty.c."""
    test = ROOT / 'engine/tests/test_difficulty.c'
    if source is not None:
        place = folder / name.replace(' ', '-')
        (place / 'src').mkdir(parents=True)
        (place / 'tests').mkdir()
        (place / 'src/difficulty.c').write_text(source)
        test = place / 'tests/test_difficulty.c'
        shutil.copy(ROOT / 'engine/tests/test_difficulty.c', test)
    out = folder / ('run-' + name.replace(' ', '-'))
    subprocess.run([*HOST, *extra, str(test), *(str(ROOT / f'engine/src/{m}.c') for m in MODULES), '-o', str(out)], check=True)
    return out


def arm(folder):
    """The two ELF files, with the flags of engine/Makefile, in the pinned image."""
    work = folder / 'arm'
    for part in ('src', 'include', 'tests'):
        shutil.copytree(ROOT / 'engine' / part, work / part)
    common = '-march=armv6k -mtune=mpcore -marm -mfpu=vfp -mno-unaligned-access'
    flags = f'{common} -std=c11 -O2 -g -Wall -Wextra -Werror -Wconversion -fno-fast-math -ffp-contract=off -ffreestanding -fno-builtin -Iinclude'
    sources = ' '.join(['tests/test_difficulty.c', *(f'src/{m}.c' for m in MODULES), 'tests/arm_memory.c', 'tests/arm_text_runtime.c'])
    script = ['set -e', 'G=$DEVKITARM/bin/arm-none-eabi-gcc']
    for name, abi in (('softfp', '-mfloat-abi=softfp'), ('hardfp', '-mfloat-abi=hard -mtp=soft')):
        script.append(f'$G {flags} {abi} -nostdlib -Wl,-Ttext=0x00100000,-e,difficulty_job {sources} -Wl,--start-group -lm -lc -lnosys -lgcc -Wl,--end-group -o {name}.elf')
    (work / 'make.sh').write_text('\n'.join(script) + '\n')
    subprocess.run(['docker', 'run', '--rm', '--network', 'none', '-v', f'{work}:/work', '-w', '/work', IMAGE, 'sh', 'make.sh'], check=True)
    return {name: work / f'{name}.elf' for name in ('softfp', 'hardfp')}


class Arm:
    FILES, WORK = 0x30000000, 0x31000000

    def __init__(self, path, payloads):
        self.m = Arm11Reader(path)
        self.m.uc.mem_map(self.FILES, 0x1000000)
        self.m.uc.mem_map(self.WORK, 0x200000)
        at, arguments = self.FILES, []
        for data in payloads:
            self.m.uc.mem_write(at, data)
            arguments += [at, len(data)]
            at = (at + len(data) + 15) & ~15
        self.steps = 0
        require(self.call('difficulty_files', *arguments) == 1, f'{path.name} refuses the files')

    def call(self, name, *arguments):
        """As ArmMachine.call, without its limit of instructions."""
        try:
            return self.m.call(self.m.symbols[name], *arguments) or self.m.uc.reg_read(UC_ARM_REG_R0)
        except RuntimeError:
            for _ in range(40):
                self.m.uc.emu_start(self.m.uc.reg_read(UC_ARM_REG_PC), self.m.STOP, count=50_000_000)
                if self.m.uc.reg_read(UC_ARM_REG_PC) == self.m.STOP:
                    return self.m.uc.reg_read(UC_ARM_REG_R0)
            raise

    def job(self, raw):
        self.m.uc.mem_write(self.WORK, raw)
        self.call('difficulty_job', self.WORK, self.WORK + 0x1000)
        return bytes(self.m.uc.mem_read(self.WORK + 0x1000, RESULT.size))

    def maths(self, what, words):
        out = []
        for i in range(0, len(words), 8192):
            part = words[i:i + 8192]
            self.m.uc.mem_write(self.WORK, struct.pack(f'<{len(part)}I', *part))
            self.call('difficulty_maths', what, self.WORK, self.WORK + 0x100000, len(part))
            out += struct.unpack(f'<{len(part)}I', self.m.uc.mem_read(self.WORK + 0x100000, 4 * len(part)))
        return out

    def count(self, raw):
        """Instructions of one job."""
        total = [0]
        hook = self.m.uc.hook_add(UC_HOOK_CODE, lambda *_: total.__setitem__(0, total[0] + 1))
        self.m.uc.ctl_flush_tb()                                # code that has run already is translated without the hook
        self.job(raw)
        self.m.uc.hook_del(hook)
        return total[0]


# ------------------------------------------------------------ the original
STAGES = ET.parse(B.STAGES).getroot()


class Original(A.OriginalDifficulty):
    """Also keeps what 0x4a6d9644 returned for both sides."""

    def __init__(self, made, part=(0, A.PARTS)):
        self.made, self.sides, self.other_rows = made, [0, 0], {}
        super().__init__(part=part)

    def fight(self, element, where):
        found = super().fight(element, where)
        if where[2] == '1' and where in self.names_of_fights and STAGES.find("./Zones/Zone[@Name='{}']/Battle[@Name='{}']/Warriors".format(*where)) is not None:
            many = max((len(r) for r in STAGES.findall("./Zones/Zone[@Name='{}']/Battle[@Name='{}']/Rules/RandomRule".format(*where))), default=0)
            self.other_rows[where] = [(*where, str(k)) for k in range(1, many)]
            for other in self.other_rows[where]:
                self.info[other] = super().fight(A.fight_element(STAGES, where, int(other[3])), other)
        if where == self.names_of_fights[-1] and self.made:
            made, self.made = self.made, {}
            for name, text in made.items():
                new = copy.deepcopy(element_of(('ZONE_1', 'Tournament', '9')))
                for old in new.findall('Rules'):
                    new.remove(old)
                new.append(ET.fromstring(text))
                self.info[('MADE', 'UP', name)] = super().fight(new, ('MADE', 'UP', name))
            for side, address in ((0, 0x4a2a6fbc), (1, 0x4a2a6ff4)):
                self.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, n: self.sides.__setitem__(n, uc.reg_read(UC_ARM_REG_R0)), user_data=side, begin=address, end=address)
        return found

    def rate(self, reader, where, row):
        self.sides[:] = [0, 0]
        return (self.panel if reader else self.quest)(where, row), tuple(self.sides)


def element_of(where):
    return ET.parse(B.STAGES).getroot().find("./Zones/Zone[@Name='{}']/Battle[@Name='{}']/Fight[@Name='{}']".format(*where))


def players(listed, lists, tree):
    """[(level, {slot: (name, upgrade)}, resistance, perks of the tree)]: three by hand, then PLAYERS by chance."""
    def steps(item):                                            # only those above the item's own UpgradeLevel can be bought
        own = item.find('Upgrades')
        return [] if own is None else [int(u.get('UpgradeLevel')) for u in (lists[own.get('Template')] if own.get('Template') else own)]
    rows = {slot: [i for i in listed if i.get('Type') == slot and i.get('Level')] for slot in A.PLAYER_SLOTS}
    out = [(1, {}, 0, []),
           (6, dict(Weapon=('WEAPON_SUPER_KUSARIGAMA', 0), Armor=('ARMOR_QUILTED', 0), Helm=('HELM_GREEN_MASK', 0)), 0, tree[:4]),
           (13, dict(Weapon=('WEAPON_SHUANG_GOU', 0), Armor=('ARMOR_SUPER_CROW', 0), Helm=('HELM_SUPER_STRIPS', 0), Ranged=('RANGED_SUPER_CHAKRAM_BLADES', 0)), 40, tree[:10])]
    chance = random.Random(0x4a2a7114)
    for n in range(PLAYERS):
        level = chance.randint(1, 14) if n % 5 else chance.randint(15, 52)
        worn = {}
        for slot in A.PLAYER_SLOTS:
            if chance.random() < (0.85 if slot in ('Weapon', 'Armor', 'Helm') else 0.5):
                near = [i for i in rows[slot] if int(i.get('Level')) <= level + 1]
                item = chance.choice(near if near and chance.random() < 0.8 else rows[slot])
                upgrade = chance.choice([0, 0, *[u for u in steps(item) if int(item.get('UpgradeLevel', 0)) < u <= 100 * (level + 2)]][:40])
                worn[slot] = item.get('Name'), upgrade
        out.append((level, worn, chance.choice((0, 0, 45, 300, 1000)), chance.sample(tree, min(level, len(tree)) // 2)))
    return out


def ask(which):
    """A part of the fights in a machine of its own: (its ratings.xml, the made-up fights, jobs, what the original says, counters)."""
    original = Original(dict(MADE_UP), (which, A.PARTS))
    root, made_rows = original.ratings(), ET.Element('Fights')
    for name in MADE_UP:
        original.rewind()
        made_rows.append(original.rating_data(('MADE', 'UP', name)))
    original.rewind()
    listed, rows_alike = ET.parse(B.ITEMS).getroot(), 0
    same = lambda element: ({k: v for k, v in element.attrib.items() if k != 'Name'}, [ET.tostring(e) for e in element])
    for where, rows in original.other_rows.items():             # every rule the battle can draw gives the same row of the file
        original.rewind()
        want = same(original.rating_data(where))
        for other in rows:
            original.rewind()
            A.B.require(same(original.rating_data(other)) == want, f'{where}: the rule {other[3]} changes the rating')
            rows_alike += 1
    original.rewind()
    tree = [p.get('Name') for p in ET.parse(B.ASSETS / 'CharacterProgress.xml').getroot().find('PerkTree').iter('Perk')]
    known = {original.string(original.o32(p) + 0x60): original.o32(p) for p in original.vector(0x4a8fbbc8)}
    everyone = players(list(listed.find('Items')), {u.get('Name'): u for u in listed.find('UpgradeList')}, tree)
    real = [w for w in original.names_of_fights if original.rows[w]]
    made = [('MADE', 'UP', n) for n in MADE_UP]
    mode = random.Random(0x4a285a78 + which)
    chance, types = random.Random(1938 + which), {i.get('Name'): i.get('Type') for i in listed.find('Items')}
    jobs, wanted, seen = [], [], Counter({'rules that change nothing': rows_alike})
    original.entered = dict.fromkeys(original.entered, 0)
    for n, (level, worn, resistance, perks) in enumerate(everyone):
        if n >= 3 and n % A.PARTS != which:
            continue
        original.rewind()
        info = original.account(worn, level, resistance)
        if perks:                                               # the perks of the tree; 0x4a2854c4 takes them out of the same list
            table = original.new(4 * len(perks))
            original.put(table, *(known[p] for p in perks))
            original.put(info + 0x178, table, table + 4 * len(perks), table + 4 * len(perks))
        numbers = original.totals(info)
        player = original.mark()
        chosen = original.names_of_fights + (made if not which else []) if n < 3 else chance.sample(real, FIGHTS_OF_A_PLAYER) + [chance.choice(made)]
        for where in chosen:
            rows = original.rows[where] or [0]
            row, choice, eclipse = chance.randrange(len(rows)), chance.randrange(1000), mode.randrange(2)
            for reader in (0, 1):
                original.back(player)
                original.eclipse('On' if eclipse else 'Off')
                original.draw(where, choice if n % 4 else None)
                drawn = {}
                if n % 4:
                    for rule in original.random_rules(where):
                        drawn.update({types[item]: item for item in original.given(rule) if item})
                seen['with drawn items'] += bool(drawn)
                rating, sides = original.rate(reader, where, row)
                names = {**A.NEW_PLAYER, 'Skeleton': ('Skeleton', 0), **worn}
                texts = lambda of: b''.join(of(slot).encode().ljust(56, b'\0') for slot in A.ORDER)
                jobs.append(JOB.pack(level, rows[row], reader, resistance, '|'.join(where).encode(), texts(lambda s: names[s][0]),
                                     *(names[s][1] for s in A.ORDER), texts(lambda s: drawn.get(s, '')), eclipse))
                seen['in the eclipse'] += eclipse
                wanted.append((rating, sides, tuple(numbers[k] for k in A.NUMBERS), reader, where, level, worn))
                seen['rated' if rating else 'nobody to fight'] += 1
    root.find('Fights').extend(made_rows)                       # for the numbers of their levelings; taken out again behind merge
    return ET.tostring(root), jobs, wanted, dict(seen), dict(original.entered), len(original.logs), original.unrated_perks, len(real), len(original.names_of_fights)


WORDS = {2: lambda: [A.bits(F32(F32(v) * F32(0.0001))) for v in range(-40000, 40001)] + [A.bits(F32(v / 500)) for v in range(-1000, 1001)] + [A.bits(F32(v / 10)) for v in range(-200, 201)],
         0: lambda: [A.bits(F32(-v / 20)) for v in range(0, 6000)],
         1: lambda: [A.bits(1 + v * (7 / 3) / 12000) for v in range(0, 12001)]}
F32 = lambda x: A.number(A.bits(x))


def library_of_the_original(_):
    """The library: every whole number the formula can meet."""
    original = Original({}, (A.PARTS - 1, A.PARTS))
    calls = {0: lambda w: original.call(0x4a79ec00, A.bits(1.4), w), 1: lambda w: original.call(0x4a79ea90, w), 2: lambda w: power_of_two(original, w)}
    return {what: [calls[what](w) for w in rows()] for what, rows in WORDS.items()}


def on_arm(what):
    path, payloads, jobs, maths = what
    machine = Arm(path, payloads)
    cost = sorted(machine.count(j) for j in jobs[:60]) if maths else None
    return [machine.job(j) for j in jobs], {k: machine.maths(k, rows()) for k, rows in WORDS.items()} if maths else None, cost


def call(task):
    return task[0](task[1])


def main():
    with tempfile.TemporaryDirectory(prefix='sf2-difficulty-') as folder:
        check(Path(folder))


def check(d):
    source = (ROOT / 'engine/src/difficulty.c').read_text()
    sanitize = ('-O1', '-fsanitize=address,undefined', '-fno-sanitize-recover=all')
    plain, safe, library, arms = host(d, 'host', ('-O2',)), host(d, 'sanitizers', sanitize), host(d, 'library.so', ('-O2', '-shared', '-fPIC')), arm(d)
    changed = {}
    for name, (old, new) in MUTANTS.items():
        require(source.count(old) == 1, f'the mutant "{name}" does not fit the source')
        changed[name] = host(d, name, ('-O2', '-Wno-error'), source.replace(old, new))
    say('built; the original reads its tables')
    pool = multiprocessing.get_context('spawn').Pool(A.PARTS + 1)
    *parts, library_words = pool.map(call, [(ask, k) for k in range(A.PARTS)] + [(library_of_the_original, 0)], chunksize=1)
    root = A.merge([ET.fromstring(p[0]) for p in parts])
    fights, first = root.find('Fights'), {}
    for f in list(fights):                                      # the made-up fights came with every part: once is enough, and not in the file of the console
        if f.get('Name').startswith('MADE|'):
            fights.remove(f)
            first.setdefault(f.get('Name'), f)
    shipped = D.tree(root)
    fights.extend(first.values())
    listed = ET.parse(B.ITEMS).getroot()
    payloads = [D.tree(root), D.tree(listed), D.tree(ET.parse(B.ASSETS / 'CharacterProgress.xml').getroot())]
    say(f'ratings.sf2: {len(shipped)} bytes, {len(fights)} fights')
    jobs, wanted = [j for p in parts for j in p[1]], [w for p in parts for w in p[2]]
    seen, entered = Counter(), Counter()
    for p in parts:
        seen.update(p[3])
        entered.update(p[4])
    say(f'{len(jobs)} ratings of the original, {sum(p[5] for p in parts)} lines in its log')

    def compare(what, results):
        wrong = []
        for job, (rating, sides, numbers, reader, where, level, worn), raw in zip(jobs, wanted, results):
            got = RESULT.unpack(raw)
            # The panel counts the lent items in the attributes of the player: there they are compared through the rating and its sides.
            if got[0] != rating or (rating and (got[1:3] != sides or (not reader and got[5:] != numbers))):
                wrong.append(f'{"|".join(where)} reader {reader} level {level} {worn}: {A.number(got[0])} {list(map(A.number, got[1:3]))} {got[5:]}, '
                             f'the original {A.number(rating)} {list(map(A.number, sides))} {numbers}')
        return wrong

    report = dict(schema=1, tool='tools/verify-difficulty.py')
    for name, data in zip(('ratings', 'items', 'progress', 'jobs'), (*payloads, b''.join(jobs))):
        (d / name).write_bytes(data)

    def run(program):
        got = subprocess.run([program, *(d / n for n in ('ratings', 'items', 'progress', 'jobs', 'out'))], capture_output=True, text=True)
        require(got.returncode == 0, f'{Path(program).name}: exit {got.returncode} {got.stderr[-2000:]}')
        data = (d / 'out').read_bytes()
        require(len(data) == RESULT.size * len(jobs), f'{Path(program).name}: {len(data)} bytes')
        return [data[i:i + RESULT.size] for i in range(0, len(data), RESULT.size)]

    builds = {}
    for name, program in (('host', plain), ('sanitizers', safe)):
        results = run(program)
        wrong = compare(name, results)
        require(not wrong, f'{name}: {len(wrong)} of {len(jobs)} differ\n' + '\n'.join(wrong[:8]))
        builds[name] = results
    say('the host and the sanitizers agree')
    slices = 3
    tasks = [(name, n) for name in arms for n in range(slices)]
    done = pool.map(on_arm, [(arms[name], payloads, jobs[n::slices], not n) for name, n in tasks], chunksize=1)
    pool.close()
    elves = {}
    for name in arms:
        results = [None] * len(jobs)
        for (other, n), (rows, _, _) in zip(tasks, done):
            if other == name:
                results[n::slices] = rows
        wrong = compare(name, results)
        require(not wrong, f'{name}: {len(wrong)} of {len(jobs)} differ\n' + '\n'.join(wrong[:8]))
        require(results == builds['host'], f'{name}: the words or the variants differ from the host')
        elves[name] = next(maths for (other, n), (_, maths, _) in zip(tasks, done) if other == name and not n)
        say(f'ARM11 {name} agrees')
    cost = next(c for (name, n), (_, _, c) in zip(tasks, done) if name == 'hardfp' and not n)
    report['arm11_instructions'] = dict(least=cost[0], middle=cost[len(cost) // 2], most=cost[-1])

    words, maths = {k: rows() for k, rows in WORDS.items()}, {}
    native = C.CDLL(str(library))
    for what, rows in words.items():
        want = library_words[what]
        got = (C.c_uint32 * len(rows))()
        native.difficulty_maths(what, (C.c_uint32 * len(rows))(*rows), got, len(rows))
        for name, values in [('host', list(got))] + [(n, m[what]) for n, m in elves.items()]:
            bad = [i for i, (a, b) in enumerate(zip(want, values)) if a != b]
            require(not bad and len(values) == len(want), f'{name}: {len(bad)} values of function {what}, {[(A.number(rows[i]), hex(want[i]), hex(values[i])) for i in bad[:4]]}')
        maths[what] = sha256(struct.pack(f'<{len(want)}I', *want))
    say('powf, logf and pow agree')

    caught = {}
    for name, program in changed.items():
        caught[name] = len(compare(name, run(program)))
        require(caught[name], f'the mutant "{name}" was not caught')
    say(f'mutants caught: {caught}')

    damaged, opened = random.Random(7), Counter()
    for _ in range(200):
        broken = copy.deepcopy(root)
        for _ in range(damaged.randint(1, 12)):
            parent = damaged.choice([e for e in broken.iter() if len(e)])
            child = damaged.choice(list(parent))
            how = damaged.randrange(4)
            if how == 0:
                parent.remove(child)
            elif how == 1:
                parent.extend([child] * damaged.choice((1, 3, 40)))
            elif child.attrib:
                key = damaged.choice(list(child.attrib))
                if how == 2:
                    del child.attrib[key]
                else:
                    child.set(key, damaged.choice(('', '-1', '99', '2147483647', 'x' * 300)))
        (d / 'broken').write_bytes(D.tree(broken))
        got = subprocess.run([safe, d / 'broken', d / 'items', d / 'progress'], capture_output=True, text=True)
        require(got.returncode == 0, f'a damaged file: {got.stderr[-2000:]}')
        opened[got.stdout.split()[0]] += 1

    result = sha256(b''.join(struct.pack('<3I', r, *s) + struct.pack('<7i', *n) + '|'.join(w).encode() for r, s, n, _, w, _, _ in wanted) + json.dumps(maths).encode())
    words_of = Counter(RESULT.unpack(r)[3] for r in builds['host'])
    report.update(
        status='PASS', result_sha256=result, ratings_payload=dict(bytes=len(shipped), sha256=sha256(shipped)),
        fights=sum(p[8] for p in parts), fights_with_opponents=sum(p[7] for p in parts), made_up_fights=list(MADE_UP), players=3 + PLAYERS, ratings=len(jobs),
        of_them=dict(seen), by_word={str(k): v for k, v in sorted(words_of.items())},
        compared='rating, both sides R (0x4a6d9644) where the original counts them, 7 attributes of the player: bit for bit',
        builds=['host -O2', 'host ASan+UBSan', 'ARM11 softfp', 'ARM11 hardfp'], original_entered=dict(entered), original_log_lines=sum(p[5] for p in parts), perks_of_items_without_rating=sum(p[6] for p in parts),
        library={'powf(1.4, y)': len(words[0]), 'logf(x)': len(words[1]), '(float)pow(2, x)': len(words[2])}, library_sha256=maths,
        mutants_caught=caught, damaged_files=dict(read=opened['1'], refused=opened['0']),
        limits=['the account of the player is made by the check: level, worn items (0x4a277c7c, 0x4a704df0), resistance, perks of the tree; no save file is read',
                'no raid; the mode of the eclipse is the word of the account (+0x26c) that 0x4a285a78 reads',
                'the row of a Group with Random and the rule a RandomRule draws are chosen by the check, not by the generator of the original',
                'the opponent and the rules a battle gives its fights (0x4a2a02c8, 0x4a29edd8) are put into the <Fight> by fight_element; 0x4a2a02c8 itself is read, not run',
                'ARM11 code ran in Unicorn, not on a console'])
    out = ROOT / 'build/recovery/difficulty.json'
    out.write_text(json.dumps(report, indent=1) + '\n')
    say(f'PASS {result}')


def power_of_two(original, word):
    """(float)0x4a79e1e8(2.0, (double)x): the conversions are exact or rounded to the nearest, as vcvt does."""
    from unicorn.arm_const import UC_ARM_REG_D16, UC_ARM_REG_R1
    low, high = struct.unpack('<2I', struct.pack('<d', A.number(word)))
    r0 = original.call(0x4a79e1e8, 0, 0x40000000, low, high)
    value = struct.unpack('<d', struct.pack('<2I', r0, original.uc.reg_read(UC_ARM_REG_R1)))[0]
    return A.bits(value)


STARTED = time.time()
if __name__ == '__main__':
    sys.exit(main())
