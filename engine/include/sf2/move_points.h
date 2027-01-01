#ifndef SF2_MOVE_POINTS_H
#define SF2_MOVE_POINTS_H

#include "sf2/move_context_prepare.h"
#include "sf2/move_registration.h"
#include "sf2/model_scene.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 DistancePoint: the points of the Distance and Direction
 * Conditions, of Align, of the thrown weapon and of Effect Actions.
 *
 *   0x4a482400 ctor, 0x4a482044 parse                     Sf2MovePoint
 *   0x4a48281c(point, scene, side, pivot, child, key)     sf2_move_point_bind
 *   0x4a48312c(point)                                     sf2_move_point_unbind
 *   0x4a482df8(out, point, ctx)                           sf2_move_point_resolve
 *   0x4a45a83c Distance, 0x4a459cdc Direction             *_eval below
 *   0x4a49505c(model, &models)                            sf2_move_points_bind_models
 *     for (m : models) 0x4a494f10:
 *       Moves +0x6d4 then Triggers +0x6e0 of m     with the scene of model;
 *       Moves then Triggers of model               with the scene of m
 *     Move 0x4a46afb0: Conditions MoveInfo+0x10 and Tactics +0x1c (through
 *       Operator children, 0x4a46adf8) with the pivot node MoveInfo+0x70;
 *       then, without a pivot, Align +0xc4/+0x114, the weapon point
 *       Move+0xf4 when Move+0x144 != 0, and 3 points of each Effect Action
 *     Trigger 0x4a4802d4: Conditions +0x10 and Effect points, no pivot
 *
 * The caches live in the shared parsed points: one link per side for
 * ordinary models (the last bound model of a side wins) and one link per
 * scene for children. */

enum {                      /* 0x4a477498(1, Object) */
    SF2_MOVE_POINT_NODES = 1,       /* node Part of the bound scene */
    SF2_MOVE_POINT_PIVOT = 2,       /* bound pivot, else the live pivot */
    SF2_MOVE_POINT_WALL = 3,        /* ring edge behind/ahead of the model */
    SF2_MOVE_POINT_ABSOLUTE = 4,    /* (ShiftX, -ShiftY) */
    SF2_MOVE_POINT_MASS_CENTER = 5  /* _CenterOfMass_ of the scene */
};
#define SF2_MOVE_POINT_FRAME_CURRENT 1u
#define SF2_MOVE_POINT_FRAME_PREVIOUS 2u

/* Live view of one ModelScene. nodes/com_* stay owned by Sf2ModelRuntime and
 * are read at evaluation time; names->names and nodes have the same order.
 * The context field Sf2MoveContextAnimationModel.field_3f8 of every model
 * whose points are evaluated must be this view: it is both the scene of
 * object 5 and the key of child links (ModelConditions +0x128).
 * ARM32: 16 bytes. */
typedef struct {
    const Sf2MoveNodeScene *names;      /* +0x1c names, +0x7c mirror pairs */
    const Sf2SceneNode *nodes;          /* +0x1c; source_kind separates +0x4 */
    const Sf2Vec3 *com_position;        /* +0x94 node +0xc */
    const Sf2Vec3 *com_previous;        /* +0x94 node +0x18 */
} Sf2MovePointScene;

/* Build both views of a live runtime. names receives runtime->node_count
 * texts borrowed from its asset; view borrows names_view, the runtime nodes,
 * mirror pairs and _CenterOfMass_. SF2_ANIM_RANGE when names is too small. */
Sf2AnimResult sf2_move_point_scene_view(Sf2MovePointScene *view,
    Sf2MoveNodeScene *names_view, const Sf2ModelRuntime *runtime,
    Sf2MoveText *names, uint32_t capacity);

/* One cache link. node/pivot are node index + 1 in scene, 0 = NULL: zeroed
 * memory is the constructed state. ARM32: 12 bytes. */
typedef struct {
    const Sf2MovePointScene *scene;     /* +0x8 of a child link */
    uint32_t node;                      /* +0x0, object 1 only */
    uint32_t pivot;                     /* +0x4 */
} Sf2MovePointLink;

/* Caller-owned child links. ARM32: 12 bytes. */
typedef struct {
    Sf2MovePointLink *items;
    uint32_t count, capacity;
} Sf2MovePointLinks;

/* ARM32: 80 bytes. */
typedef struct Sf2MovePoint {
    uint32_t player;                    /* +0x4: 0x4a704424 */
    uint32_t object;                    /* +0x8 */
    uint32_t frame;                     /* +0xc */
    Sf2MoveText part;                   /* +0x10 */
    float shift_x, shift_y;             /* +0x20, +0x24 */
    uint8_t back;                       /* +0x1c: WALL with Part "Back" */
    uint8_t reserved[3];
    Sf2MovePointLink base[2];           /* +0x40 side 0, +0x48 side 1 */
    Sf2MovePointLinks children[2];      /* +0x34 side 0, +0x28 side 1 */
} Sf2MovePoint;

#define SF2_MOVE_DISTANCE_X 0u          /* (b.x - a.x) * direction +0x84 */
#define SF2_MOVE_DISTANCE_Y 1u          /* (-b.y) - (-a.y) */
#define SF2_MOVE_DISTANCE_PLANE 2u      /* Axis absent; see _eval */
#define SF2_MOVE_DIRECTION_POINTS 0u    /* b.x - a.x */
#define SF2_MOVE_DIRECTION_IMPULSE 1u   /* +0xb4; any other mode: negated */

/* Payload of a Distance (kind 2) or Direction (kind 0x16) Condition.
 *   Distance   a +0x20, b +0x70, mode +0x1c; Min/Max are value_min/value_max
 *   Direction  a +0x18, b +0x68, mode +0xb8
 * ARM32: 164 bytes. */
struct Sf2MovePointPair {
    Sf2MovePoint a, b;
    uint32_t mode;
};
typedef struct Sf2MovePointPair Sf2MovePointPair;

/* The ModelConditions words a point reads beyond the condition view:
 * prepared supplies the sides, signs +0x8c/+0x90/+0x94, the impulse +0xb4
 * (remaining), walls and scenes (data[], +0x118/+0x12c/+0x104), the child
 * byte +0xab (model_kind) and the live pivots +0x6c/+0x74/+0x70 (frames[]).
 * A frames[] word is the Node pointer ModelAnimation+0x5c; here it must be
 * node index + 1 in the scene data[i].field_3f8, 0 = NULL.
 * pivot_side is +0x88: 1 takes the rear, 2 the front node of the pivot and
 * its mirror along the direction, anything else the pivot itself.
 * ARM32: 8 bytes. */
typedef struct Sf2MovePointContext {
    const Sf2MoveContextPrepared *prepared;
    uint32_t pivot_side;
} Sf2MovePointContext;

/* 0x4a482df8. SF2_ANIM_UNSUPPORTED where the original dereferences NULL: a
 * node of Player Parent from an ordinary model, a Player without a link, an
 * unbound child, the mass center of a missing relation. diagnostics (may be
 * NULL) is increased by the log calls of the accepted path. */
Sf2AnimResult sf2_move_point_resolve(const Sf2MovePointContext *context,
    const Sf2MovePoint *point, Sf2Vec3 *out, uint32_t *diagnostics);

/* Predicates with Not applied. The plane distance keeps the original
 * formula sqrt((by - ay) * by * ay + dx * dx), a NaN is outside. */
Sf2AnimResult sf2_move_distance_eval(const Sf2MovePointContext *context,
    const Sf2MoveCondition *condition, uint32_t *value, uint32_t *diagnostics);
Sf2AnimResult sf2_move_direction_eval(const Sf2MovePointContext *context,
    const Sf2MoveCondition *condition, uint32_t *value, uint32_t *diagnostics);

/* 0x4a48281c. pivot is node index + 1 or 0. Links of children are searched
 * by scene and appended; SF2_ANIM_RANGE when that list is full. */
Sf2AnimResult sf2_move_point_bind(Sf2MovePoint *point, const Sf2MovePointScene *scene,
    uint32_t side, uint32_t pivot, uint32_t child);

/* 0x4a48312c: forget the child links only. */
void sf2_move_point_unbind(Sf2MovePoint *point);

/* A registered Move with everything 0x4a46afb0 binds. registry stays first:
 * every entry of Sf2MoveSet.moves passed here must be one of these.
 * points: Align, weapon and Effect points, in any order. ARM32: 36 bytes. */
typedef struct {
    Sf2MoveRegistryMove registry;
    const Sf2MoveCondition *const *tactics;     /* MoveInfo +0x1c */
    uint32_t tactic_count;
    Sf2MovePoint *const *points;
    uint32_t point_count;
} Sf2MovePointMove;

/* registry first, as above. ARM32: 20 bytes. */
typedef struct {
    Sf2MoveRegistryTrigger registry;
    Sf2MovePoint *const *points;                /* Effect points */
    uint32_t point_count;
} Sf2MovePointTrigger;

/* ARM32: 12 bytes. */
typedef struct {
    Sf2MoveSet *set;
    const Sf2MovePointScene *scene;             /* +0x3f8 */
    uint8_t side;                               /* attributes +0x8d, raw */
    uint8_t child;                              /* +0x620 != NULL */
    uint8_t reserved[2];
} Sf2MovePointModel;

/* ARM32/native: 8 bytes. */
typedef struct {
    uint32_t bound;         /* 0x4a48281c calls */
    uint32_t appended;      /* new child links */
} Sf2MovePointStats;

/* 0x4a49505c(model, &models): repeat after every registration and reload.
 * Clears set->points_unbound of model. Everything is checked before the
 * first write; SF2_ANIM_RANGE when a reachable child list has no room for
 * every child scene of this call that it does not hold yet. */
Sf2AnimResult sf2_move_points_bind_models(const Sf2MovePointModel *model,
    const Sf2MovePointModel *const *models, uint32_t count, Sf2MovePointStats *stats);

/* The lists of the original grow without an end and keep the links of children that are gone; a link is only ever found by the scene of a
 * living model, so those are never read. Drops them from every list the bind above would write, when it has no room left. */
Sf2AnimResult sf2_move_points_forget(const Sf2MovePointModel *model, const Sf2MovePointModel *const *models, uint32_t count);

#ifdef __cplusplus
}
#endif

#endif
