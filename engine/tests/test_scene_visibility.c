#include "sf2/scene_visibility.h"
#include <assert.h>
#include <string.h>
int main(void) {
    Sf2SceneVisibilityPose pose={UINT32_MAX,0,{0}};
    Sf2SceneVisibilityMove move={0};
    Sf2SceneVisibilityPlayback playback={&move,UINT32_MAX,3};
    Sf2SceneVisibilityModel model={&pose,&playback};
    const Sf2SceneVisibilityModel *models[]={&model,&model};
    Sf2SceneVisibilitySprite sprite={1,255,0,255,0xa5};
    Sf2SceneVisibilityView view={&sprite,255,{1,2,3}};
    Sf2SceneVisibility scene={models,2,&view,255,{1,2,3}};
    uint32_t frame=123;
    assert(sf2_scene_visibility_frame(&model,&frame)==0 && frame==0);
    assert(sf2_scene_visibility_step(&scene)==0 && !scene.pending);
    assert(view.visible==1 && sprite.visible==1 && sprite.dirty==1 && sprite.recursive_dirty==1);
    pose.active=255; scene.pending=2;
    assert(sf2_scene_visibility_step(&scene)==0 && scene.pending==2);
    models[1]=NULL;
    Sf2SceneVisibilitySprite old_sprite=sprite;
    Sf2SceneVisibilityView old_view=view;
    Sf2SceneVisibility old_scene=scene;
    assert(sf2_scene_visibility_step(&scene)==SF2_ANIM_ARGUMENT && scene.pending==2);
    assert(!memcmp(&old_sprite,&sprite,sizeof sprite) && !memcmp(&old_view,&view,sizeof view));
    assert(!memcmp(&old_scene,&scene,sizeof scene));
    models[1]=&model;scene.view=NULL;
    assert(sf2_scene_visibility_step(&scene)==0 && scene.pending==2);
    scene.pending=0;scene.models=NULL;scene.view=NULL;
    assert(sf2_scene_visibility_step(&scene)==0);
    scene.pending=1;scene.model_count=0;
    assert(sf2_scene_visibility_step(&scene)==SF2_ANIM_ARGUMENT);
    scene.view=&view;view.arrow=NULL;
    assert(sf2_scene_visibility_step(&scene)==SF2_ANIM_ARGUMENT);
    assert(sf2_scene_visibility_step(NULL)==SF2_ANIM_ARGUMENT);
    assert(sf2_scene_visibility_frame(NULL,&frame)==SF2_ANIM_ARGUMENT);
    pose.active=0; model.playback=NULL;
    assert(sf2_scene_visibility_frame(&model,&frame)==SF2_ANIM_ARGUMENT);
    assert(sf2_scene_visibility_frame(&model,NULL)==SF2_ANIM_ARGUMENT);
    model.pose=NULL;
    assert(sf2_scene_visibility_frame(&model,&frame)==SF2_ANIM_ARGUMENT);
    model.pose=&pose;pose.active=1;pose.frame=123;
    assert(sf2_scene_visibility_frame(&model,&frame)==0 && frame==123);
    pose.active=0;model.playback=&playback;playback.move=NULL;
    assert(sf2_scene_visibility_frame(&model,&frame)==0 && frame==UINT32_MAX);
    return 0;
}
