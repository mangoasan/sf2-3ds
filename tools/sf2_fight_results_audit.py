"""Checkpoint evidence for the prize and the results of a fight."""
import json

from sf2_recovery import ROOT, sha256

MUTATIONS = 'docs/recovery/fight-results-mutation.json'
PREVIOUS = 'fight-scene-247'
STEPS = {
    'fight-results': (dict(hits=160, prizes=400, accumulated=100, dialogs=6, frames=1600, rows=11000, glyphs=400, pressed=4),
                      {'Sf2FightScore': 16, 'Sf2FightPrizeFactors': 20, 'Sf2FightPrize': 56, 'Sf2FightResults': 216, 'Sf2FightResultRow': 32,
                       'Sf2FightResultLabel': 440}, ('0x4a405e40', '0x4a7091b4', '0x4a3f8fe8', '0x4a367ab8', '0x4a0236b4', '0x4a36a568')),
    'fight-style': (dict(sequences=8, hits=500, frames=1500, rounds=16, columns=3900, level_ups=6),
                    {'Sf2FightStyle': 548, 'Sf2FightStyleRules': 36, 'Sf2FightStyleColumn': 8, 'Sf2FightStylePlace': 20},
                    ('0x4a405e40', '0x4a4025ec', '0x4a4023f4', '0x4a3fe5e4', '0x4a403ca4', '0x4a403bcc')),
}


def audit_results(destination, manifest, state, verify):
    prior = json.loads((destination/f'history/{PREVIOUS}/snapshot-manifest.json').read_text())
    for name, digest in prior['result_sha256'].items():
        if json.loads((destination/name).read_text())['result_sha256'] != digest:
            raise RuntimeError('The results step changed a previous result digest: '+name)
    results = {}
    for stem, (least, layouts, needed) in STEPS.items():
        rows = [json.loads((destination/n).read_text()) for n in (
            f'{stem}-validation.json', f'{stem}-hardfp-validation.json', f'fighter-preview-{stem}-validation.json')]
        for r, hard, application in zip(rows, (False, True, True), (False, False, True)):
            if (r['status'] != 'pass' or r['hard_float'] != hard or r['application_elf'] != application or r['portable_arm32_layouts'] != layouts or
                    any(e not in r['original_entries'] for e in needed) or any(r[k] < v for k, v in least.items()) or
                    r['sanitizer_run'] != f"test_{stem.replace('-', '_')}: PASS" or r['result_sha256'] != rows[0]['result_sha256']):
                raise RuntimeError(f'{stem} evidence mismatch')
            verify(r['artifact'], r['artifact_sha256'])
            verify('input/marmalade-1.9.38/ShadowFight2.elf', r['original_sha256'])
        results[stem] = {k: rows[0][k] for k in (*least, 'result_sha256', 'limitations')}
    mutation = json.loads((ROOT/MUTATIONS).read_text())
    if mutation['status'] != 'pass' or len(mutation['mutations']) != 8:
        raise RuntimeError('Results mutations missing')
    for row in mutation['mutations']:
        if (not row['detected'] or not row['returncode'] or not row['restored_cmp'] or row['mutated_sha256'] == row['restored_sha256'] or
                row['restored_sha256'] != sha256((ROOT/row['source']).read_bytes())):
            raise RuntimeError('Results mutation/restoration mismatch')
    for path in (MUTATIONS, 'tools/sf2_fight_results_audit.py', 'tools/sf2_fight_results_oracle.py', 'tools/sf2_fight_style_oracle.py',
                 'tools/sf2_fight_style_assets.py', 'fighter/source/hud_results.h', 'fighter/source/hud_style.h'):
        verify(path, sha256((ROOT/path).read_bytes()))
    state['fight_results_results'] = dict(results, integrated_into_fighter_preview=True, mutation_evidence=MUTATIONS)
    current = state['current_result_digest_count'] + 6         # set by audit_scene
    state['checkpoint_digest_preservation'] = dict(previous_runtime_checkpoint=PREVIOUS,
        previous_checkpoint_results=len(prior['result_sha256']), preserved_checkpoint_results=len(prior['result_sha256']), current_results=current)
    state.update(runtime_checkpoint='fight-style-253', previous_runtime_checkpoint=PREVIOUS, current_result_digest_count=current,
                 checkpoint_light_steps=['gui-short', 'fight-results', 'fight-style'], light_steps_since_checkpoint=[])
    state['next_action'] = state['next_action'].replace('Results screen 4a40cab4; then the style bar 4a4025ec, beams', 'Beams').replace('Preserve all 241', f'Preserve all {current}')
