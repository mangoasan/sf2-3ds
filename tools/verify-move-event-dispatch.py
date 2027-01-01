#!/usr/bin/env python3
"""Differential genuine ARM verifier for no-enemy outer event dispatch 0x4a489afc."""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import os
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_move_document import preprocess
from sf2_move_event_dispatch_oracle import OriginalMoveEventDispatch, BOUNDARIES, bucket_offset

loader_p = importlib.util.spec_from_file_location('producer', ROOT / 'tools/verify-move-candidate-producer.py')
P = importlib.util.module_from_spec(loader_p)
loader_p.loader.exec_module(P)

loader_a = importlib.util.spec_from_file_location('action_prod', ROOT / 'tools/verify-move-action-producer.py')
A = importlib.util.module_from_spec(loader_a)
loader_a.loader.exec_module(A)

F, T, require, alloc = P.F, P.T, P.require, P.alloc

BUCKET_INDEX = {
    1: 1, 2: 2, 3: 3, 9: 4, 10: 5, 11: 6, 12: 7,
    6: 8, 7: 9, 13: 10, 14: 11, 15: 12,
}


def bidx(event_type):
    return BUCKET_INDEX.get(event_type & 0xffffffff, 0)


def layouts(ptr):
    ty = A.layouts(ptr)
    U, V = C.c_uint32, ty['P']
    ty['MoveBucket'] = type('MoveBucket', (C.Structure,), {'_fields_': [('moves', V), ('count', U)]})
    ty['TriggerBucket'] = type('TriggerBucket', (C.Structure,), {'_fields_': [('triggers', V), ('count', U)]})
    ty['DispatchModel'] = type('DispatchModel', (C.Structure,), {'_fields_': [
        ('model', V), ('word_228', U), ('word_22c', U),
        ('move_buckets', ty['MoveBucket'] * 13),
        ('trigger_buckets', ty['TriggerBucket'] * 13),
    ]})
    ty['CandTable'] = type('CandTable', (C.Structure,), {'_fields_': [
        ('buffers', V), ('count', U), ('capacity', U),
    ]})
    ty['DispatchStats'] = type('DispatchStats', (C.Structure,), {'_fields_': [
        ('events_processed', U), ('model_visits', U),
        ('move_bucket_base_hits', U), ('trigger_bucket_base_hits', U),
        ('candidates_added', U), ('actions_queued', U),
        ('move_stats', ty['Stats']),
        ('action_stats', ty['ActionStats']),
    ]})
    if ptr == 4:
        require((
            C.sizeof(ty['MoveBucket']),
            C.sizeof(ty['TriggerBucket']),
            C.sizeof(ty['DispatchModel']),
            C.sizeof(ty['CandTable']),
            C.sizeof(ty['DispatchStats']),
        ) == (8, 8, 220, 12, 84), 'Dispatch ARM32 layouts')
    return ty


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--report-name')
    args = ap.parse_args()
    suffix = '-hardfp' if args.hard_float else ''

    flags = [
        os.environ.get('CC', 'clang'), '-std=c11', '-O2',
        '-Wall', '-Wextra', '-Werror', '-Wconversion',
        '-ffp-contract=off', '-fno-fast-math',
        '-I', str(ROOT / 'engine/include'),
    ]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    lib = temp_path('libsf2-move-event-dispatch' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib)], check=True)
    arm = ROOT / 'build/recovery/armv6k' / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    machines = [T.NativeMachine(C.CDLL(str(lib))), T.ArmMachine(arm)]
    tys = [layouts(m.ptr) for m in machines]

    o = OriginalMoveEventDispatch()
    source = INPUT / 'unpacked/files/assets/animations/moves.xml'
    source_sha = sha256(source.read_bytes())
    root, _ = preprocess(ET.parse(source).getroot())

    supported = {
        'RoundStage', 'Keys', 'Player', 'Health', 'Operator',
        'CurrentInterval', 'CurrentAnimation', 'PhysicsFrameNumber',
        'RoundResult', 'Bullets', 'Name', 'ModExists',
    }

    def supports(el):
        return el is None or all(c.tag in supported and (c.tag != 'Operator' or supports(c)) for c in el)

    def selected_el(el):
        ev = el.find('Events')
        return ev is not None and supports(el.find('Conditions')) and all(e.tag != 'IntervalStart' for e in ev)

    # Select representative whole corpus Moves (including FrontKick/UpperCut/LowKick/StanceIdle)
    # and all 18 supported whole corpus Triggers.
    want_moves = {'StanceIdle', 'FrontKick', 'UpperCut', 'LowKick', 'WalkForward', 'WalkBackward', 'HitHead', 'Block'}
    corpus_move_els = []
    for el in root.find('Moves'):
        if selected_el(el) and (el.get('Name') in want_moves or len(corpus_move_els) < 16):
            corpus_move_els.append(el)
    corpus_move_count = len(corpus_move_els)

    fixture_move_xml = [
        # Move in AnimationEnd bucket that copies Move name "CrossKick" into ctx+0x14 (even when Conditions fail!)
        '<Move Name="CrossKickPass"><Events><AnimationEnd Player="Me"/></Events><Conditions><RoundStage Name="Fight"/></Conditions></Move>',
        '<Move Name="CrossKickFail"><Events><AnimationEnd Player="Me"/></Events><Conditions><RoundStage Name="EndStance"/></Conditions></Move>',
        # KeyPressed Move (chained gate)
        '<Move Name="ChainedKeyMove"><Events><KeyPressed Player="Me"/></Events><Conditions><RoundStage Name="Fight"/></Conditions></Move>',
        # Hit Move (checks target Block in Move branch!)
        '<Move Name="HitMove"><Events><Hit Player="Both"/></Events><Conditions><RoundStage Name="Fight"/></Conditions></Move>',
        # Strike Move (named Attack part)
        '<Move Name="StrikeMove"><Events><Strike Player="Both" Name="Fist"/></Events></Move>',
        # Base bucket Move (placed explicitly into bucket 0 to test switch-miss codes 0/4/5/8/16)
        '<Move Name="BaseMissMove"><Events><EveryFrame Player="Enemy"/></Events></Move>',
        # EveryFrame / RoundStageStart / Birth / KeyReleased / AnimationStart / IntervalEnd / ModExpires Moves
        '<Move Name="EveryMove"><Events><EveryFrame Player="Me"/></Events></Move>',
        '<Move Name="StageMove"><Events><RoundStageStart Player="Both" Name="Fight"/></Events></Move>',
        '<Move Name="BirthMove"><Events><Birth Player="Both"/></Events></Move>',
        '<Move Name="KeyRelMove"><Events><KeyReleased Player="Me" Name="CrossKick"/></Events></Move>',
        '<Move Name="AnimStartMove"><Events><AnimationStart Player="Both"/></Events></Move>',
        '<Move Name="IntervalMove"><Events><IntervalEnd Player="Both" Type="Attack" Name="HitBox"/></Events></Move>',
        '<Move Name="ModExpMove"><Events><ModExpires Player="Both" Name="Bleed"/></Events><Conditions><ModExists Perk="PerkA" Name="Buff"/></Conditions></Move>',
    ]
    move_els = corpus_move_els + [ET.fromstring(s) for s in fixture_move_xml]
    parsed_mv_ev = o.parse_events([el.find('Events') for el in move_els])
    mv_wraps = []
    for el in move_els:
        w = ET.Element('Transitions')
        tr = ET.SubElement(w, 'Transition')
        co = el.find('Conditions')
        if co is not None:
            tr.append(co)
        mv_wraps.append(w)
    parsed_mv_co = o.parse_all(mv_wraps)
    move_defs = []
    for i, el in enumerate(move_els):
        rec = parsed_mv_co[i][0][0]
        ptrs = parsed_mv_ev[i][0]
        mname = el.get('Name')
        # Give CrossKickPass/CrossKickFail Move name b"CrossKick" so Actions $Move can match it!
        names = [b'CrossKick'] if mname.startswith('CrossKick') else [mname.encode()]
        move_defs.append(dict(
            name=mname, spec_ptrs=ptrs, specs=[o.read_spec(p) for p in ptrs],
            cond_rec=rec, conditions=o.read_record(rec)['conditions'],
            names=names, word_5c=0, word_80=0x100 + i, identity=i + 1,
        ))
    # IntervalStart twin Move
    mv_iv = next(d for d in move_defs if d['name'] == 'IntervalMove')
    twin_mv = 0x37000900
    o.uc.mem_write(twin_mv, bytes(o.uc.mem_read(mv_iv['spec_ptrs'][0], 0x44)))
    o.put32(twin_mv + 8, 11)
    move_defs.append(dict(mv_iv, name='IntervalStartMove', spec_ptrs=[twin_mv],
                          specs=[o.read_spec(twin_mv)], identity=len(move_defs) + 1))

    # Whole corpus Triggers + directed fixture Triggers
    corpus_tr_els = [el for el in root.find('Triggers') if selected_el(el)]
    corpus_tr_count = len(corpus_tr_els)
    excluded_triggers = [el.get('Name') for el in root.find('Triggers') if not selected_el(el)]

    fixture_tr_xml = [
        # Observes $Move written by Move branch in the SAME AnimationEnd visit!
        '<Trigger Name="CrossDollarMove"><Events><AnimationEnd Name="$Move" Player="Me"/></Events></Trigger>',
        # Duplicate spec in same Trigger
        '<Trigger Name="DupEvery"><Events><EveryFrame Player="Me"/><EveryFrame Player="Me"/></Events></Trigger>',
        # Hit Trigger (checks source Block in Actions branch!)
        '<Trigger Name="HitAction"><Events><Hit Player="Both"/></Events><Conditions><RoundStage Name="Fight"/></Conditions></Trigger>',
        # Chained KeyPressed Trigger
        '<Trigger Name="KeyAction"><Events><KeyPressed Player="Me"/></Events></Trigger>',
        # Strike Trigger (for missing-part guard check)
        '<Trigger Name="StrikeAction"><Events><Strike Player="Both" Name="Fist"/></Events></Trigger>',
        # Base bucket Trigger (placed explicitly into bucket 0 to test switch-miss codes 0/4/5/8/16)
        '<Trigger Name="BaseMissTrigger"><Events><EveryFrame Player="Enemy"/></Events></Trigger>',
        # IntervalEnd / ModExpires / RoundStageStart / Birth / AnimationStart / KeyReleased
        '<Trigger Name="IntervalAction"><Events><IntervalEnd Player="Both" Type="Attack" Name="HitBox"/></Events></Trigger>',
        '<Trigger Name="ModExpAction"><Events><ModExpires Player="Both" Name="Bleed"/></Events><Conditions><ModExists Perk="PerkA" Name="Buff"/></Conditions></Trigger>',
        '<Trigger Name="StageAction"><Events><RoundStageStart Player="Both" Name="Fight"/></Events></Trigger>',
        '<Trigger Name="BirthAction"><Events><Birth Player="Both"/></Events></Trigger>',
        '<Trigger Name="AnimStartAction"><Events><AnimationStart Player="Both"/></Events></Trigger>',
        '<Trigger Name="KeyRelAction"><Events><KeyReleased Player="Me" Name="CrossKick"/></Events></Trigger>',
    ]
    tr_els = corpus_tr_els + [ET.fromstring(s) for s in fixture_tr_xml]
    parsed_tr_ev = o.parse_events([el.find('Events') for el in tr_els])
    tr_wraps = []
    for el in tr_els:
        w = ET.Element('Transitions')
        tr = ET.SubElement(w, 'Transition')
        co = el.find('Conditions')
        if co is not None:
            tr.append(co)
        tr_wraps.append(w)
    parsed_tr_co = o.parse_all(tr_wraps)
    tr_defs = []
    for i, el in enumerate(tr_els):
        rec = parsed_tr_co[i][0][0]
        ptrs = parsed_tr_ev[i][0]
        tr_defs.append(dict(
            name=el.get('Name'), spec_ptrs=ptrs, specs=[o.read_spec(p) for p in ptrs],
            cond_rec=rec, conditions=o.read_record(rec)['conditions'],
            names=[], word_5c=0, word_80=0, identity=i + 1,
        ))
    tr_iv = next(d for d in tr_defs if d['name'] == 'IntervalAction')
    twin_tr = 0x37000980
    o.uc.mem_write(twin_tr, bytes(o.uc.mem_read(tr_iv['spec_ptrs'][0], 0x44)))
    o.put32(twin_tr + 8, 11)
    tr_defs.append(dict(tr_iv, name='IntervalStartAction', spec_ptrs=[twin_tr],
                        specs=[o.read_spec(twin_tr)], identity=len(tr_defs) + 1))

    # Unsupported Condition tree for refusal checks
    uns_xml = [ET.fromstring('<Transitions><Transition><Conditions><Distance/></Conditions></Transition></Transitions>')]
    uns_parsed = o.parse_all(uns_xml)

    # Verify bucket index helper on native + ARM11 for all codes 0..16 and 0xffffffff
    for m in machines:
        for code in list(range(17)) + [0xffffffff]:
            require(m.call('sf2_move_event_bucket_index', 'u', code) == bidx(code), f'bucket index {code}')

    # Index Move and Trigger definitions into 13 buckets by their spec types
    mv_by_bucket = {b: [] for b in range(13)}
    for idx, d in enumerate(move_defs):
        if d['name'] == 'BaseMissMove':
            mv_by_bucket[0].append(idx)
            continue
        seen_b = set()
        for sp in d['specs']:
            bi = bidx(sp['type'])
            if bi not in seen_b:
                mv_by_bucket[bi].append(idx)
                seen_b.add(bi)
    # Add duplicate Move in bucket 5 (AnimationEnd) and bucket 10 (EveryFrame) to verify dedup
    mv_by_bucket[5].append(mv_by_bucket[5][-1])
    mv_by_bucket[10].append(mv_by_bucket[10][-1])

    tr_by_bucket = {b: [] for b in range(13)}
    for idx, d in enumerate(tr_defs):
        if d['name'] == 'BaseMissTrigger':
            tr_by_bucket[0].append(idx)
            continue
        seen_b = set()
        for sp in d['specs']:
            bi = bidx(sp['type'])
            if bi not in seen_b:
                tr_by_bucket[bi].append(idx)
                seen_b.add(bi)
    # Add duplicate Trigger pointer in bucket 5 (AnimationEnd) and bucket 10 (EveryFrame) to verify NO dedup
    cross_tr_idx = next(i for i, d in enumerate(tr_defs) if d['name'] == 'CrossDollarMove')
    dup_tr_idx = next(i for i, d in enumerate(tr_defs) if d['name'] == 'DupEvery')
    tr_by_bucket[5].append(cross_tr_idx)
    tr_by_bucket[10].append(dup_tr_idx)

    # Reverse map bucket index -> representative event_type for ARM bucket setter
    rep_type = {0: 0, 1: 1, 2: 2, 3: 3, 4: 9, 5: 10, 6: 11, 7: 12, 8: 6, 9: 7, 10: 13, 11: 14, 12: 15}

    stats = Counter()
    coverage = set()
    digest = hashlib.sha256()

    initial = dict(
        intervals=[], moves=[b'InitMove'],
        animations=[[b'old-me'], [b'old-enemy'], [b'old-parent'], [b'old-child']],
        physics=[0, 0, 0],
    )
    parents = [1, None, None, None]
    children = [[2, 3], [], [], []]
    # Model 0 has current animation name b"CrossKick" so AnimationEnd $Move matches
    # ONLY AFTER Move branch copies b"CrossKick" into ctx+0x14!
    rows = [
        P.encode_row(0, stage=2, check=0, anim_names=[b'CrossKick']),
        P.encode_row(1, stage=2, check=0, anim_names=[b'StanceIdle']),
        P.encode_row(2, stage=2, check=0, anim_names=[b'StanceIdle']),
        P.encode_row(3, stage=2, check=0, anim_names=[b'StanceIdle']),
    ]
    groups = [[[(b'PerkA', b'Buff', b'ModFlag', 0)]]]

    # Sequences of model orders per active mode: 5 (with duplicate 0), shrink to 2, empty 0, grow to 3
    orders = [
        [0, 1, 0, 3, 2],
        [0, 1],
        [],
        [0, 3, 0],
    ]

    for active in (False, True):
        o.initialize(initial, 0x12345678, 4)
        o.reset_candidates_table()
        o.reset_queue()
        encoded = o.update_sources(rows, parents, children)
        if active:
            o.update_manager(groups, [])

        for order in orders:
            for i in range(4):
                o.put32(o.obj(i) + 0x2a4 + 0x7c, 0)
                o.put32(o.obj(i) + 0x2a4 + 0x84, 0xffffffff)
                o.put32(o.obj(i) + 0x2a4 + 0x88, 0x1234)
                o.uc.mem_write(o.obj(i) + 0x2a4 + 0xa8, b'\0')
                o.put32(o.obj(i) + 0x228, 0xdeadbeef)
                o.put32(o.obj(i) + 0x22c, 0xfeedface)

            o.run_manager(order, active)
            o.reset_producer_arena(len(order))

            # Reset spec type_name strings and backpointers
            for d in move_defs + tr_defs:
                for sp in d['specs']:
                    o.uc.mem_write(sp['address'] + 0x1c, o.prod_string(sp['type_name']))
                    o.put32(sp['address'] + 4, 0)

            mv_ptrs = [o.build_move(d['spec_ptrs'], d['cond_rec'], d['names'], d['word_5c'], d['word_80'])
                       for d in move_defs]
            tr_ptrs = [o.build_trigger(d['spec_ptrs'], d['cond_rec']) for d in tr_defs]
            arm_mv = {p: i for i, p in enumerate(mv_ptrs)}
            arm_tr = {p: i for i, p in enumerate(tr_ptrs)}
            arm_model = {o.obj(i): i for i in range(4)}

            # Populate all 13 Move and Trigger buckets on every model 0..3
            for i in range(4):
                o.clear_model_buckets(i)
                for bi in range(13):
                    o.set_model_move_bucket(i, rep_type[bi], [mv_ptrs[k] for k in mv_by_bucket[bi]])
                    o.set_model_trigger_bucket(i, rep_type[bi], [tr_ptrs[k] for k in tr_by_bucket[bi]])

            # Prepare portable states (native + ARM11)
            states = []
            for m, ty in zip(machines, tys):
                st = P.setup_portable_state(m, ty, 0x12345678, order, rows, parents, children,
                                            encoded, active, groups, [], {})
                # Write portable moves & triggers
                mv_arr, mv_sels, mv_specs = P.write_portable_moves(st, move_defs)
                tr_ptrs_p, tr_specs = A.write_triggers(st, tr_defs)
                # Build contiguous per-bucket arrays
                pm_size = C.sizeof(ty['ProdMove'])
                mv_bucket_ptrs = {}
                tr_bucket_ptrs = {}
                for bi in range(13):
                    raw_m = b''.join(m.read(mv_arr + k * pm_size, pm_size) for k in mv_by_bucket[bi])
                    mv_bucket_ptrs[bi] = (alloc(m, raw_m) if raw_m else 0, len(mv_by_bucket[bi]))
                    raw_t = b''.join(tr_ptrs_p[k].to_bytes(m.ptr, 'little') for k in tr_by_bucket[bi])
                    tr_bucket_ptrs[bi] = (alloc(m, raw_t) if raw_t else 0, len(tr_by_bucket[bi]))
                # Build 4 Sf2MoveDispatchModel structs
                dmodels = []
                for i in range(4):
                    dm = ty['DispatchModel']()
                    dm.model = st['pmodels'][i]
                    dm.word_228 = 0xdeadbeef
                    dm.word_22c = 0xfeedface
                    for bi in range(13):
                        dm.move_buckets[bi] = ty['MoveBucket'](*mv_bucket_ptrs[bi])
                        dm.trigger_buckets[bi] = ty['TriggerBucket'](*tr_bucket_ptrs[bi])
                    dmodels.append(alloc(m, bytes(dm)))
                    own = ty['Owned'].from_buffer_copy(m.read(st['objects'][i], C.sizeof(ty['Owned'])))
                    own.context.ctx.direction = -1
                    m.write(st['objects'][i], bytes(own))
                    pm = ty['ProdModel'].from_buffer_copy(m.read(st['pmodels'][i], C.sizeof(ty['ProdModel'])))
                    pm.move_word_80 = 0x1234
                    m.write(st['pmodels'][i], bytes(pm))
                dm_arr = alloc(m, b''.join(dmodels[i].to_bytes(m.ptr, 'little') for i in order)) if order else 0
                # Build Sf2MoveCandidateTable with capacity 8 and pre-populated stale counts
                cbuf_size = C.sizeof(ty['CandBuf'])
                cand_size = C.sizeof(ty['Candidate'])
                buf_ptrs = []
                raw_bufs = bytearray()
                for s in range(8):
                    items_p = m.alloc(128 * cand_size)
                    buf_ptrs.append(items_p)
                    raw_bufs += bytes(ty['CandBuf'](items_p, 3 if s < 5 else 0, 128))
                cbufs_p = alloc(m, bytes(raw_bufs))
                ctable_p = alloc(m, bytes(ty['CandTable'](cbufs_p, 5, 8)))
                queue_p = alloc(m, bytes(ty['Queue'](m.alloc(8192 * m.ptr * 2), 0, 8192)))
                st.update(
                    mv_sels=mv_sels, mv_specs=mv_specs, trs=tr_ptrs_p, tr_specs=tr_specs,
                    dmodels=dmodels, dm_arr=dm_arr, cbufs_p=cbufs_p, ctable_p=ctable_p,
                    queue_p=queue_p,
                )
                states.append(st)

            # Reset ARM queue at start of each order sequence so portable queue matches
            o.reset_queue()

            # Build multi-event batches for this order:
            # Batch 0: empty events (must clear/resize out_candidates, preserve +0x228/+0x22c & queue)
            # Batch 1: AnimationEnd (Move->Actions $Move cross-branch!) + EveryFrame + duplicate AnimationEnd (dedup vs no-dedup)
            # Batch 2: Chained KeyPressed (ctx+0xa8 0->1 across branches) + RoundStageStart + Birth + KeyReleased + AnimationStart + IntervalStart + IntervalEnd + ModExpires
            # Batch 3: Switch-miss codes 0, 4, 5, 8, 16, 0xffffffff (base bucket!)
            # Batch 4..7: Hit with opposite source/target Block flags + Critical + Shock + Critical|Shock + Strike
            batches = [
                ('empty', (0, 0, 0, 0), []),
                ('cross_and_dedup', (0, 0, 0, 0), [
                    dict(type=10, source=0, target=1),
                    dict(type=13, source=0, target=1),
                    dict(type=10, source=0, target=1),
                ]),
                ('all_mapped', (0, 0, 0, 0), [
                    dict(type=2, source=0, target=None, chained=1),
                    dict(type=1, source=0, target=1, stage=2),
                    dict(type=14, source=0, target=1),
                    dict(type=3, source=0, target=1),
                    dict(type=9, source=0, target=1),
                    dict(type=11, source=0, target=1, interval=(b'HitBox', 4)),
                    dict(type=12, source=0, target=1, interval=(b'HitBox', 4)),
                    dict(type=15, source=0, target=1, expired_name=b'Bleed'),
                ]),
                ('switch_misses', (0, 0, 0, 0), [
                    dict(type=c, source=0, target=1) for c in (0, 4, 5, 8, 16, 0xffffffff)
                ]),
                ('hit_src_block', (0, 0, 1, 0), [dict(type=6, source=0, target=1)]),
                ('hit_tgt_block', (0, 0, 0, 1), [dict(type=6, source=0, target=1)]),
                ('hit_crit_shock_strike', (1, 1, 0, 0), [
                    dict(type=6, source=0, target=1),
                    dict(type=7, source=0, target=1),
                ]),
            ]

            for bname, flags_hit, ev_list in batches:
                cr, sh, bl, tbl = flags_hit
                o.set_model_hit_flags(0, cr, sh, bl)
                o.set_model_hit_flags(1, 0, 0, tbl)
                o.set_model_hit_target_anim(1, 0, 0, o.obj(1) + 0x3400, 0, 0)
                hit_desc = dict(class_kind=2, parts=[(b'Fist', 0, 100)], physics_active=0,
                                physics_frame=0, animation_move=1, animation_start=0,
                                animation_counter=0, critical=cr, shock=sh)

                # Set non-zero +0x228/+0x22c sentinels before each batch
                for i in range(4):
                    o.put32(o.obj(i) + 0x228, 0xdeadbeef)
                    o.put32(o.obj(i) + 0x22c, 0xfeedface)

                ev_addrs = []
                for ev in ev_list:
                    if ev['type'] in (6, 7):
                        ev['hit'] = hit_desc
                    addr = o.build_event_alloc(
                        ev['type'], ev['source'], ev['target'],
                        chained=ev.get('chained', 0), stage=ev.get('stage', 0),
                        interval=ev.get('interval'), hit=ev.get('hit'),
                        expired_name=ev.get('expired_name'),
                    )
                    ev_addrs.append(addr)

                require(not o.run_dispatch(ev_addrs), f'unexpected static guard in {bname}')

                # Verify ARM trace order: events outer, models inner, Move before Actions,
                # +0x228/+0x22c cleared before Move, exact bucket offset (including base bucket!)
                expected_trace = []
                for ev_addr, ev in zip(ev_addrs, ev_list):
                    et = ev['type'] & 0xffffffff
                    off = bucket_offset(et)
                    for oi in order:
                        mo = o.obj(oi)
                        expected_trace.append(('move', ev_addr, et, mo, mo + 0x08 + off, 0, 0))
                        expected_trace.append(('action', ev_addr, et, mo, mo + 0xb0 + off, 0, 0))
                require(o.dispatch_trace == expected_trace, f'ARM trace order/bucket mismatch in {bname}')

                # Read ARM outputs
                arm_cands_raw = o.read_candidates_table()
                require(len(arm_cands_raw) == len(order), 'ARM candidate table length')
                arm_cands = [
                    [(arm_mv[mv], sign, b8, ch, cidx, w10) for mv, sign, b8, ch, cidx, w10, _ in slot]
                    for slot in arm_cands_raw
                ]
                arm_queue = [(arm_tr[a], arm_model[b]) for a, b in o.read_queue()]

                # Check cross-branch $Move fired on model 0 in cross_and_dedup
                if bname == 'cross_and_dedup' and 0 in order:
                    require(any(ti == cross_tr_idx and mi == 0 for ti, mi in arm_queue),
                            'Actions $Move must observe Move branch ctx+0x14')
                    stats['cross_branch_dollar_move_hits'] += sum(
                        1 for ti, mi in arm_queue if ti == cross_tr_idx and mi == 0)

                stats['dispatch_calls'] += 1
                stats['events_total'] += len(ev_list)
                stats['model_visits'] += len(ev_list) * len(order)
                stats['candidates_total'] += sum(len(s) for s in arm_cands)
                coverage.add(f'batch:{bname}')
                for ev in ev_list:
                    coverage.add(f'event:{ev["type"] & 0xffffffff}')

                # Run portable C (native + ARM11) and compare everything
                for st in states:
                    m, ty = st['m'], st['ty']
                    for i, fl in ((0, (cr, sh, bl)), (1, (0, 0, tbl))):
                        pm = ty['ProdModel'].from_buffer_copy(m.read(st['pmodels'][i], C.sizeof(ty['ProdModel'])))
                        pm.critical, pm.shock, pm.block = fl
                        m.write(st['pmodels'][i], bytes(pm))
                    for i in range(4):
                        dm = ty['DispatchModel'].from_buffer_copy(m.read(st['dmodels'][i], C.sizeof(ty['DispatchModel'])))
                        dm.word_228 = 0xdeadbeef
                        dm.word_22c = 0xfeedface
                        m.write(st['dmodels'][i], bytes(dm))

                    ep_list = [P.write_portable_event(st, ev) for ev in ev_list]
                    ep_arr = alloc(m, b''.join(p.to_bytes(m.ptr, 'little') for p in ep_list)) if ep_list else 0
                    sp = m.alloc(C.sizeof(ty['DispatchStats']))

                    rc = m.call(
                        'sf2_move_event_dispatch', 'ppupuppp',
                        st['manager'], st['dm_arr'], len(order),
                        ep_arr, len(ev_list), st['ctable_p'], st['queue_p'], sp,
                    )
                    require(rc == 0, f'portable dispatch failed rc={rc} in {bname}')

                    # Compare candidate table
                    ct = ty['CandTable'].from_buffer_copy(m.read(st['ctable_p'], C.sizeof(ty['CandTable'])))
                    require(ct.count == len(order), 'portable candidate table count')
                    cbuf_size = C.sizeof(ty['CandBuf'])
                    cand_size = C.sizeof(ty['Candidate'])
                    port_cands = []
                    for s_idx in range(ct.count):
                        cb = ty['CandBuf'].from_buffer_copy(m.read(ct.buffers + s_idx * cbuf_size, cbuf_size))
                        slot = []
                        for ci in range(cb.count):
                            cd = ty['Candidate'].from_buffer_copy(m.read(cb.items + ci * cand_size, cand_size))
                            slot.append((st['mv_sels'].index(cd.move), cd.sign, cd.byte_8, cd.chained, cd.context, cd.word_10))
                        port_cands.append(slot)
                    require(port_cands == arm_cands, f'candidates mismatch in {bname}: {port_cands} != {arm_cands}')

                    # Compare action queue
                    q = ty['Queue'].from_buffer_copy(m.read(st['queue_p'], C.sizeof(ty['Queue'])))
                    raw_q = m.read(q.items, q.count * m.ptr * 2)
                    port_queue = []
                    for off in range(0, len(raw_q), m.ptr * 2):
                        a = int.from_bytes(raw_q[off:off + m.ptr], 'little')
                        b = int.from_bytes(raw_q[off + m.ptr:off + 2 * m.ptr], 'little')
                        port_queue.append((st['trs'].index(a), st['pmodels'].index(b)))
                    require(port_queue == arm_queue, f'action queue mismatch in {bname}')

                    # Compare model+0x228/+0x22c and shared context fields across all 4 models
                    for i in range(4):
                        dm = ty['DispatchModel'].from_buffer_copy(m.read(st['dmodels'][i], C.sizeof(ty['DispatchModel'])))
                        require(dm.word_228 == o.read32(o.obj(i) + 0x228), f'word_228 mismatch model {i} in {bname}')
                        require(dm.word_22c == o.read32(o.obj(i) + 0x22c), f'word_22c mismatch model {i} in {bname}')
                        own = ty['Owned'].from_buffer_copy(m.read(st['objects'][i], C.sizeof(ty['Owned'])))
                        pm = ty['ProdModel'].from_buffer_copy(m.read(st['pmodels'][i], C.sizeof(ty['ProdModel'])))
                        require(own.context.ctx.check == o.uc.mem_read(o.obj(i) + 0x2a4 + 0xa8, 1)[0], 'keys_check mismatch')
                        require(pm.event_link == o.read32(o.obj(i) + 0x2a4 + 0x7c), 'event_link mismatch')
                        require(pm.move_word_80 == o.read32(o.obj(i) + 0x2a4 + 0x88), 'move_word_80 mismatch')
                        arm_dir = int.from_bytes(o.uc.mem_read(o.obj(i) + 0x2a4 + 0x84, 4), 'little', signed=True)
                        require(own.context.ctx.direction == arm_dir, 'direction mismatch')

                    ds = ty['DispatchStats'].from_buffer_copy(m.read(sp, C.sizeof(ty['DispatchStats'])))
                    require(ds.events_processed == len(ev_list), 'stats events_processed')
                    require(ds.model_visits == len(ev_list) * len(order), 'stats model_visits')
                    base_events = sum(1 for ev in ev_list if bidx(ev['type']) == 0)
                    require(ds.move_bucket_base_hits == base_events * len(order), 'stats move base hits')
                    require(ds.trigger_bucket_base_hits == base_events * len(order), 'stats trigger base hits')
                    require(ds.candidates_added == sum(len(s) for s in arm_cands), 'stats candidates_added')

                digest.update(json.dumps([active, order, bname, arm_cands, arm_queue], separators=(',', ':')).encode())

            stats['queued_final_total'] += len(arm_queue)

    # Explicit refusals on native + ARM11 + genuine ARM static-guard stop on missing Attack part
    # Use last state (order = [0, 3, 0])
    hit_missing = dict(hit_desc, parts=[])
    ev_missing_addr = o.build_event_alloc(7, 0, 1, hit=hit_missing)
    require(o.run_dispatch([ev_missing_addr]), 'missing Attack part must reach ARM static guard 0x4a470930')
    stats['arm_static_guard_stops'] += 1

    for st in states:
        m, ty = st['m'], st['ty']
        # Missing Attack part refusal
        ep_miss = P.write_portable_event(st, dict(type=7, source=0, target=1, hit=hit_missing))
        ep_arr = alloc(m, ep_miss.to_bytes(m.ptr, 'little'))
        require(m.call('sf2_move_event_dispatch', 'ppupuppp',
                       st['manager'], st['dm_arr'], len(order), ep_arr, 1,
                       st['ctable_p'], st['queue_p'], 0) == 6, 'missing part refusal')
        stats['missing_part_refusals'] += 1

        # Table capacity refusal before writes
        ct_small = alloc(m, bytes(ty['CandTable'](st['cbufs_p'], 0, 1)))
        require(m.call('sf2_move_event_dispatch', 'ppupuppp',
                       st['manager'], st['dm_arr'], len(order), 0, 0,
                       ct_small, st['queue_p'], 0) == 5, 'table capacity refusal')
        stats['capacity_refusals'] += 1

        # Action queue capacity refusal during iteration
        ep_ev = P.write_portable_event(st, dict(type=13, source=0, target=1))
        ep_ev_arr = alloc(m, ep_ev.to_bytes(m.ptr, 'little'))
        q_zero = alloc(m, bytes(ty['Queue'](0, 0, 0)))
        require(m.call('sf2_move_event_dispatch', 'ppupuppp',
                       st['manager'], st['dm_arr'], len(order), ep_ev_arr, 1,
                       st['ctable_p'], q_zero, 0) == 5, 'queue capacity refusal')
        stats['capacity_refusals'] += 1

        # Structural NULL manager refusal
        require(m.call('sf2_move_event_dispatch', 'ppupuppp',
                       0, st['dm_arr'], len(order), 0, 0,
                       st['ctable_p'], st['queue_p'], 0) == 2, 'NULL manager refusal')
        stats['structural_refusals'] += 1

        # Enemy refusal before writes
        own = ty['Owned'].from_buffer_copy(m.read(st['objects'][0], C.sizeof(ty['Owned'])))
        own.model.enemy = st['objects'][1]
        m.write(st['objects'][0], bytes(own))
        require(m.call('sf2_move_event_dispatch', 'ppupuppp',
                       st['manager'], st['dm_arr'], len(order), 0, 0,
                       st['ctable_p'], st['queue_p'], 0) == 6, 'Enemy refusal')
        stats['enemy_refusals'] += 1
        own.model.enemy = 0
        m.write(st['objects'][0], bytes(own))

        # Unsupported Condition refusal inside dispatch
        d_uns = dict(tr_defs[dup_tr_idx], conditions=o.read_record(uns_parsed[0][0][0])['conditions'])
        tr_u, _ = A.write_triggers(st, [d_uns])
        dm_u = ty['DispatchModel'].from_buffer_copy(m.read(st['dmodels'][0], C.sizeof(ty['DispatchModel'])))
        dm_u.trigger_buckets[10] = ty['TriggerBucket'](alloc(m, tr_u[0].to_bytes(m.ptr, 'little')), 1)
        dm_u_p = alloc(m, bytes(dm_u))
        dm_u_arr = alloc(m, b''.join((dm_u_p if k == 0 else st['dmodels'][oi]).to_bytes(m.ptr, 'little')
                                     for k, oi in enumerate(order)))
        require(m.call('sf2_move_event_dispatch', 'ppupuppp',
                       st['manager'], dm_u_arr, len(order), ep_ev_arr, 1,
                       st['ctable_p'], st['queue_p'], 0) == 6, 'unsupported Condition refusal')
        stats['unsupported_refusals'] += 1

    missing = {k: v for k, v in o.dispatch_hits.items() if not v}
    require(not missing, f'missing ARM boundaries: {missing}')
    require(sha256(source.read_bytes()) == source_sha, 'source moves.xml changed')

    # ASan + UBSan unit test
    binary = temp_path('test-move-event-dispatch' + suffix)
    subprocess.run(
        flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g']
        + list(map(str, sources)) + [str(ROOT / 'engine/tests/test_move_event_dispatch.c'), '-lm', '-o', str(binary)],
        check=True,
    )
    subprocess.run([str(binary)], check=True)

    paths = [
        'engine/include/sf2/move_event_dispatch.h',
        'engine/src/move_event_dispatch.c',
        'engine/tests/test_move_event_dispatch.c',
        'engine/Makefile',
        'tools/sf2_move_event_dispatch_oracle.py',
        'tools/verify-move-event-dispatch.py',
        'tools/sf2_move_action_producer_oracle.py',
        'tools/verify-move-action-producer.py',
        'tools/sf2_move_candidate_producer_oracle.py',
        'tools/verify-move-candidate-producer.py',
        'docs/recovery/move-event-dispatch-arm-inspection.txt',
    ]
    report = dict(
        status='pass',
        step='move-event-dispatch',
        hard_float=args.hard_float,
        arm_float_abi='hardfp' if args.hard_float else 'softfp',
        arm_elf_sha256=sha256(arm.read_bytes()),
        statistics=dict(sorted(stats.items())),
        coverage=sorted(coverage),
        corpus_moves=corpus_move_count,
        fixture_moves=len(move_defs) - corpus_move_count,
        corpus_triggers=corpus_tr_count,
        fixture_triggers=len(tr_defs) - corpus_tr_count,
        excluded_whole_triggers=excluded_triggers,
        original_arm_boundaries={k: hex(v) for k, v in BOUNDARIES.items()},
        original_arm_hit_counts=o.dispatch_hits,
        arm_boundaries_verified=len(BOUNDARIES),
        portable_arm32_layouts=dict(
            move_bucket=8, trigger_bucket=8, dispatch_model=220,
            candidate_table=12, stats=84,
        ),
        original_functions_stubbed=False,
        original_arm_code_sha256=sha256(o.dispatch_code),
        source_move_inventory={el.get('Name'): sha256(ET.tostring(el, encoding='utf-8')) for el in corpus_move_els},
        source_trigger_inventory={el.get('Name'): sha256(ET.tostring(el, encoding='utf-8')) for el in corpus_tr_els},
        result_sha256=digest.hexdigest(),
        native_sanitizers='ASan + UBSan passed',
        source_files_unchanged=True,
        source_sha256=source_sha,
        implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
        limitations=[
            'No-enemy outer caller 0x4a489afc over model-owned contexts from 0x4a486d88; full MoveManager update 0x4a489fa0, registration/Locks/bucket construction and Enemy paths remain open',
            'Complete selected Move and Trigger Events/Conditions parsed; payload Actions remain source-backed opaque fixture data beyond this enqueue boundary, not executed',
            'Distance/Direction/Event Conditions and missing Attack part are unsupported; IntervalStart is an IntervalEnd copy with type+8=11',
            'Bounded caller-owned candidate table and action queue with borrowed stable owners/moves/triggers/specs; no C++ ownership/allocation-failure or 3DS memory-budget proof; not integrated into fighter',
        ],
        outer_caller_4a489afc_no_enemy=True,
        bucket_getters_4a495c5c_4a495d7c=True,
        switch_miss_returns_base_bucket=True,
        shared_context_move_to_actions=True,
        move_dedup_and_trigger_duplicates=True,
        locks_and_bucket_registration=False,
        action_payload_execution=False,
        move_manager_update_4a489fa0=False,
        enemy=False,
        integrated_into_fighter_preview=False,
    )
    out_name = args.report_name or ('move-event-dispatch' + suffix + '-validation.json')
    out_path = ROOT / 'build/recovery' / out_name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + '\n')
    print(f'PASS {dict(stats)}; {len(BOUNDARIES)} ARM boundaries; digest={digest.hexdigest()}', flush=True)


if __name__ == '__main__':
    main()
