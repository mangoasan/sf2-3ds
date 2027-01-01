"""Checkpoint evidence for the perks in a hit, for the choice of a battle and for the Tactic Standard with its tables."""
import json

from sf2_recovery import ROOT, sha256

MUTATIONS = 'docs/recovery/fight-battles-mutation.json'
PREVIOUS = 'fight-effects-262'
TABLE_MUTATIONS = 'docs/recovery/fight-tactic-table-mutation.json'
CHECKPOINT = 'fight-tactic-table-271'
STEPS = ('fight-perks', 'fight-battles', 'fight-tactic-table')


def audit_battles(destination, manifest, state, verify):
    prior = json.loads((destination/f'history/{PREVIOUS}/snapshot-manifest.json').read_text())
    for name, digest in prior['result_sha256'].items():
        if json.loads((destination/name).read_text())['result_sha256'] != digest:
            raise RuntimeError('The perks or battles changed a previous result digest: '+name)
    results = {}
    for stem in STEPS:
        rows = [json.loads((destination/n).read_text()) for n in (
            f'{stem}-validation.json', f'{stem}-hardfp-validation.json', f'fighter-preview-{stem}-validation.json')]
        for r, hard, application in zip(rows, (False, True, True), (False, False, True)):
            if (r['status'] != 'pass' or r['hard_float'] != hard or r['application_elf'] != application or
                    (application and not r['files_equal_built_application'])):
                raise RuntimeError(f'{stem} evidence mismatch')
            verify(*next(([p, h] for p, h in r['implementation_sha256'].items() if p.endswith(f"verify-{stem}.py"))))
        if rows[0]['result_sha256'] != rows[1]['result_sha256']:
            raise RuntimeError(f'{stem}: the two ABIs differ')
        results[stem] = dict(result_sha256=rows[0]['result_sha256'], application_result_sha256=rows[2]['result_sha256'],
                             limitations=rows[0]['limitations'])
    perks = json.loads((destination/'fight-perks-validation.json').read_text())
    if (set(perks['perk_moves_played']) != {'DoubleSweep', 'DoubleJumpKick', 'ElbowStrike', 'TwoFootJumpKick', 'BackFlipKick', 'ThrowSuplex'} or
            perks['guards_opened_by_the_perk'] < 1 or perks['sanitizer_run'] != 'test_fight_perks: PASS'):
        raise RuntimeError('fight-perks evidence incomplete')
    battles = json.loads((destination/'fight-battles-validation.json').read_text())
    if set(battles['battles']) != {'kenji', 'monkey', 'iron'}:
        raise RuntimeError('fight-battles: battles missing')
    tables = json.loads((destination/'fight-tactic-table-validation.json').read_text())
    if (not {'attack table', 'movement table', 'dodge table', 'cautious', 'quick attack', 'evade of a throw', 'block', 'chance'} <= set(tables['decisions']) or
            not tables['sanitizer_run'].startswith('test_fight_tactic_table: PASS') or tables['statistics']['round_frames'] < 5000 or
            any(not v for k, v in tables['original_arm_hit_counts'].items() if k not in ('one_weapon', 'dodge_possible'))):
        raise RuntimeError('fight-tactic-table evidence incomplete')
    mutation, more = (json.loads((ROOT/p).read_text()) for p in (MUTATIONS, TABLE_MUTATIONS))
    if mutation['status'] != 'pass' or len(mutation['mutations']) != 3 or more['status'] != 'pass' or len(more['mutations']) < 4:
        raise RuntimeError('Perk, battle and table mutations missing')
    for row in mutation['mutations'] + more['mutations']:
        if (not row['detected'] or not row['returncode'] or not row['restored_cmp'] or row['mutated_sha256'] == row['restored_sha256'] or
                row['restored_sha256'] != sha256((ROOT/row['source']).read_bytes())):
            raise RuntimeError('Perk/battle mutation or restoration mismatch')
    for path in (MUTATIONS, TABLE_MUTATIONS, 'tools/sf2_fight_battles_audit.py', 'tools/sf2_fight_tactic_table_oracle.py', 'tools/sf2_fight_tactic_tables.py',
                 'engine/src/fight_tactic_table.c', 'engine/tests/test_fight_tactic_table.c', 'docs/FIGHT_TACTIC_TABLE.md', 'tools/sf2_battles.py', 'tools/sf2_fight_battles_assets.py', 'tools/sf2_fight_perks_oracle.py',
                 'engine/src/fight_perks.c', 'engine/tests/test_fight_perks.c', 'fighter/source/battle_data.h', 'fighter/source/main.cpp',
                 'docs/FIGHT_PERKS.md', 'docs/FIGHT_BATTLES.md'):
        verify(path, sha256((ROOT/path).read_bytes()))
    state['fight_battles_results'] = dict(results, integrated_into_fighter_preview=True, mutation_evidence=[MUTATIONS, TABLE_MUTATIONS])
    current = state['current_result_digest_count'] + 2 * len(STEPS)
    state['checkpoint_digest_preservation'] = dict(previous_runtime_checkpoint=PREVIOUS,
        previous_checkpoint_results=len(prior['result_sha256']), preserved_checkpoint_results=len(prior['result_sha256']), current_results=current)
    state.update(runtime_checkpoint=CHECKPOINT, previous_runtime_checkpoint=PREVIOUS, current_result_digest_count=current,
                 checkpoint_light_steps=list(STEPS), light_steps_since_checkpoint=[], last_full_matrix=CHECKPOINT)
    state['next_action'] = 'Weapons (Shin: WEAPON_KUNAI) with their Moves, models and tables of the Tactic, then missiles (children of a fighter). ' \
        f'Preserve all {current} result digests.'
