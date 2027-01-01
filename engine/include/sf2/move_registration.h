#ifndef SF2_MOVE_REGISTRATION_H
#define SF2_MOVE_REGISTRATION_H

#include "sf2/move_manager_update.h"
#include "sf2/scene.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 Move/Trigger sets of a ModelObject and its registration in the
 * MoveManager.
 *
 *   0x4a49ac08(model, items, perks, enemy_perks)          sf2_move_set_reload
 *     model+0x6d8 = model+0x6d4;                          list cleared
 *     0x4a44b4d4(model+0x6d4, items, 0, info+0x6c, info+0x2c, perks, enemy_perks);
 *       for (m : all Moves 0x4a902ff0)
 *         if (0x4a46a5c4(m, ctx, &MoveInfo+0x34, 0)       every Lock, vtable+8
 *             && !0x4a46bda8(m, info+0x6c)) append m;     Move names +0xa8
 *     0x4a495be8(model+8);                                buckets cleared,
 *                                                         +0x90 is NOT
 *     0x4a49a8c4(model+8, model+0x6d4);                   Move buckets
 *     0x4a4948f8(model);                                  Align node indices
 *     model+0x20d = 1; info+0x10b = 1;
 *     if (Fight) 0x4a408db0(Fight, model);                point caches: 0x4a49505c
 *                                                         over Fight +0x234, +0x240
 *
 *   0x4a44acec(model+0x6e0, items, 0, info+0x2c, perks, enemy_perks)
 *     the same over the Triggers 0x4a903014 (Trigger vtable+0x14 0x4a4801b0,
 *     Locks *(trigger+4)+0x1c); clears its list first, has no exclusions
 *   0x4a49a5e8(model+0xb0, model+0x6e0)                   Trigger buckets
 *
 *   0x4a485848(manager, model)                            sf2_move_manager_register
 *     return if model is already in manager+0x24; append it;
 *     subscribe manager to channels 2, 3, 0, 1, 4, 6, 10, 11 of the model;
 *     0x4a49505c(model, &models);                         point caches
 *
 * The 0x4a48281c point caches of Distance/Direction/Align/Effect behind
 * 0x4a49505c and 0x4a408db0 are a separate step: move_points.h. The flag
 * points_unbound is set by a reload until they are bound again. Texture and sound preloading
 * of 0x4a496330/0x4a4963a0 and the item/perk enumeration 0x4a6d6adc are not
 * included; items and perks are borrowed inputs. */

enum {
    SF2_MOVE_LOCK_ITEM = 0,     /* vtable 0x4a8d0f40, 0x4a45b974 */
    SF2_MOVE_LOCK_SCREEN = 1,   /* vtable 0x4a8d11a8, 0x4a463fb8 */
    SF2_MOVE_LOCK_PERK = 2,     /* vtable 0x4a8d1090, 0x4a462968 */
    SF2_MOVE_LOCK_OPERATOR = 3  /* vtable 0x4a8d0fb0, 0x4a45cfb4 */
};

typedef struct Sf2MoveLock Sf2MoveLock;

/* One parsed Lock. Item, Screen and Perk all carry Condition kind 0xd in the
 * original, so this uses its own discriminator. ARM32: 40 bytes.
 *   type/sub_type/name  Item +0x14/+0x20/+0x2c (empty = not compared)
 *   name                Perk +0x14
 *   value               Screen id +0x14, Operator type +0x14 (Or 1, else 0)
 *   player              +0x10, read by Perk only
 *   children            Operator +0x18 */
struct Sf2MoveLock {
    const Sf2MoveLock *const *children;
    uint32_t child_count;
    Sf2MoveText type;
    Sf2MoveText sub_type;
    Sf2MoveText name;
    uint32_t value;
    uint8_t kind;
    uint8_t player;
    uint8_t negate;
    uint8_t reserved;
};

/* ItemInfo fields read by Locks. ARM32: 24 bytes. */
typedef struct {
    Sf2MoveText type;       /* +0x70 */
    Sf2MoveText sub_type;   /* +0x7c */
    Sf2MoveText name;       /* +0x4c */
} Sf2MoveLockItem;

/* Perk name lists (+0x60 of each perk). An original NULL entry is skipped
 * and must simply be left out. ARM32: 28 bytes. */
typedef struct {
    const Sf2MoveLockItem *items;   /* ctx+0x4 */
    uint32_t item_count;
    uint32_t screen;                /* ctx+0x68 = info+0x2c */
    Sf2MoveTextList perks;          /* ctx+0xc0 */
    Sf2MoveTextList enemy_perks;    /* ctx+0xc4; NULL and empty are equal */
} Sf2MoveLockContext;

/* Align references of MoveInfo. The indices are -1 after loading. The words
 * live in the shared MoveInfo, so the first model that resolves a pivot
 * decides it for every later model. ARM32: 48 bytes. */
typedef struct {
    Sf2MoveText pivot_name;     /* +0x88 */
    Sf2MoveText position_name;  /* +0x94 */
    uint32_t pivot_object;      /* +0x68, 1 = Nodes */
    uint32_t position_object;   /* +0x6c, 1 = Nodes */
    uint32_t pivot_player;      /* +0xac */
    uint32_t position_player;   /* +0xb0 */
    int32_t pivot;              /* +0x70 */
    int32_t pivot_mirror;       /* +0x74 */
    int32_t position;           /* +0x78 */
    int32_t position_mirror;    /* +0x7c */
} Sf2MoveAlignNodes;

/* Named nodes of one ModelScene (+0x1c) and its mirror pairs (+0x7c).
 * ARM32: 16 bytes. */
typedef struct {
    const Sf2MoveText *names;
    uint32_t node_count;
    const Sf2ScenePair *pairs;
    uint32_t pair_count;
} Sf2MoveNodeScene;

/* Scenes of the model itself, its enemy (+0x1e4) and parent (+0x620).
 * ARM32: 12 bytes. */
typedef struct {
    const Sf2MoveNodeScene *self;
    const Sf2MoveNodeScene *enemy;
    const Sf2MoveNodeScene *parent;
} Sf2MoveNodeScenes;

/* One loaded Move. move->select identifies it, move->names are the names
 * +0xa8 tested against the exclusions, move->events give the bucket codes.
 * ARM32: 20 bytes. */
typedef struct {
    const Sf2MoveProducerMove *move;
    const Sf2MoveLock *const *locks;    /* MoveInfo +0x34 */
    uint32_t lock_count;
    Sf2MoveAlignNodes *nodes;           /* may be NULL: no Align to resolve */
    uint8_t flag_58;                    /* MoveInfo byte +0x58 */
    uint8_t reserved[3];
} Sf2MoveRegistryMove;

/* ARM32: 12 bytes. */
typedef struct {
    const Sf2MoveActionTrigger *trigger;
    const Sf2MoveLock *const *locks;    /* *(Trigger+4)+0x1c */
    uint32_t lock_count;
} Sf2MoveRegistryTrigger;

/* Bucket 13 is the list +0x9c of Moves with byte +0x58. The dispatcher never
 * reads it. */
#define SF2_MOVE_SET_FLAGGED 13u
#define SF2_MOVE_SET_BUCKETS 14u

/* Caller-owned vectors. ARM32: 12 bytes each. */
typedef struct {
    const Sf2MoveRegistryMove **items;
    uint32_t count, capacity;
} Sf2MoveSetMoves;
typedef struct {
    const Sf2MoveRegistryTrigger **items;
    uint32_t count, capacity;
} Sf2MoveSetTriggers;
typedef struct {
    Sf2MoveProducerMove *items;
    uint32_t count, capacity;
} Sf2MoveSetMoveBucket;
typedef struct {
    const Sf2MoveActionTrigger **items;
    uint32_t count, capacity;
} Sf2MoveSetTriggerBucket;

/* Per-model sets. ARM32: 352 bytes. */
typedef struct {
    Sf2MoveSetMoves moves;                                 /* +0x6d4 */
    Sf2MoveSetTriggers triggers;                           /* +0x6e0 */
    Sf2MoveSetMoveBucket move_buckets[SF2_MOVE_SET_BUCKETS];       /* +0x8 */
    Sf2MoveSetTriggerBucket trigger_buckets[SF2_MOVE_EVENT_BUCKET_COUNT]; /* +0xb0 */
    uint8_t moves_changed;   /* +0x20d */
    uint8_t info_changed;    /* info +0x10b */
    uint8_t points_unbound;  /* port: 0x4a48281c caches are stale */
    uint8_t reserved;
} Sf2MoveSet;

/* ARM32/native: 24 bytes. */
typedef struct {
    uint32_t tested;        /* Moves or Triggers visited */
    uint32_t predicates;    /* Lock vtable+8 calls */
    uint32_t locked;        /* a Lock was false */
    uint32_t excluded;      /* unlocked, but named by the exclusions */
    uint32_t added;
    uint32_t diagnostics;   /* 0x4a1d5570 / 0x4a1d54f4 calls of 0x4a4948f8 */
} Sf2MoveSetStats;

/* 0x4a4640b8: ShopArmor 1, ShopWeapon 2, ShopHelm 3, ShopMissile 4,
 * ShopMagic 5, ShopRuby 6, ShopFree 7, ShopRaidItemPack 8, Profile 9,
 * Fight 10, anything else 0. */
uint32_t sf2_move_lock_screen(Sf2MoveText name);

/* 0x4a46a5c4 / 0x4a4801b0 with the Locks list: 1 when every Lock holds.
 * The whole tree is validated first. An unknown kind, a tree deeper than
 * SF2_MOVE_CONDITION_MAX_DEPTH: SF2_ANIM_UNSUPPORTED. */
Sf2AnimResult sf2_move_locks_eval(const Sf2MoveLock *const *locks,
    uint32_t count, const Sf2MoveLockContext *context, uint32_t *value,
    uint32_t *predicates);

/* 0x4a44b4d4: append the unlocked, not excluded Moves. Does not clear. */
Sf2AnimResult sf2_move_set_select_moves(Sf2MoveSet *set,
    const Sf2MoveRegistryMove *const *all, uint32_t all_count,
    const Sf2MoveLockContext *context, const Sf2MoveTextList *excluded,
    Sf2MoveSetStats *stats);

/* 0x4a44acec: clear, then append the unlocked Triggers. */
Sf2AnimResult sf2_move_set_select_triggers(Sf2MoveSet *set,
    const Sf2MoveRegistryTrigger *const *all, uint32_t all_count,
    const Sf2MoveLockContext *context, Sf2MoveSetStats *stats);

/* 0x4a495be8: every Move bucket except 12 (+0x90, ModExpires), which keeps
 * its Moves through later reloads. */
void sf2_move_set_clear_move_buckets(Sf2MoveSet *set);

/* 0x4a49a8c4: append set->moves. Per Move: bucket 13 when flag_58, then one
 * bucket per Event unless its last element is already this Move, then the
 * base bucket unconditionally. An Event without a bucket of its own
 * (0/4/5/8/>15) therefore puts the Move into the base bucket twice. */
Sf2AnimResult sf2_move_set_build_move_buckets(Sf2MoveSet *set);

/* 0x4a49a5e8: the same for set->triggers, without bucket 13. The original
 * never clears these. */
Sf2AnimResult sf2_move_set_build_trigger_buckets(Sf2MoveSet *set);

/* 0x4a4948f8 over set->moves. SF2_ANIM_UNSUPPORTED before any write when a
 * pivot has no scene, where the original dereferences NULL. */
Sf2AnimResult sf2_move_set_resolve_nodes(const Sf2MoveSet *set,
    const Sf2MoveNodeScenes *scenes, Sf2MoveSetStats *stats);

/* 0x4a49ac08 except its point caches. Everything that can be refused is
 * refused before the first write. */
Sf2AnimResult sf2_move_set_reload(Sf2MoveSet *set,
    const Sf2MoveRegistryMove *const *all, uint32_t all_count,
    const Sf2MoveLockContext *context, const Sf2MoveTextList *excluded,
    const Sf2MoveNodeScenes *scenes, Sf2MoveSetStats *stats);

/* Expose the 13 dispatched buckets to 0x4a489afc. Repeat after every build:
 * counts are copied, storage is borrowed. */
void sf2_move_set_publish(const Sf2MoveSet *set, Sf2MoveDispatchModel *dispatch);

/* Growable MoveManager +0x24. manager->models and manager->contexts->models
 * must be these arrays. ARM32: 16 bytes. */
typedef struct {
    Sf2MoveManager *manager;
    Sf2MoveUpdateModel **models;
    Sf2MoveContextOwnedModel **owners;
    uint32_t capacity;
} Sf2MoveManagerModels;

/* 0x4a485848 except 0x4a49505c. A registered model is left alone: added is
 * 0 and nothing is written. SF2_ANIM_RANGE when the vector is full. */
Sf2AnimResult sf2_move_manager_register(Sf2MoveManagerModels *models,
    Sf2MoveUpdateModel *model, uint32_t *added);

/* The MoveManager listener of one model channel:
 *   0 -> 11 IntervalStart   1 -> 12 IntervalEnd (pending)  2 -> 9 AnimationStart
 *   3 -> 10 AnimationEnd    4 -> 13 EveryFrame            10 -> 2 KeyPressed
 *   11 -> 3 KeyReleased     6 -> newborn model, refused (SF2_ANIM_UNSUPPORTED)
 * Every event is posted with chained = 0. payload->first is the source. A
 * model that is not registered, or another channel, has no listener: posted
 * is 0. */
Sf2AnimResult sf2_move_manager_observe(Sf2MoveManager *manager,
    const Sf2MoveUpdateModel *model, uint32_t channel,
    const Sf2MoveEventPayload *payload, uint32_t *posted);

#ifdef __cplusplus
}
#endif

#endif
