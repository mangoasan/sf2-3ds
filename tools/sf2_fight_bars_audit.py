"""Checkpoint evidence for the original health bars of the fight (one section)."""
import json
from sf2_recovery import ROOT, sha256

ENTRIES = ['0x4a3fddf0', '0x4a3fd520', '0x4a3fd8a8', '0x4a3fd1a8', '0x4a3fd534', '0x4a157168', '0x4a157740',
           '0x4a1576e4', '0x4a02855c', '0x4a79dd08', '0x4a6d540c', '0x4a6d556c', '0x4a6d557c', '0x4a67e1a4',
           '0x4a6ad284', '0x4a155854']


def audit_bars(destination, manifest, state, verify):
    prior = json.loads((destination/'history/fight-pace-223/snapshot-manifest.json').read_text())
    for name, digest in prior['result_sha256'].items():
        if json.loads((destination/name).read_text())['result_sha256'] != digest:
            raise RuntimeError('Fight bars changed a previous result digest: '+name)
    names = ('fight-bars-validation.json', 'fight-bars-hardfp-validation.json', 'fighter-preview-fight-bars-validation.json')
    bars = [json.loads((destination/n).read_text()) for n in names]
    for r, hard, application in zip(bars, (False, True, True), (False, False, True)):
        if (r['status'] != 'pass' or r['hard_float'] != hard or r['application_elf'] != application or
                r['frames'] != bars[0]['frames'] or r['frames'] < 20000 or r['resets'] < 90 or
                r['transforms'] < 30000 or r['corner_max_difference'] > r['corner_bound'] or
                r['corner_bound'] != 1.0 / 64.0 or r['slope_bits'] != '0x3eeebfe1' or
                r['original_entries'] != ENTRIES or
                r['portable_arm32_layouts'] != {'Sf2FightBarChild': 12, 'Sf2FightBar': 76} or
                r['sanitizer_run'] != 'test_fight_bars: PASS' or r['result_sha256'] != bars[0]['result_sha256']):
            raise RuntimeError('Fight bar evidence mismatch')
        verify(r['artifact'], r['artifact_sha256'])
        verify('input/marmalade-1.9.38/ShadowFight2.elf', r['original_sha256'])
    mutation_path = 'docs/recovery/fight-bars-mutation.json'
    mutation = json.loads((ROOT/mutation_path).read_text())
    if mutation['status'] != 'pass' or len(mutation['mutations']) != 2:
        raise RuntimeError('Fight bar mutations missing')
    for row in mutation['mutations']:
        if (not row['detected'] or not row['returncode'] or not row['restored_cmp'] or
                row['mutated_sha256'] == row['restored_sha256'] or
                row['restored_sha256'] != sha256((ROOT/row['source']).read_bytes())):
            raise RuntimeError('Fight bar mutation/restoration mismatch')
    labels = json.loads((destination/'fight-labels-validation.json').read_text())
    if labels['atlas_sha256'] != json.loads((ROOT/'docs/recovery/fight-labels-texture-reference.json').read_text())['raw_sha256']:
        raise RuntimeError('The label atlas changed')
    for path in (mutation_path, 'docs/recovery/fight-bars-arm-inspection.txt', 'tools/sf2_fight_bars_audit.py',
                 'tools/sf2_fight_bars_assets.py', 'fighter/source/hud_bars.h'):
        verify(path, sha256((ROOT/path).read_bytes()))
    state['fight_bars_results'] = {k: bars[0][k] for k in (
        'result_sha256', 'sequences', 'frames', 'resets', 'changed_frames', 'frozen_frames', 'slow_frames', 'transforms',
        'corner_bound', 'corner_max_difference', 'slope_bits', 'original_entries', 'portable_arm32_layouts', 'limitations')}
    state['fight_bars_results'].update(integrated_into_fighter_preview=True, full_hud=False, sections=1,
                                       mutation_evidence=mutation_path)
    state['checkpoint_digest_preservation'] = dict(previous_runtime_checkpoint='fight-pace-223',
        previous_checkpoint_results=217, preserved_checkpoint_results=217, current_results=220)
    state.update(runtime_checkpoint='fight-bars-226', previous_runtime_checkpoint='fight-pace-223',
        current_result_digest_count=220, checkpoint_light_steps=['fight-bars'], light_steps_since_checkpoint=[],
        fighter_preview_current_sha256=manifest['artifacts']['build/fighter-preview/sf2-fighter-preview.3dsx'])
    state['fighter_preview_gui_status'] = ('passed Old/New x depth 0/100 for matching binary; original health bars with the damage '
                                           'trail, five original label sprites, whole fights against Tactic Beginner')
    state['next_action'] = ('Continue the original HUD: timer font sakkalShadowNumbers and its layout, round marks 4a40193c/4a401e64, '
                            'combo and critical messages, then the HUD panel 0x4a4011a8 and its place on the screen; then sound mixer '
                            '4a2302e8, fight camera, HitEffect 4a3f0e00 and results 4a40cab4. Bars of several sections (raid) remain open. '
                            'Preserve all 220 current digests.')
