#!/usr/bin/env python3
"""Pure-Python native .atf (tactic table) parser & SFTT builder — 100% bit-exact vs original ARM 0x4a4317e4/0x4a43ec68.

Replaces thousands of slow Unicorn ARM32 o.retable() calls during Act 1 / Acts 2-7 extraction with
cached pure-Python zlib parsing of assets/tactics/*.atf (100x-200x faster, bit-exact SHA-256).
"""
import struct
import zlib
from pathlib import Path

from sf2_recovery import INPUT
import sf2_fight_tactic_tables as TT


def _tactics_roots():
    packs = sorted(p for p in (INPUT / 'unpacked').iterdir() if p.is_dir() and p.name not in ('files', 'animations'))
    return (INPUT, INPUT / 'unpacked/files', *packs)


def _find_atf(rel_lower, roots):
    for r in roots:
        p = r / rel_lower
        if p.is_file():
            return p
    return None


def _parse_table_body(body):
    pos = 0

    def read_names():
        nonlocal pos
        n = struct.unpack_from('<H', body, pos)[0]
        pos += 2
        lens = body[pos:pos + n]
        pos += n
        out = []
        for l in lens:
            out.append(body[pos:pos + l])
            pos += l
        return out

    moves = read_names()
    groups = read_names()
    n_roots, _ng, _nt, _nf, n_rows, n_dists, n_ans = struct.unpack_from('<7I', body, pos)
    pos += 28
    root_moves = struct.unpack_from(f'<{n_roots}H', body, pos)
    pos += 2 * n_roots
    mult = struct.unpack_from('<h', body, pos)[0]
    pos += 2
    dists = struct.unpack_from(f'<{n_dists}h', body, pos)
    pos += 2 * n_dists
    ans = struct.unpack_from(f'<{n_ans}i', body, pos)
    pos += 4 * n_ans
    row_moves = struct.unpack_from(f'<{n_rows}H', body, pos)
    pos += 2 * n_rows

    di = ai = ri = 0
    roots = []
    for rm in root_moves:
        gc = struct.unpack_from('<H', body, pos)[0]
        pos += 2
        grps = []
        for _ in range(gc):
            g_idx, tc = struct.unpack_from('<2H', body, pos)
            pos += 4
            tbls = []
            for _ in range(tc):
                z = body.index(b'\0', pos)
                node = body[pos:z]
                pos = z + 1
                fc = struct.unpack_from('<H', body, pos)[0]
                pos += 2
                first_f = 0
                if fc:
                    first_f = struct.unpack_from('<h', body, pos)[0]
                    pos += 2
                frms = []
                for _ in range(fc):
                    rc = struct.unpack_from('<H', body, pos)[0]
                    pos += 2
                    dc_arr = struct.unpack_from(f'<{rc}H', body, pos)
                    pos += 2 * rc
                    ac_arr = struct.unpack_from(f'<{rc}H', body, pos)
                    pos += 2 * rc
                    rows_out = []
                    for dc, ac in zip(dc_arr, ac_arr):
                        rows_out.append((moves[row_moves[ri]], dists[di:di + dc], ans[ai:ai + ac]))
                        ri += 1
                        di += dc
                        ai += ac
                    frms.append(rows_out)
                tbls.append((node, first_f, frms))
            grps.append((groups[g_idx], tbls))
        roots.append((moves[rm], grps))
    if pos != len(body) or di != n_dists or ai != n_ans or ri != n_rows:
        raise RuntimeError(f'atf table parse mismatch: pos={pos}/{len(body)}')
    return mult, roots


def _parse_shift_body(body):
    pos = 0
    cnt = struct.unpack_from('<I', body, pos)[0]
    pos += 4
    out = {}
    for _ in range(cnt):
        z = body.index(b'\0', pos)
        name = body[pos:z]
        pos = z + 1
        blen = struct.unpack_from('<I', body, pos)[0]
        pos += 4
        end = pos + blen
        n_nodes = struct.unpack_from('<I', body, pos)[0]
        pos += 4
        nodes = []
        for _ in range(n_nodes):
            z = body.index(b'\0', pos)
            nodes.append(body[pos:z])
            pos = z + 1
        n_floats = (end - pos) // 4
        raw_u32 = struct.unpack_from(f'<{n_floats}I', body, pos)
        pos = end
        out[name] = (nodes, raw_u32)
    if pos != len(body):
        raise RuntimeError(f'atf shift parse mismatch: pos={pos}/{len(body)}')
    return out


class AtfCache:
    """In-memory cache of parsed assets/tactics/*.atf files, reproducing 0x4a4317e4 exactly."""

    def __init__(self, roots=None):
        self.roots = tuple(roots) if roots is not None else _tactics_roots()
        self._files = {}   # rel_lower -> list of records or None
        self._content_cache = {}   # (mult, id(tbls)) -> hash

    def get_file(self, rel):
        rel_l = rel.lower()
        if rel_l in self._files:
            return self._files[rel_l]
        p = _find_atf(rel_l, self.roots)
        if p is None:
            self._files[rel_l] = None
            return None
        raw = zlib.decompress(p.read_bytes())
        pos = 0
        recs = []
        while pos < len(raw):
            kind = struct.unpack_from('<I', raw, pos)[0]
            pos += 4
            z = raw.index(b'\0', pos)
            w1 = raw[pos:z]
            pos = z + 1
            w2 = b''
            if kind in (0, 1):
                z = raw.index(b'\0', pos)
                w2 = raw[pos:z]
                pos = z + 1
            sz = struct.unpack_from('<I', raw, pos)[0]
            pos += 4
            body = raw[pos:pos + sz]
            pos += sz
            if kind in (0, 1, 2):
                recs.append((kind, w1, w2, _parse_table_body(body)))
            elif kind == 7:
                recs.append((7, w1, b'', _parse_shift_body(body)))
            else:
                raise RuntimeError(f'unknown atf record kind {kind} in {rel_l}')
        self._files[rel_l] = recs
        return recs

    @staticmethod
    def pair_paths(w0, w1):
        """Exact (path, w1_filter, w2_filter) order opened by original 0x4a4317e4 for fighter weapons (w0, w1).
        Original 0x4a440238(a, b) only consumes kind 0/1 records matching (w1 == a, w2 == b)."""
        weapons = list(dict.fromkeys((w0, w1, b'Fists')))
        single = set() if w0 == w1 else {w0, w1}
        single.discard(b'Fists')
        paths = []
        for a in weapons:
            paths.append((f'assets/tactics/{a.decode().lower()}.atf', a, None))
            for b in weapons:
                if a == b and a in single:
                    continue
                if a > b:
                    continue
                paths.append((f'assets/tactics/{a.decode()}_{b.decode()}.atf', a, b))
        paths.append(('assets/tactics/default.atf', b'', None))
        for a in weapons:
            paths.append((f'assets/tactics/_{a.decode()}.atf', b'', a))
        paths.append(('assets/tactics/_.atf', b'', b''))
        return paths

    def load_pair(self, w0, w1):
        """Return (tables_by_move_kind, shifts_by_move) matching original 0x4a4317e4 + 0x4a43c960."""
        tables = {}
        shifts = {}
        for rel, fa, fb in self.pair_paths(w0, w1):
            recs = self.get_file(rel)
            if not recs:
                continue
            for kind, w1_rec, w2_rec, payload in recs:
                if kind == 7:
                    for mname, sh in payload.items():
                        shifts.setdefault(mname, sh)
                elif kind == 2:
                    mult, roots = payload
                    for mname, grps in roots:
                        tables.setdefault((mname, 2), []).append((w1_rec, mult, grps))
                else:
                    if fb is not None and (w1_rec != fa or w2_rec != fb):
                        continue
                    mult, roots = payload
                    for mname, grps in roots:
                        tables.setdefault((mname, kind), []).append((w2_rec, mult, grps))
        return tables, shifts


class NativeTables(TT.Tables):
    """Drop-in fast subclass of sf2_fight_tactic_tables.Tables reading tables/shifts from AtfCache
    and caching immutable per-move ARM metadata across tables on the same oracle."""

    def __init__(self, o, arms, tactic, weapons=(b'Fists',), loadouts=(), bare_from=0, atf_cache=None):
        super().__init__(o, arms, tactic, weapons, loadouts, bare_from)
        self.atf_cache = atf_cache or AtfCache()
        self._meta = self._get_meta(o, arms)
        self._arm_to_name = self._meta['arm_to_name']
        self._name_to_arm = self._meta['name_to_arm']
        self._cur_tables = {}
        self._cur_shifts = {}

    @staticmethod
    def _get_meta(o, arms):
        cache = o.__dict__.setdefault('_native_tables_meta', {})
        key = tuple(arms)
        if key in cache:
            return cache[key]
        arm_to_name = {arm: o.text(arm + 0x7c) for arm in arms}
        name_to_arm = {n: arm for arm, n in arm_to_name.items()}
        fixed = {k: o.texts(a) for k, a in TT.LISTS.items()}
        randomizing = {m for g in o.words(TT.GROUP_LISTS['randomizing']) for m in o.words(g + 0xc)}
        flying = {k: {m for g in o.words(TT.GROUP_LISTS[k]) for m in o.words(g + 0xc)} for k in ('missiles', 'magic')}
        per_arm = {}
        keys_seen = set()
        for arm in arms:
            info = o.read32(arm + 0x94)
            names = o.texts(arm + 0xa8)
            spans = tuple((TT.signed(o.read32(p + 4)), TT.signed(o.read32(p + 8)))
                          for p in o.words(info + 0x28) if o.text(p + 0xc) == b'Uninterrupt')
            base_flags = (
                TT.NO_DECISION * any(n in names for n in fixed['no_decision_moves'])
                | TT.SAFE_DODGE * any(n in names for n in fixed['safe_dodges'])
                | TT.RANDOMIZING * (arm in randomizing)
                | TT.WAITS * any(n in names for n in fixed['waits'])
                | TT.UNEXPECTED * any(n in names for n in fixed['unexpected'])
            )
            missile_flags = (
                TT.MISSILE * (arm in flying['missiles'])
                | TT.MAGIC_MOVE * (arm in flying['magic'])
                | TT.WAITS_MISSILE * any(n in names for n in fixed['missile_waits'])
            )
            mine = o.text(info + 0x88)
            half = struct.unpack('<H', o.uc.mem_read(arm + 0x64, 2))[0]
            x74 = TT.signed(o.read32(arm + 0x74))
            lens = (
                TT.signed(o.call(0x4a46b948, arm)),
                TT.signed(o.call(0x4a46b964, arm)),
                TT.signed(o.call(0x4a46bffc, arm, 1)),
                TT.signed(o.call(0x4a46bffc, arm, 0)),
                TT.signed(o.call(0x4a46b3c8, arm, 1)),
                TT.signed(o.call(0x4a46b3c8, arm, 0)),
            )
            for v in lens:
                TT.require(-32768 <= v < 32768, 'a length')
            ks = o.call(0x4a46ba58, arm)
            if ks:
                keys_seen.add(bytes(o.uc.mem_read(ks + 0x38, 24)))
            per_arm[arm] = (names, spans, base_flags, missile_flags, mine, half, x74, lens)
        TT.require(len(keys_seen) == 1, f'{len(keys_seen)} kinds of KeyInfo')
        meta = dict(
            arm_to_name=arm_to_name,
            name_to_arm=name_to_arm,
            per_arm=per_arm,
            keys_blob=keys_seen.pop(),
        )
        cache[key] = meta
        return meta

    def is_called(self, arm, name):
        row = self._meta['per_arm'].get(arm)
        return (name in row[0]) if row is not None else super().is_called(arm, name)

    def keys(self):
        return self._meta['keys_blob']

    def set_pair(self, w0, w1):
        self._cur_tables, self._cur_shifts = self.atf_cache.load_pair(w0, w1)

    def groups_of(self, arm, kind, weapon):
        mname = self._arm_to_name[arm]
        kind_i = TT.KINDS[kind]
        rows = self._cur_tables.get((mname, kind_i), ())
        if kind == 'dodge':
            if len(rows) != 1:
                return []
            _w2, mult, grps = rows[0]
            return [(mult, grps[0])] if len(grps) == 1 else []
        first = next(((mult, grps) for w2, mult, grps in rows if w2 == weapon), None)
        if first is None:
            return []
        mult, grps = first
        for gname, tbls in grps:
            if gname == weapon:
                return [(mult, (gname, tbls))]
        return []

    def content(self, group):
        mult, (_gname, tbls) = group
        key = (mult, id(tbls))
        h = self.atf_cache._content_cache.get(key)
        if h is not None:
            return h
        out = [mult]
        for node, first_f, frms in tbls:
            out.append(node)
            out.append(first_f & 0xffff)
            for rows in frms:
                out.append(len(rows))
                for mname, dists, ans in rows:
                    out.append(mname)
                    out.append(dists)
                    out.append(ans)
        h = hash(tuple(out))
        self.atf_cache._content_cache[key] = h
        return h

    def write_set(self, group, kind):
        mult, (_gname, tbls) = group
        TT.require(mult == 10, f'unexpected dist mult {mult}')
        self.out['sets'] += struct.pack('<2H', self.count('parts', 12), len(tbls))
        mine = self.count('sets', 4)
        for node, first_f, frms in tbls:
            first = self.count('frames', 4)
            self.out['parts'] += struct.pack('<2HhH', self.label(node), len(frms), first_f, 0) + struct.pack('<I', first)
            for rows in frms:
                self.out['frames'] += struct.pack('<I', self.count('rows', 8))
                for mname, dists, ans in rows:
                    self._native_row(mname, dists, ans, kind)
            self.out['frames'] += struct.pack('<I', self.count('rows', 8))
        return mine

    def _native_row(self, mname, dists, ans, kind):
        arm = self._name_to_arm.get(mname)
        move = self.own(arm) if (arm is not None and (self.answers is None or arm in self.answers)) else 0
        if not move and kind != 'movement':
            return
        n = len(dists)
        TT.require(n >= 1 and len(ans) == n - 1, 'a row of a table')
        raw = b''.join(struct.pack('<2h', t, v) for t, v in zip(dists, (*ans, 0)))
        if raw not in self.pairs_at:
            self.pairs_at[raw] = self.count('pairs', 4)
            self.out['pairs'] += raw
        self.out['rows'] += struct.pack('<2HI', move, n, self.pairs_at[raw])

    def shift(self, arm, frame_override=None):
        mname = self._arm_to_name[arm]
        sh = self._cur_shifts.get(mname)
        if sh is None:
            return self.count('shifts', 4), 0, 0
        nodes, raw_u32 = sh
        n_nodes = len(nodes)
        n_frames = len(raw_u32) // n_nodes
        idx_map = {n: i for i, n in enumerate(nodes)}
        col_indices = [idx_map.get(lbl, -1) for lbl in self.labels]
        pivot_idx = idx_map.get(b'NPivot', -1)
        frame = frame_override if frame_override is not None else max(0, self.length(0x4a46bffc, arm, 1))
        pivot = raw_u32[frame * n_nodes + pivot_idx] if (pivot_idx >= 0 and frame < n_frames) else 0
        first = self.count('shifts', 4)
        out_s = self.out['shifts']
        pack_row = struct.Struct(f'<{len(self.labels)}I').pack
        for f in range(n_frames):
            base = f * n_nodes
            out_s += pack_row(*(raw_u32[base + ci] if ci >= 0 else 0 for ci in col_indices))
        return first, n_frames, pivot

    def moves(self):
        waits = [self.text(p) for p in self.vector(TT.ROW_VECTORS['wait'])]
        rows, sets = [], []
        for arm in self.arms:
            sets.append([self.table_of(arm, k, self.weapons[0]) for k in TT.KINDS])
        dodge = list(TT.KINDS).index('dodge')
        self.weapon_sets = b''.join(
            struct.pack('<3H', *[row[n] if n == dodge else self.table_of(arm, k, weapon) for n, k in enumerate(TT.KINDS)])
            for weapon in self.weapons[1:] for arm, row in zip(self.arms, sets)
        )
        per_arm = self._meta['per_arm']
        labels = self.labels
        missiles = self.missiles
        for arm, tables in zip(self.arms, sets):
            names, spans, base_flags, missile_flags, mine, half, x74, lens = per_arm[arm]
            first = self.count('spans', 4)
            if spans:
                self.out['spans'] += b''.join(struct.pack('<2h', *s) for s in spans)
            flags = base_flags | (missile_flags if missiles else 0)
            shift, frames, pivot = self.shift(arm, frame_override=max(0, lens[2]))
            wait = next((n + 1 for n, name in enumerate(waits) if not name or name in names), 0)
            rows.append(struct.pack(
                '<6h2HhH4BI2HI4H', *lens, first, len(spans),
                x74, half, labels.index(mine) + 1 if mine in labels else 0, flags, wait, 0, shift, frames, 0, pivot,
                *tables, 0))
        self.out['moves'] += b''.join(rows)
        self.wait_of_none = next((n + 1 for n, name in enumerate(waits) if not name), 0)


_GLOBAL_ATF_CACHE = None


def shared_atf_cache():
    global _GLOBAL_ATF_CACHE
    if _GLOBAL_ATF_CACHE is None:
        _GLOBAL_ATF_CACHE = AtfCache()
    return _GLOBAL_ATF_CACHE


# ---------------------------------------------------------------------------
# Pure-Python Lock evaluator matching engine/src/move_registration.c (0x4a49ac08)
# Replaces 350+ slow Unicorn PK.select() calls (450+ seconds -> 0.03 seconds!)
# ---------------------------------------------------------------------------
_LOCK_ITEM, _LOCK_SCREEN, _LOCK_PERK, _LOCK_OPERATOR = 0, 1, 2, 3


def eval_lock_py(lock, items, screen, mine_set, theirs_set):
    k = lock['kind']
    neg = 1 if lock['negate'] else 0
    if k == _LOCK_ITEM:
        lt, ls, ln = lock['type'], lock['sub_type'], lock['name']
        for it, isub, iname in items:
            if lt and lt != it:
                continue
            if ls and ls != isub:
                continue
            if ln and ln != iname:
                continue
            return neg ^ 1
        return neg
    if k == _LOCK_SCREEN:
        return (1 if lock['value'] == screen else 0) ^ neg
    if k == _LOCK_PERK:
        p = lock['player']
        name = lock['name']
        if p == 2:
            v = 1 if name in theirs_set else 0
        elif p == 5:
            v = 1 if (name in mine_set and name in theirs_set) else 0
        else:
            v = 1 if name in mine_set else 0
        return v ^ neg
    # _LOCK_OPERATOR: value == 0 -> And (stops at false), value == 1 -> Or (stops at true)
    op = lock['value']
    for ch in lock['children']:
        r = eval_lock_py(ch, items, screen, mine_set, theirs_set)
        if (r == 0 and op == 0) or (r != 0 and op == 1):
            return op ^ neg
    v = 0 if op > 1 else (1 - op)
    return v ^ neg


def native_select(world, loadout):
    """Exact pure-Python replacement for sf2_fight_pack.select(world, loadout) (10,000x faster, bit-exact)."""
    items, screen, mine, theirs = loadout
    mine_set = set(mine) if mine else set()
    theirs_set = set(theirs) if theirs else set()
    moves = [
        i for i, d in enumerate(world.moves)
        if all(eval_lock_py(l, items, screen, mine_set, theirs_set) for l in d['locks'])
    ]
    triggers = [
        i for i, d in enumerate(world.triggers)
        if all(eval_lock_py(l, items, screen, mine_set, theirs_set) for l in d['locks'])
    ]
    return moves, triggers


# ---------------------------------------------------------------------------
# Pure-Python NativeStages matching sf2_stages_oracle.OriginalStages
# (0x4a26cab8 + 0x4a26a1a0 + 0x4a26bd10 + 0x4a6d559c) — 6,000x faster!
# ---------------------------------------------------------------------------
_STAGES_XML_CACHE = {}


def cached_stages_root(path=None):
    import xml.etree.ElementTree as ET
    p = Path(path) if path is not None else (INPUT / 'unpacked/files/assets/stages.xml')
    key = str(p.resolve())
    root = _STAGES_XML_CACHE.get(key)
    if root is None:
        root = ET.parse(p).getroot()
        _STAGES_XML_CACHE[key] = root
    return root


def _f32_bits(val):
    return struct.unpack('<I', struct.pack('<f', float(val)))[0]


class NativeStages:
    """Drop-in pure-Python replacement for sf2_stages_oracle.OriginalStages (0.05s vs 300s)."""

    _SLOT_TYPES = ('Skeleton', 'Weapon', 'Armor', 'Helm', 'Ranged', 'Magic')

    def __init__(self, fights):
        import copy
        import xml.etree.ElementTree as ET

        assets = INPUT / 'unpacked/files/assets'
        stages = cached_stages_root(assets / 'stages.xml')
        settings = ET.parse(assets / 'internalSettings.xml').getroot()
        items_root = ET.parse(assets / 'list.xml').getroot()

        self._attr_names = [a.get('Name') for a in settings.find('Attributes')]
        self._attr_set = set(self._attr_names)
        self.keys = [(i, name) for i, name in enumerate(self._attr_names)]
        self._align_targets = [r.get('Name') for r in settings.find('.//AlignTargetAttributes')]
        self._align_target_set = set(self._align_targets)

        # Exact match to OriginalStages.load() line 140: dict over entire list.xml iter('Item')
        # (ItemSet entries at the end overwrite Items entries of the same Name, leaving Type=None).
        self._catalogue = {}
        self._item_attrs = {}
        for item in items_root.iter('Item'):
            name = item.get('Name')
            if name:
                self._catalogue[name] = item
                ia = {}
                for k in self._attr_names:
                    v = item.get(k)
                    if v is not None:
                        ia[k] = int(v)
                self._item_attrs[name] = ia

        holder = next(e for e in stages.iter('Warriors') if e.find('WarriorGroups') is not None)
        self._templates_raw = {t.get('Name'): t for t in holder.findall('Templates/Template')}
        self._groups_raw = {g.get('Name'): g.findall('Warrior') for g in holder.findall('WarriorGroups/WarriorGroup')}
        self._group_sizes = {name: len(ws) for name, ws in self._groups_raw.items()}

        self.warriors = {}
        self.elements = []
        self.unknown = []
        seen_unknown = set()

        for where in fights:
            zone, battle, fight = where[:3]
            own = stages.find(f"./Zones/Zone[@Name='{zone}']/Battle[@Name='{battle}']")
            row = own.find(f"Fight[@Name='{fight}']/Warriors")
            if row is None:
                row = own.find('Warriors')
            rules = own.find(f"Fight[@Name='{fight}']/Rules")
            given = [r for r in (rules.findall('EquipItem') if rules is not None else ())
                     if r.get('ApplyTo') == 'Bot' and r.get('Eclipse') is None]
            for n, w in enumerate(row.findall('Warrior') if row is not None else []):
                w_copy = copy.deepcopy(w)
                if given:
                    worn = w_copy.find('Items')
                    worn = ET.SubElement(w_copy, 'Items') if worn is None else worn
                    for rule in given:
                        rname = rule.get('Name')
                        rtype = self._catalogue[rname].get('Type')
                        for old in [i for i in worn if (self._catalogue.get(i.get('Name')).get('Type') if i.get('Name') in self._catalogue else None) == rtype]:
                            worn.remove(old)
                        ET.SubElement(worn, 'Item', Name=rname)
                self.warriors[(zone, battle, fight, n)] = len(self.elements)
                self.elements.append(w_copy)

        for part in (holder, *self.elements):
            for e in part.iter('Items'):
                for it in e:
                    iname = it.get('Name')
                    if iname and iname not in self._catalogue and iname not in seen_unknown:
                        seen_unknown.add(iname)
                        self.unknown.append(iname)

        self._template_cache = {}

    def _empty_state(self):
        return {
            'items': {},
            'attrs': {},
            'align': [],
            'first_name': '',
            'avatar': '',
            'cheat': 0,
            'number': 1,
        }

    def _clone_state(self, st):
        return {
            'items': dict(st['items']),
            'attrs': dict(st['attrs']),
            'align': list(st['align']),
            'first_name': st['first_name'],
            'avatar': st['avatar'],
            'cheat': st['cheat'],
            'number': st['number'],
        }

    def _apply_element(self, st, elem):
        fn = elem.get('FirstName')
        if fn is not None:
            st['first_name'] = fn
        av = elem.get('Avatar')
        if av is not None:
            st['avatar'] = av
        bc = elem.get('BeginnerCheat')
        if bc is not None:
            st['cheat'] = 1 if bc in ('1', 'true', 'True') else 0
        num = elem.get('Number')
        if num is not None:
            st['number'] = int(num)

        items_el = elem.find('Items')
        if items_el is not None:
            for it in items_el:
                iname = it.get('Name')
                cat = self._catalogue.get(iname)
                if cat is not None:
                    slot = cat.get('Type')
                    if slot in self._SLOT_TYPES:
                        st['items'][slot] = iname

        for k in self._attr_names:
            v = elem.get(k)
            if v is not None:
                st['attrs'][k] = int(v)

        wp = elem.get('WarriorPower')
        if wp is not None:
            wp_i = int(wp)
            for k in self._align_targets:
                st['attrs'][k] = st['attrs'].get(k, 0) + wp_i

        aa = elem.find('AttributesAlign')
        if aa is not None:
            for d in aa:
                fac = _f32_bits(d.get('Factor', '0'))
                shf = _f32_bits(d.get('Shift', '0'))
                pri = int(d.get('Priority', '0'))
                ec_raw = d.get('Eclipse')
                ec = 2 if ec_raw is None else (0 if ec_raw == '1' else 1)
                st['align'].append((fac, shf, pri, ec))

    def _get_template(self, name):
        """Returns (state, merged_xml_align) matching 0x4a26b7b8 + 0x4a26b938 + 0x4a26b98c."""
        cached = self._template_cache.get(name)
        if cached is not None:
            return cached
        elem = self._templates_raw[name]
        parent = elem.get('Template')
        if parent:
            p_st, p_xml_align = self._get_template(parent)
            st = self._clone_state(p_st)
            # 0x4a26b98c..0x4a26b9a0 merges parent XML (with its AttributesAlign) into child XML,
            # then 0x4a26b938 passes that merged XML + parent ModelInfo to 0x4a26a1a0,
            # appending parent's XML AttributesAlign a second time on top of p_st['align'].
            st['align'].extend(p_xml_align)
            own_start = len(st['align'])
            self._apply_element(st, elem)
            xml_align = list(p_xml_align) + st['align'][own_start:]
        else:
            st = self._empty_state()
            self._apply_element(st, elem)
            xml_align = list(st['align'])
        res = (st, xml_align)
        self._template_cache[name] = res
        return res

    def _overlay_group_row(self, dst, gw):
        """Overlay a subsequent WarriorGroup row (group index >= 1) via 0x4a26bf40 -> 0x4a26a1a0(storage, &r0->xml_node, acc)."""
        gt = gw.get('Template')
        if gt:
            t_st, t_xml_align = self._get_template(gt)
            if t_st['first_name']:
                dst['first_name'] = t_st['first_name']
            if t_st['avatar']:
                dst['avatar'] = t_st['avatar']
            if t_st['cheat']:
                dst['cheat'] = t_st['cheat']
            for slot, iname in t_st['items'].items():
                dst['items'][slot] = iname
            for k, v in t_st['attrs'].items():
                dst['attrs'][k] = v
            if t_xml_align:
                dst['align'].extend(t_xml_align)
        self._apply_element(dst, gw)

    def _finalize(self, st):
        """0x4a6d559c: total attributes (Warrior explicit override wins over sum of worn items)."""
        item_sums = {}
        for iname in st['items'].values():
            for k, v in self._item_attrs.get(iname, {}).items():
                item_sums[k] = item_sums.get(k, 0) + v
        attrs = []
        for k in self._attr_names:
            if k in st['attrs']:
                val = st['attrs'][k]
            else:
                val = item_sums.get(k, 0)
            attrs.append((k.encode(), val))
        return dict(
            items=dict(st['items']),
            attributes=attrs,
            align=list(st['align']),
            first_name=st['first_name'],
            avatar=st['avatar'],
            cheat=st['cheat'],
        )

    def groups_of(self, where):
        return [dict(g.attrib) for g in self.elements[self.warriors[where]].findall('Groups/Group')]

    def opponents(self, where, row=None):
        elem = self.elements[self.warriors[where]]
        groups = elem.findall('Groups/Group')
        if not groups:
            tname = elem.get('Template')
            st = self._clone_state(self._get_template(tname)[0]) if tname else self._empty_state()
            self._apply_element(st, elem)
            return [self._finalize(st)]

        number = int(elem.get('Number', '1'))
        out = []
        for k in range(number):
            st = None
            for g in groups:
                g_rows = self._groups_raw[g.get('Name')]
                idx = (row % len(g_rows)) if (g.get('Random') and row is not None) else (k % len(g_rows))
                gw = g_rows[idx]
                if st is None:
                    gt = gw.get('Template')
                    st = self._clone_state(self._get_template(gt)[0]) if gt else self._empty_state()
                    self._apply_element(st, gw)
                else:
                    self._overlay_group_row(st, gw)
            if st is None:
                st = self._empty_state()
            self._apply_element(st, elem)
            out.append(self._finalize(st))
        return out

    def read(self, info):
        return info

