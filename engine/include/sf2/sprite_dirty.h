#ifndef SF2_SPRITE_DIRTY_H
#define SF2_SPRITE_DIRTY_H
#include "sf2/scene_visibility.h"

/* Closed class fixture: real CCNode, CCSprite and Picture, with their original
 * inherited dirty methods. This is a live class/tree projection, not C++ RTTI
 * or an extensible virtual dispatch implementation. Original layouts differ. */
enum { SF2_DIRTY_NODE=0, SF2_DIRTY_SPRITE=1, SF2_DIRTY_PICTURE=2 };
typedef struct Sf2SpriteDirtyNode Sf2SpriteDirtyNode;
struct Sf2SpriteDirtyNode {
    Sf2SceneVisibilitySprite state;
    Sf2SpriteDirtyNode *const *children;
    uint32_t child_count;
    uint8_t has_children, kind, reserved[2];
};

/* 4a103658: unconditional root recursive/dirty stores (raw low byte), then
 * depth-first traversal of sprite children with value=1. First NULL terminates
 * each child list; non-sprite CCNode is skipped without visiting its children.
 * Stable acyclic borrowed DAGs and repeated pointers are supported. No heap,
 * ownership transfer, constructors, container mutation or rendering. Caller
 * keeps nodes/lists alive and does not overlap them with unrelated inputs. */
Sf2AnimResult sf2_sprite_dirty_recursive(Sf2SpriteDirtyNode *root, uint8_t value);

/* Separate bounded 4a3f0938 entry phase, same terminal boundaries as the older
 * arrow+112=0 fixture. Arrow must point at the state of this Picture node.
 * The old Scene/View/Sprite and all other layouts remain unchanged. */
Sf2AnimResult sf2_scene_visibility_children_step(Sf2SceneVisibility *scene,
    Sf2SpriteDirtyNode *arrow);
#endif
