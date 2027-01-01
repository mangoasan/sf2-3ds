#ifndef SF2_FIGHT_CHILD_H
#define SF2_FIGHT_CHILD_H

#include "sf2/fight_session.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38: children of a fighter, models that an Action CreatePlayer makes
 * in a fight (docs/FIGHT_CHILDREN.md): a thrown shuriken, a bomb.
 *
 *   0x4a45281c -> 0x4a49a410(parent, items +0x1c, Name +0x28)
 *     0x4a4989a0  ModelInfo of the items: no attributes, health 0, no AI, no
 *                 controls, the place (-100, -100, -100)
 *     0x4a4a0f98  class 0x4a8d16d0: 0x4a4a0f00 answers "I am a weapon"
 *     0x4a49b61c  parent +0x620, enemy of the parent, round stage; Moves and
 *                 Triggers by its own items (0x4a49b538)
 *     0x4a49a1c4  enemy and parent of the ModelAnimation; impulse +0x764 and
 *                 rating +0x6ac of the parent; the end of the list +0x274
 *     event 6     Fight 0x4a40dec0: list of the newborn +0x240, ring without
 *                 margins; MoveManager 0x4a4869f8: registered at once, Birth
 *   0x4a4165f4  a newborn is updated behind the fighters and joins +0x234
 *   0x4a4a1138  its first Move: the enemy's brain may decide at once
 *               (0x4a495f14), and the pose is moved twice in this frame
 *   0x4a40d458  Delete: into the list +0x24c, emptied at the end of a frame
 *               (0x4a40b43c) and before the next round (0x4a40c948)
 *
 * A hit of a child is the hit of 0x4a499d68 with the child as the striker:
 * damage and the critical chance are those of the target's enemy, the parent.
 *
 * The slots, Moves and buffers of every child are made once, before the fight;
 * nothing is allocated in a frame. A fight without children tests one pointer. */

/* How many throws of one spec can be in the air at once. A missile lives at most
 * about 110 frames (42 in the hand, 60 over the widest arena), and the second
 * throw behind it begins at least 160 frames later, so a third never meets it.
 * A throw makes as many children as one Move of the fighter has CreatePlayer
 * for the item: one, or three needles. */
#define SF2_FIGHT_CHILD_SLOTS 2u
/* Mines of one fighter (SubType "Mine") that can lie on the ground. The original has no limit, but it puts one down every 300 (a boss) or 480
 * frames, in front of itself; with all places taken the oldest one goes. */
#define SF2_FIGHT_MINES 6u
/* Slots of a whole session. The points of a pack have room for the links of four children of one side, or more when a Move of it
 * makes several at once (tools/sf2_fight_pack.py). Ten of each fighter, as many as that room: six needles, two of a magic and two bombs or
 * storms. The Hermit in his third form has all ten of his, and so may the player with needles, a magic and a time bomb. The Shogun in his last
 * forms has fourteen: four warriors, his second blade, a chakram and a magic; the player with that blade of his twelve. */
#define SF2_FIGHT_CHILDREN 26u
/* Most Moves of a pack that _give accepts (a table on the stack). */
#define SF2_FIGHT_CHILD_MOVES 1024u

/* What one fighter can make. Models are SFM1 bytes of the child's items, the
 * skeleton first; item is how the Action names them: its CopyParentType
 * ("Ranged", "Magic"), else the Name of its weapon. loadout is the number of
 * the items in the pack. Everything is borrowed until _destroy. */
typedef struct {
    const void *model;
    size_t model_size;
    const Sf2ModelSpriteAdapter *sprites;   /* may be NULL */
    Sf2MoveText item;
    uint32_t loadout;
    uint32_t fighter;                       /* 0 or 1: the parent */
} Sf2FightChildSpec;

typedef struct Sf2FightChild Sf2FightChild;

/* Bytes of the block for _give; 0 without specs. The session is built with
 * rounds (_build_rounds or _build_ai). */
Sf2AnimResult sf2_fight_children_size(const Sf2FightSession *session, const Sf2FightChildSpec *specs, uint32_t count, size_t *size);

/* After the build and before the first frame, before or after the Perks.
 * memory: 8-byte aligned, kept until _destroy. count 0: OK, nothing changes. */
Sf2AnimResult sf2_fight_session_give_children(Sf2FightSession *session, const Sf2FightChildSpec *specs, uint32_t count,
    void *memory, size_t size);

/* A child as the application draws it. runtime is a ModelScene like that of a
 * fighter. shown is 0 until its first Move has started (byte +0x778). */
typedef struct {
    const Sf2ModelRuntime *runtime;
    const Sf2FightModel *model;
    uint32_t fighter;                       /* its parent */
    uint32_t spec;                          /* number in specs of _give */
    uint32_t serial;                        /* 1, 2, ..: a new one for every child of the fight */
    uint32_t shown;
} Sf2FightChildView;

/* Children that are alive now, oldest first. Returns how many were written. */
uint32_t sf2_fight_session_children(const Sf2FightSession *session, Sf2FightChildView *out, uint32_t capacity);

/* ---- for the modules of the fight ---- */
typedef struct Sf2FightChildren Sf2FightChildren;

uint32_t sf2_fight_is_child(const Sf2FightModel *model);
/* The fighter at the end of the chain +0x620: its number, 0 or 1. */
uint32_t sf2_fight_root(const Sf2Fight *fight, const Sf2FightModel *model);
/* Sf2FightHits.models of a fighter, the child's own otherwise. */
Sf2FightHitModel *sf2_fight_child_hurt(Sf2FightModel *child);
Sf2FightHitModel *sf2_fight_hit_model_of(const Sf2Fight *fight, const Sf2FightHits *hits, uint32_t model);

/* 0x4a49a410. UNSUPPORTED for an Action without a spec, RANGE without a free slot. */
Sf2AnimResult sf2_fight_child_create(Sf2FightChildren *children, Sf2FightModel *parent, const Sf2MoveUpdateAction *action);
/* The newborn of this frame, one after another; NULL behind the last. _join puts the updated one among the models. */
Sf2FightModel *sf2_fight_child_newborn(Sf2FightChildren *children, uint32_t number);
void sf2_fight_children_join(Sf2FightChildren *children);
/* ModelAnimation +0x44 and +0x48 of a child. */
void sf2_fight_child_views(Sf2FightModel *child, Sf2AnimActorView **parent, Sf2AnimActorView **enemy);
/* The node of the parent an edge of the child hangs on (SF2_SCENE_OUTSIDE), as it is now: a copy behind the nodes of the child. The original reads
 * the node itself; its write back, when the parent lies as a ragdoll, is not made. */
void sf2_fight_child_link(Sf2FightModel *child);
/* 1 once: the child is about to start its first Move. */
uint32_t sf2_fight_child_starts(Sf2FightModel *child);
/* 0x4a40b43c; everybody: 0x4a40c948. */
void sf2_fight_children_sweep(Sf2FightChildren *children, uint32_t everybody);
void sf2_fight_children_destroy(Sf2FightChildren *children);
/* 0x4a441e1c: the longest ModelAnimation +0x8c among the children of a fighter. */
int32_t sf2_fight_children_frame(const Sf2FightChildren *children, const Sf2FightModel *parent);
/* Child k of the vector +0x274 of a fighter, NULL behind the last. */
const Sf2FightModel *sf2_fight_child_of(const Sf2FightChildren *children, uint32_t fighter, uint32_t k);
Sf2MoveUpdateResult *sf2_fight_children_results(Sf2FightChildren *children);

#ifdef __cplusplus
}
#endif

#endif
