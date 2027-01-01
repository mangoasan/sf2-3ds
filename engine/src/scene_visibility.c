#include "sf2/scene_visibility.h"
#include <stddef.h>
#include <stdint.h>

_Static_assert(sizeof(Sf2SceneVisibilityPose)==8, "Pose layout");
_Static_assert(offsetof(Sf2SceneVisibilityPose,active)==4, "Pose active");
_Static_assert(sizeof(Sf2SceneVisibilityMove)==1, "Move layout");
_Static_assert(sizeof(Sf2SceneVisibilitySprite)==8, "Sprite layout");
_Static_assert(offsetof(Sf2SceneVisibilitySprite,visible)==4, "Sprite visible");
_Static_assert(offsetof(Sf2SceneVisibilitySprite,recursive_dirty)==5, "Sprite recursive");
_Static_assert(offsetof(Sf2SceneVisibilitySprite,dirty)==6, "Sprite dirty");
#if UINTPTR_MAX == UINT32_MAX
_Static_assert(sizeof(Sf2SceneVisibilityPlayback)==12, "Playback layout");
_Static_assert(offsetof(Sf2SceneVisibilityPlayback,first_frame)==4, "Playback first");
_Static_assert(offsetof(Sf2SceneVisibilityPlayback,working_index)==8, "Playback working");
_Static_assert(sizeof(Sf2SceneVisibilityModel)==8, "Model layout");
_Static_assert(offsetof(Sf2SceneVisibilityModel,playback)==4, "Model playback");
_Static_assert(sizeof(Sf2SceneVisibilityView)==8, "View layout");
_Static_assert(offsetof(Sf2SceneVisibilityView,visible)==4, "View visible");
_Static_assert(sizeof(Sf2SceneVisibility)==16, "Scene layout");
_Static_assert(offsetof(Sf2SceneVisibility,model_count)==4, "Model count");
_Static_assert(offsetof(Sf2SceneVisibility,view)==8, "Scene view");
_Static_assert(offsetof(Sf2SceneVisibility,pending)==12, "Pending offset");
#endif

Sf2AnimResult sf2_scene_visibility_frame(const Sf2SceneVisibilityModel *m,
    uint32_t *frame) {
    if (!m || !frame || !m->pose) return SF2_ANIM_ARGUMENT;
    if (m->pose->active) { *frame=m->pose->frame; return SF2_ANIM_OK; }
    const Sf2SceneVisibilityPlayback *p=m->playback;
    if (!p) return SF2_ANIM_ARGUMENT;
    if (!p->move) *frame=UINT32_MAX;
    else if (p->move->physics) *frame=p->working_index;
    else *frame=p->first_frame+(p->working_index>2u ? p->working_index-2u : 0u);
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_scene_visibility_step(Sf2SceneVisibility *s) {
    if (!s) return SF2_ANIM_ARGUMENT;
    if (!s->pending) return SF2_ANIM_OK;
    if (s->model_count && !s->models) return SF2_ANIM_ARGUMENT;
    uint32_t ready=1;
    for (uint32_t i=0;i<s->model_count;++i) {
        uint32_t frame;
        Sf2AnimResult r=sf2_scene_visibility_frame(s->models[i],&frame);
        if (r) return r;
        if (frame==UINT32_MAX) ready=0;
    }
    if (!ready) return SF2_ANIM_OK;
    if (!s->view || !s->view->arrow) return SF2_ANIM_ARGUMENT;
    volatile Sf2SceneVisibilityView *v=s->view;
    volatile Sf2SceneVisibilitySprite *arrow=v->arrow;
    v->visible=1;
    arrow->visible=1;
    if (arrow->batch_node && !arrow->recursive_dirty) {
        arrow->recursive_dirty=1;
        arrow->dirty=1;
    }
    ((volatile Sf2SceneVisibility *)s)->pending=0;
    return SF2_ANIM_OK;
}
