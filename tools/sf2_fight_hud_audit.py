"""Checkpoint evidence for the HUD group: health bars in place, timer, round marks, panel, hit messages, names."""
import json

from sf2_recovery import ROOT, sha256

LAYOUTS = {
    'timer': {'Sf2FontGlyph': 20, 'Sf2FontSprite': 12, 'Sf2FontLine': 156, 'Sf2FightTimerPlace': 16},
    'marks': {'Sf2FightMark': 16, 'Sf2FightMarks': 132},
    'panel': {'Sf2FightPlace': 16},
    'messages': {'Sf2FightMessage': 36, 'Sf2FightMessages': 912, 'Sf2FightMessagePlace': 16},
    'names': {'Sf2FightNameFont': 16, 'Sf2FightNamePlace': 12},
}
NEEDED = {'timer': ('0x4a406ad4', '0x4a406854', '0x4a4061dc', '0x4a1845fc', '0x4a17e18c', '0x4a17d38c'),
          'marks': ('0x4a406ad4', '0x4a40193c', '0x4a3fe654', '0x4a401e64'),
          'panel': ('0x4a406ad4', '0x4a40309c', '0x4a4011a8', '0x4a3fd8bc', '0x4a400e04'),
          'messages': ('0x4a406ad4', '0x4a3fbe30', '0x4a405e18', '0x4a3f8c28', '0x4a3f8650', '0x4a3f8a60'),
          'names': ('0x4a406ad4', '0x4a401b00', '0x4a1843fc', '0x4a1842a4', '0x4a17e18c')}
LEAST = {'timer': dict(frames=7000, texts=400, glyphs=1000), 'marks': dict(screens=27, updates=290, marks=3000),
         'panel': dict(screens=3, host_arm_places=4000), 'messages': dict(sequences=14, frames=4000, messages=17000, digits=500),
         'names': dict(names=100, glyphs=600, squeezed=4)}
MUTATIONS = 'docs/recovery/fight-hud-mutation.json'


def audit_hud(destination, manifest, state, verify):
    results = {}
    for element, layouts in LAYOUTS.items():
        rows = [json.loads((destination/n).read_text()) for n in (
            f'fight-{element}-validation.json', f'fight-{element}-hardfp-validation.json', f'fighter-preview-fight-{element}-validation.json')]
        for r, hard, application in zip(rows, (False, True, True), (False, False, True)):
            if (r['status'] != 'pass' or r['hard_float'] != hard or r['application_elf'] != application or
                    r['portable_arm32_layouts'] != layouts or any(e not in r['original_entries'] for e in NEEDED[element]) or
                    any(r[k] < v for k, v in LEAST[element].items()) or r['place_max_difference'] > r.get('place_bound', 0.0) or
                    r.get('place_bound', 0.0) > 1.0 / 4096.0 or r['sanitizer_run'] != f'test_fight_{element}: PASS' or
                    r['result_sha256'] != rows[0]['result_sha256']):
                raise RuntimeError(f'Fight {element} evidence mismatch')
            verify(r['artifact'], r['artifact_sha256'])
            verify('input/marmalade-1.9.38/ShadowFight2.elf', r['original_sha256'])
        results[element] = {k: v for k, v in rows[0].items() if k not in (
            'status', 'hard_float', 'application_elf', 'original_sha256', 'artifact', 'artifact_sha256', 'implementation_sha256')}
    mutation = json.loads((ROOT/MUTATIONS).read_text())
    if mutation['status'] != 'pass' or len(mutation['mutations']) != 10:
        raise RuntimeError('HUD mutations missing')
    for row in mutation['mutations']:
        if (not row['detected'] or not row['returncode'] or not row['restored_cmp'] or
                row['mutated_sha256'] == row['restored_sha256'] or
                row['restored_sha256'] != sha256((ROOT/row['source']).read_bytes())):
            raise RuntimeError('HUD mutation/restoration mismatch')
    for path in (MUTATIONS, 'tools/sf2_fight_hud_audit.py', 'tools/sf2_fight_hud_assets.py', 'fighter/source/hud_texture.h',
                 'fighter/source/hud_timer.h', 'fighter/source/hud_marks.h', 'fighter/source/hud_faces.h', 'fighter/source/hud_messages.h', 'fighter/source/hud_names.h'):
        verify(path, sha256((ROOT/path).read_bytes()))
    state['fight_hud_results'] = dict(results, integrated_into_fighter_preview=True, full_hud=False, mutation_evidence=MUTATIONS)
    state['checkpoint_digest_preservation'] = dict(previous_runtime_checkpoint='fight-pace-223',
        previous_checkpoint_results=217, preserved_checkpoint_results=217, current_results=235)
    state.update(runtime_checkpoint='fight-hud-241', previous_runtime_checkpoint='fight-pace-223',
        current_result_digest_count=235, checkpoint_light_steps=['fight-bars', 'fight-hud', 'fight-messages', 'fight-names'], light_steps_since_checkpoint=[],
        fighter_preview_current_sha256=manifest['artifacts']['build/fighter-preview/sf2-fighter-preview.3dsx'])
    state['fighter_preview_gui_status'] = ('passed Old/New x depth 0/100 for matching binary; original health bars, timer, round marks, '
                                           'portraits, names, hit messages and round labels in their original places, whole fights against Tactic Beginner')
    state['next_action'] = ('Sound mixer 4a2302e8 and the sounds of Actions (step 6 of the queue), then the fight camera, HitEffect 4a3f0e00 and '
                            'the results screen 4a40cab4. Left of the HUD: the style bar 4a4012f4/4a4025ec/4a401fe8 (needs the style weight of '
                            'Moves +0xa0), hot_ground, the "x2" counter. Preserve all 235 current digests.')
