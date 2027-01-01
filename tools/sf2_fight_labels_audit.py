"""Checkpoint evidence for the bounded label-rendering increment."""
import json
from sf2_recovery import ROOT, sha256

def audit_labels(destination, manifest, state, verify):
    prior=json.loads((destination/'history/fight-ai-220/snapshot-manifest.json').read_text())
    for name,digest in prior['result_sha256'].items():
        if json.loads((destination/name).read_text())['result_sha256']!=digest:
            raise RuntimeError('Fight labels changed a previous result digest: '+name)
    names=('fight-labels-validation.json','fight-labels-hardfp-validation.json','fighter-preview-fight-labels-validation.json')
    labels=[json.loads((destination/n).read_text()) for n in names]
    for r,hard,application in zip(labels,(False,True,True),(False,False,True)):
        if (r['status']!='pass' or r['hard_float']!=hard or r['application_elf']!=application or
            r['placement_cases']!=2006 or r['source_pixels']!=249756 or
            r['portable_arm32_layouts']!={'Placement':8} or r['sanitizer_run']!='test_fight_labels: PASS' or
            r['result_sha256']!=labels[0]['result_sha256'] or
            [(p['label'],p['sprite']) for p in r['original_label_prefixes']]!=
            [(2,'round.png'),(5,'fight.png'),(6,'perfect.png'),(7,'great.png'),(9,'timesup.png')]):
            raise RuntimeError('Fight label evidence mismatch')
        verify(r['artifact'],r['artifact_sha256'])
        verify('input/marmalade-1.9.38/ShadowFight2.elf',r['original_sha256'])
    reference='docs/recovery/fight-labels-texture-reference.json'
    ref=json.loads((ROOT/reference).read_text())
    if ref['status']!='pass' or ref['raw_sha256']!=labels[0]['atlas_sha256'] or ref['raw_bytes']!=2097152:
        raise RuntimeError('Fight label SDK texture reference mismatch')
    mutation_path='docs/recovery/fight-labels-mutation.json'
    mutation=json.loads((ROOT/mutation_path).read_text())
    if mutation['status']!='pass' or len(mutation['mutations'])!=2:
        raise RuntimeError('Fight label mutations missing')
    for row in mutation['mutations']:
        if (not row['detected'] or not row['returncode'] or not row['restored_cmp'] or
            row['mutated_sha256']==row['restored_sha256'] or
            row['restored_sha256']!=sha256((ROOT/row['source']).read_bytes())):
            raise RuntimeError('Fight label mutation/restoration mismatch')
    for path in (reference,mutation_path,'docs/recovery/fight-labels-arm-inspection.txt','tools/sf2_fight_labels_audit.py'):
        verify(path,sha256((ROOT/path).read_bytes()))
    state['fight_labels_results']={k:labels[0][k] for k in ('result_sha256','original_label_prefixes',
        'placement_cases','source_pixels','atlas_sha256','portable_arm32_layouts','limitations')}
    state['fight_labels_results'].update(integrated_into_fighter_preview=True,full_hud=False,
        mutation_evidence=mutation_path,texture_reference=reference)
    state['preserved_fight_ai_result_sha256']=dict(status='pass',preserved_results=214,current_results=217)
    state['checkpoint_digest_preservation']=dict(previous_runtime_checkpoint='fight-ai-220',
        previous_checkpoint_results=214,preserved_checkpoint_results=214,current_results=217)
    state.update(runtime_checkpoint='fight-labels-223',previous_runtime_checkpoint='fight-ai-220',
        current_result_digest_count=217,checkpoint_light_steps=['fight-labels'],light_steps_since_checkpoint=[],
        fighter_preview_current_sha256=manifest['artifacts']['build/fighter-preview/sf2-fighter-preview.3dsx'])
    state['fighter_preview_gui_status']='passed Old/New x depth 0/100 for matching binary; five original label sprites and round digits, whole fights against Tactic Beginner'
    state['next_action']='Continue the original HUD: health bars (4a3fd1a8/4a3fd534, 4a3fd520/4a3fd8a8 with constructor 4a3fd8bc and update 4a3fddf0), timer font sakkalShadowNumbers and layout, round marks 4a401e64, combo and critical messages. Five round label sprites and Carter One round digits are integrated; full font loading/measurement and precise screen/font layout still need their own original proof. Then sound mixer 4a2302e8, fight camera, HitEffect 4a3f0e00 and results 4a40cab4. Preserve all 217 current digests. Measure Fight max on the user console.'
