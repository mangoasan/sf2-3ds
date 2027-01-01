"""Checkpoint evidence for the loop pacing of the fighter build (application only)."""
import json
from sf2_recovery import ROOT, sha256

PROFILES = ('old-depth0', 'old-depth100', 'new-depth0', 'new-depth100')


def audit_pace(destination, manifest, state, verify):
    prior = json.loads((destination/'history/fight-labels-223/snapshot-manifest.json').read_text())
    for name, digest in prior['result_sha256'].items():
        if json.loads((destination/name).read_text())['result_sha256'] != digest:
            raise RuntimeError('Fight pacing changed a previous result digest: '+name)
    evidence_path = 'docs/recovery/fight-pace-emulator.json'
    evidence = json.loads((ROOT/evidence_path).read_text())
    fixed, before = evidence['fixed'], evidence['before']
    current = manifest['artifacts']['build/fighter-preview/sf2-fighter-preview.3dsx']
    # A later runtime step (fight-bars) changes the binary; its pace is then checked by the four GUI reports below.
    if fixed['binary_sha256'] != current and 'fight-bars-validation.json' not in manifest['reports']:
        raise RuntimeError('Pacing was not measured on the checked binary')
    # The tool as it was when it measured; since then it only mutes the host output.
    if sha256((destination/'history/fight-pace-223/snapshot/tools/measure-fighter-pace.py').read_bytes()) != fixed['tool_sha256']:
        raise RuntimeError('The tool that measured the pace is missing')
    verify('tools/measure-fighter-pace.py', sha256((ROOT/'tools/measure-fighter-pace.py').read_bytes()))
    verify('docs/recovery/fight-pace-baseline.diff', evidence['baseline_diff_sha256'])
    for runs, name in ((fixed['runs'], 'fixed'), (before['runs'], 'before')):
        if [(r['model'], r['slider_percent']) for r in runs] != [('old', 0), ('old', 100), ('new', 0), ('new', 100)]:
            raise RuntimeError('Pacing profiles missing: '+name)
    for r in fixed['runs']:
        if r['loops_per_wall_second'] < 58 or r['median']['loops_per_second'] < 59 or r['median']['cmdbuf_usage'] > .05:
            raise RuntimeError(f'The fixed loop is slow: {r}')
    if not any(r['loops_per_wall_second'] < 40 for r in before['runs']):
        raise RuntimeError('The measured slow loop of the earlier drawing is missing')
    for profile in PROFILES:
        r = json.loads((destination/('fighter-'+profile+'.json')).read_text())
        pace = r['pace']
        if (pace['standing']['loops_per_wall_second'] < 56 or pace['opponent']['loops_per_wall_second'] < 56 or
                not r.get('short') and pace['random_keys']['loops_per_wall_second'] < 56):
            raise RuntimeError('GUI pacing evidence mismatch: '+profile)
    for path in (evidence_path, 'tools/sf2_fight_pace_audit.py'):
        verify(path, sha256((ROOT/path).read_bytes()))
    state['fight_pace_results'] = dict(
        cause='citro2d ends a GPU draw and binds its procedural texture and table again at every change between a line and a circle '
              '(capsules alternated line, circle, circle) and at every change of system font sheet (debug text parsed every frame)',
        fix='per fighter: capsule lines and triangles, then capsule circles (same opaque colour, same pixels); text glyphs sorted by sheet; '
            'constant text read once, bottom screen lines read again 15 times a second',
        game_updates_per_loop=1, move_frames_changed=False,
        emulator_before={f"{r['model']}-{r['slider_percent']}": round(r['loops_per_wall_second'], 1) for r in before['runs']},
        emulator_fixed={f"{r['model']}-{r['slider_percent']}": round(r['loops_per_wall_second'], 1) for r in fixed['runs']},
        evidence=evidence_path, console_measured=False, measured_binary_sha256=fixed['binary_sha256'])
    state['checkpoint_digest_preservation'] = dict(previous_runtime_checkpoint='fight-labels-223',
        previous_checkpoint_results=217, preserved_checkpoint_results=217, current_results=217)
    state.update(runtime_checkpoint='fight-pace-223', previous_runtime_checkpoint='fight-labels-223',
        current_result_digest_count=217, checkpoint_light_steps=['fight-pace'], light_steps_since_checkpoint=[],
        fighter_preview_current_sha256=manifest['artifacts']['build/fighter-preview/sf2-fighter-preview.3dsx'])
    state['fighter_preview_gui_status'] = ('passed Old/New x depth 0/100 for matching binary; loop at the screen rate '
                                           '(one fight update per vertical blank) in emulation; five original label sprites, whole fights against Tactic Beginner')
    state['next_action'] = ('Ask the user to run the new build on the console and report the pacing line (loops per second, frame max, draw, wait) '
                            'with 3D off and on. Then continue the original HUD: health bars (4a3fd1a8/4a3fd534, 4a3fd520/4a3fd8a8 with constructor '
                            '4a3fd8bc and update 4a3fddf0), timer font sakkalShadowNumbers and layout, round marks 4a401e64, combo and critical messages; '
                            'then sound mixer 4a2302e8, fight camera, HitEffect 4a3f0e00 and results 4a40cab4. Preserve all 217 current digests.')
