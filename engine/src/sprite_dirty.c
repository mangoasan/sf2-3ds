#include "sf2/sprite_dirty.h"
#include <stddef.h>

_Static_assert(offsetof(Sf2SpriteDirtyNode,state)==0, "Node state");
#if UINTPTR_MAX == UINT32_MAX
_Static_assert(sizeof(Sf2SpriteDirtyNode)==20, "Dirty node ARM32");
_Static_assert(offsetof(Sf2SpriteDirtyNode,children)==8, "Node children");
_Static_assert(offsetof(Sf2SpriteDirtyNode,child_count)==12, "Node count");
_Static_assert(offsetof(Sf2SpriteDirtyNode,has_children)==16, "Node flag");
_Static_assert(offsetof(Sf2SpriteDirtyNode,kind)==17, "Node class");
#endif

/* C-only preflight guards. Stable acyclic inputs are a caller precondition;
 * validation follows only children that the original would actually visit. */
static Sf2AnimResult validate(const Sf2SpriteDirtyNode *n) {
    if (!n || n->kind<SF2_DIRTY_SPRITE || n->kind>SF2_DIRTY_PICTURE)
        return SF2_ANIM_ARGUMENT;
    if (!n->has_children) return SF2_ANIM_OK;
    if (n->child_count && !n->children) return SF2_ANIM_ARGUMENT;
    for (uint32_t i=0;i<n->child_count;++i) {
        const Sf2SpriteDirtyNode *c=n->children[i];
        if (!c) break;
        if (c->kind>SF2_DIRTY_PICTURE) return SF2_ANIM_ARGUMENT;
        if (c->kind!=SF2_DIRTY_NODE) {
            Sf2AnimResult r=validate(c);
            if (r) return r;
        }
    }
    return SF2_ANIM_OK;
}

static void recursive(Sf2SpriteDirtyNode *n, uint8_t value) {
    volatile Sf2SceneVisibilitySprite *s=&n->state;
    s->recursive_dirty=value;
    s->dirty=value;
    if (!n->has_children) return;
    for (uint32_t i=0;i<n->child_count;++i) {
        Sf2SpriteDirtyNode *c=n->children[i];
        if (!c) break;
        if (c->kind!=SF2_DIRTY_NODE) recursive(c,1);
    }
}

Sf2AnimResult sf2_sprite_dirty_recursive(Sf2SpriteDirtyNode *root, uint8_t value) {
    Sf2AnimResult r=validate(root);
    if (r) return r;
    recursive(root,value);
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_scene_visibility_children_step(Sf2SceneVisibility *scene,
    Sf2SpriteDirtyNode *arrow) {
    if (!scene) return SF2_ANIM_ARGUMENT;
    if (!scene->pending) return SF2_ANIM_OK;
    if (scene->model_count && !scene->models) return SF2_ANIM_ARGUMENT;
    uint32_t ready=1;
    for (uint32_t i=0;i<scene->model_count;++i) {
        uint32_t frame;
        Sf2AnimResult r=sf2_scene_visibility_frame(scene->models[i],&frame);
        if (r) return r;
        if (frame==UINT32_MAX) ready=0;
    }
    if (!ready) return SF2_ANIM_OK;
    if (!scene->view || !arrow || scene->view->arrow!=&arrow->state ||
        arrow->kind!=SF2_DIRTY_PICTURE) return SF2_ANIM_ARGUMENT;
    if (arrow->state.batch_node && !arrow->state.recursive_dirty && arrow->has_children) {
        Sf2AnimResult r=validate(arrow);
        if (r) return r;
    }
    ((volatile Sf2SceneVisibilityView *)scene->view)->visible=1;
    volatile Sf2SceneVisibilitySprite *s=&arrow->state;
    s->visible=1;
    if (s->batch_node && !s->recursive_dirty) {
        s->recursive_dirty=1;
        s->dirty=1;
        if (arrow->has_children) recursive(arrow,1);
    }
    ((volatile Sf2SceneVisibility *)scene)->pending=0;
    return SF2_ANIM_OK;
}
