#include "sf2/sprite_dirty.h"
#include <assert.h>
#include <string.h>
#include <stdio.h>

int main(void) {
    Sf2SpriteDirtyNode leaf={.state={1,19,77,88,0xa5},.kind=SF2_DIRTY_SPRITE};
    Sf2SpriteDirtyNode skipped={.kind=SF2_DIRTY_NODE,.has_children=255,
        .children=(Sf2SpriteDirtyNode *const *)(uintptr_t)1,.child_count=UINT32_MAX};
    Sf2SpriteDirtyNode *children[]={&skipped,&leaf,&leaf,NULL,(Sf2SpriteDirtyNode *)(uintptr_t)1};
    Sf2SpriteDirtyNode root={.state={1,13,0,91,0xa5},.kind=SF2_DIRTY_PICTURE,
        .children=children,.child_count=5,.has_children=255};
    Sf2SceneVisibilityView view={.arrow=&root.state,.visible=17};
    Sf2SceneVisibility scene={.view=&view,.pending=255};
    assert(sf2_scene_visibility_children_step(&scene,&root)==SF2_ANIM_OK);
    assert(scene.pending==0 && view.visible==1 && root.state.visible==1);
    assert(root.state.recursive_dirty==1 && root.state.dirty==1);
    assert(leaf.state.visible==19 && leaf.state.recursive_dirty==1 && leaf.state.dirty==1);
    assert(skipped.state.dirty==0 && root.state.reserved==0xa5);
    /* Root raw low byte is independent of descendants; no batch/dirty gate. */
    assert(sf2_sprite_dirty_recursive(&root,0)==SF2_ANIM_OK);
    assert(root.state.recursive_dirty==0 && root.state.dirty==0);
    assert(leaf.state.recursive_dirty==1 && leaf.state.dirty==1);
    assert(sf2_sprite_dirty_recursive(&root,255)==SF2_ANIM_OK);
    assert(root.state.recursive_dirty==255 && root.state.dirty==255);
    /* Closed visibility gates never touch irrelevant child storage. */
    root.children=(Sf2SpriteDirtyNode *const *)(uintptr_t)1;root.child_count=UINT32_MAX;
    scene.pending=1;
    assert(sf2_scene_visibility_children_step(&scene,&root)==SF2_ANIM_OK);
    root.has_children=0;
    assert(sf2_sprite_dirty_recursive(&root,3)==SF2_ANIM_OK);
    root.has_children=1;root.children=children;root.child_count=5;
    /* A blocked model still allows absent view/tree; no early model exit. */
    Sf2SceneVisibilityPose pose={UINT32_MAX,1,{0,0,0}};
    Sf2SceneVisibilityModel model={&pose,NULL};
    const Sf2SceneVisibilityModel *models[]={&model};
    Sf2SceneVisibility blocked={models,1,NULL,1,{0,0,0}};
    assert(sf2_scene_visibility_children_step(&blocked,NULL)==SF2_ANIM_OK);
    assert(blocked.pending==1);
    blocked.pending=0;blocked.models=NULL;blocked.model_count=UINT32_MAX;
    assert(sf2_scene_visibility_children_step(&blocked,NULL)==SF2_ANIM_OK);
    /* C-only invalid-view guards preflight the reachable graph before stores. */
    Sf2SpriteDirtyNode invalid={.kind=3};
    children[3]=&invalid;root.state.recursive_dirty=0;scene.pending=1;
    Sf2SpriteDirtyNode oldroot=root,oldleaf=leaf;Sf2SceneVisibility oldscene=scene;
    Sf2SceneVisibilityView oldview=view;
    assert(sf2_sprite_dirty_recursive(&root,1)==SF2_ANIM_ARGUMENT);
    assert(sf2_scene_visibility_children_step(&scene,&root)==SF2_ANIM_ARGUMENT);
    assert(memcmp(&root,&oldroot,sizeof(root))==0 && memcmp(&leaf,&oldleaf,sizeof(leaf))==0);
    assert(memcmp(&scene,&oldscene,sizeof(scene))==0 && memcmp(&view,&oldview,sizeof(view))==0);
    children[3]=NULL;root.children=NULL;
    assert(sf2_sprite_dirty_recursive(&root,1)==SF2_ANIM_ARGUMENT);
    assert(sf2_sprite_dirty_recursive(NULL,1)==SF2_ANIM_ARGUMENT);
    assert(sf2_sprite_dirty_recursive(&skipped,1)==SF2_ANIM_ARGUMENT);
    assert(sf2_scene_visibility_children_step(NULL,NULL)==SF2_ANIM_ARGUMENT);
    scene.view=NULL;assert(sf2_scene_visibility_children_step(&scene,&root)==SF2_ANIM_ARGUMENT);
    scene.view=&view;view.arrow=&leaf.state;
    assert(sf2_scene_visibility_children_step(&scene,&root)==SF2_ANIM_ARGUMENT);
    puts("sprite dirty ASan/UBSan guards and traversal PASS");
    return 0;
}
