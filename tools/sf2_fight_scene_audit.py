"""Checkpoint evidence for the sound of the Actions, the camera and the location of the fight."""
import json

from sf2_recovery import ROOT, sha256

MUTATIONS = 'docs/recovery/fight-scene-mutation.json'
PREVIOUS = 'fight-pace-223'
STEPS = {
    'sound-mixer': (dict(plays=1900, stops=600, samples=20000000, files_played=76), {'Sf2SoundEntry': 8, 'Sf2SoundMixer': 216},
                    ('0x4a2302e8', '0x4a00311c', '0x4a002184', '0x4a22e110', '0x4a22e068')),
    'fight-camera': (dict(frames=3700, hits=60, layers=18000, sines=4000),
                     {'Sf2FightScene': 40, 'Sf2FightCamera': 124, 'Sf2FightHitShake': 24, 'Sf2FightLayerPlace': 12},
                     ('0x4a42b458', '0x4a4ac208', '0x4a3f0938', '0x4a3f0660', '0x4a4a9868', '0x4a4aa840')),
}


def audit_scene(destination, manifest, state, verify):
    prior = json.loads((destination/f'history/{PREVIOUS}/snapshot-manifest.json').read_text())
    for name, digest in prior['result_sha256'].items():
        if json.loads((destination/name).read_text())['result_sha256'] != digest:
            raise RuntimeError('The scene step changed a previous result digest: '+name)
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
        results[stem] = {k: v for k, v in rows[0].items() if k not in (
            'status', 'hard_float', 'application_elf', 'original_sha256', 'artifact', 'artifact_sha256', 'implementation_sha256')}
    mutation = json.loads((ROOT/MUTATIONS).read_text())
    if mutation['status'] != 'pass' or len(mutation['mutations']) != 4:
        raise RuntimeError('Scene mutations missing')
    for row in mutation['mutations']:
        if (not row['detected'] or not row['returncode'] or not row['restored_cmp'] or row['mutated_sha256'] == row['restored_sha256'] or
                row['restored_sha256'] != sha256((ROOT/row['source']).read_bytes())):
            raise RuntimeError('Scene mutation/restoration mismatch')
    for path in (MUTATIONS, 'tools/sf2_fight_scene_audit.py', 'tools/sf2_fight_scene_assets.py', 'tools/sf2_fight_sounds_assets.py',
                 'fighter/source/fight_scene.h', 'fighter/source/sound_output.h', 'fighter/source/music_output.h'):
        verify(path, sha256((ROOT/path).read_bytes()))
    state['fight_scene_results'] = dict(results, integrated_into_fighter_preview=True, mutation_evidence=MUTATIONS)
    current = state['current_result_digest_count'] + 6         # set by audit_hud
    state['checkpoint_digest_preservation'] = dict(previous_runtime_checkpoint=PREVIOUS,
        previous_checkpoint_results=len(prior['result_sha256']), preserved_checkpoint_results=len(prior['result_sha256']), current_results=current)
    state.update(runtime_checkpoint='fight-scene-247', previous_runtime_checkpoint=PREVIOUS, current_result_digest_count=current,
        checkpoint_light_steps=state['checkpoint_light_steps'] + ['fight-sound', 'fight-scene'], light_steps_since_checkpoint=[],
        fighter_preview_current_sha256=manifest['artifacts']['build/fighter-preview/sf2-fighter-preview.3dsx'])
    state['fighter_preview_gui_status'] = ('passed Old/New x depth 0/100 for matching binary; original location with the camera and the shake of a hit, '
                                           'sounds of Actions, music, the HUD, whole fights against Tactic Beginner')
    state['next_action'] = ('Results screen 4a40cab4; then the style bar 4a4025ec, beams of light (SimpleEffect) and particles of the location, sparks of a hit '
                            '4a3f0e18, table tactics 4a449898, PERK_BEGINNER in a hit, CreatePlayer 4a49a410, weapon loss 4a49aff0. '
                            f'Preserve all {current} current digests.')
