"""Checkpoint evidence for the effects of a fight: flashes and drops, beams and leaves, the arrow."""
import json

from sf2_recovery import ROOT, sha256

MUTATIONS = 'docs/recovery/fight-effects-mutation.json'
PREVIOUS = 'fight-style-253'
STEPS = {
    'fight-sparks': (dict(arctangents=3000, sequences=10, flashes=140, overlapping=90, ticks=2600, frames=1600, places=4700, showers=12, drop_frames=4300),
                     {'Sf2FightSpark': 132, 'Sf2FightDrops': 116, 'Sf2FightDrop': 20},
                     ('0x4a4540a8', '0x4a496444', '0x4a4aa12c', '0x4a0236b4', '0x4a4ab514', '0x4a3f0e18', '0x4a4aa2e8', '0x4a4aa7b0')),
    'scene-effects': (dict(sines=3000, sequences=5, frames=1980, pictures=18000, particles=55000, most=26),
                      {'Sf2ScenePoint': 20, 'Sf2ScenePicture': 120, 'Sf2SceneParticleRules': 300, 'Sf2SceneParticle': 188, 'Sf2SceneParticles': 36},
                      ('0x4a42b458', '0x4a42c83c', '0x4a18a7a0', '0x4a04d2a0', '0x4a04c9b8', '0x4a185ef8')),
    'fight-arrow': (dict(sequences=6, frames=2520, turns=24), {'Sf2FightArrow': 16}, ('0x4a3f0938', '0x4a4a9868')),
}


def audit_effects(destination, manifest, state, verify):
    prior = json.loads((destination/f'history/{PREVIOUS}/snapshot-manifest.json').read_text())
    for name, digest in prior['result_sha256'].items():
        if json.loads((destination/name).read_text())['result_sha256'] != digest:
            raise RuntimeError('The effects step changed a previous result digest: '+name)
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
    if mutation['status'] != 'pass' or len(mutation['mutations']) != 9:
        raise RuntimeError('Effects mutations missing')
    for row in mutation['mutations']:
        if (not row['detected'] or not row['returncode'] or not row['restored_cmp'] or row['mutated_sha256'] == row['restored_sha256'] or
                row['restored_sha256'] != sha256((ROOT/row['source']).read_bytes())):
            raise RuntimeError('Effects mutation/restoration mismatch')
    for path in (MUTATIONS, 'tools/sf2_fight_effects_audit.py', 'tools/sf2_fight_sparks_oracle.py', 'tools/sf2_fight_sparks_assets.py',
                 'tools/sf2_scene_effects_oracle.py', 'tools/sf2_fight_scene_assets.py', 'tools/sf2_fight_sounds_assets.py',
                 'fighter/source/hit_sparks.h', 'fighter/source/fight_scene.h', 'fighter/source/hud_texture.h', 'fighter/source/sound_output.h'):
        verify(path, sha256((ROOT/path).read_bytes()))
    state['fight_effects_results'] = dict(results, integrated_into_fighter_preview=True, mutation_evidence=MUTATIONS)
    current = state['current_result_digest_count'] + 9         # set by audit_results
    state['checkpoint_digest_preservation'] = dict(previous_runtime_checkpoint=PREVIOUS,
        previous_checkpoint_results=len(prior['result_sha256']), preserved_checkpoint_results=len(prior['result_sha256']), current_results=current)
    state.update(runtime_checkpoint='fight-effects-262', previous_runtime_checkpoint=PREVIOUS, current_result_digest_count=current,
                 checkpoint_light_steps=['fight-gpu', 'fight-view', 'fight-effects'], light_steps_since_checkpoint=[])
    state['next_action'] = 'Perks in a hit (PERK_BEGINNER and levels 2-17), Tactics of 0x4a449898, CreatePlayer 0x4a49a410, weapon loss 0x4a49aff0. ' \
        f'Preserve all {current} result digests.'
