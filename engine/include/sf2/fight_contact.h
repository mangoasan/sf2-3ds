#ifndef SF2_FIGHT_CONTACT_H
#define SF2_FIGHT_CONTACT_H

#include "sf2/model_scene.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 search for the place of a hit.
 *
 *   0x4a48aa64(edge)        the capsule of an edge in this frame: end points
 *                           +0x68/+0x74 at Margin1 and 1 - Margin2 between the
 *                           nodes, line +0x10 (0x4a21c038)
 *   0x4a21c0dc, 0x4a21be4c  do two capsules touch in the XY plane
 *   0x4a48a188              attacking edges (ModelAnimation +0x28) against the
 *                           edges of the target with Collisible (ModelScene
 *                           +0x4c), both in their order, first touch wins
 *
 * The caller decides whether an Attack is live (fight_cycle.h). Products and
 * sums are rounded separately; comparisons keep the original answer for NaN.
 * The original refreshes every capsule of both scenes each frame and keeps
 * them in the edges; here they are built when they are needed. */

typedef struct {
    Sf2Vec3 first, last;    /* edge +0x68, +0x74 */
    float line[3];          /* edge +0x10: x*[0] + y*[1] + [2] is the distance */
    float radius;           /* edge +0x54 */
} Sf2HitCapsule;

/* Edges are scene edge index + 1; 0 for an Attack without parts, which
 * touches its target anywhere. ARM32/native: 32 bytes. */
typedef struct {
    uint32_t target_edge;       /* *(model+0x62c) +0x0 */
    uint32_t attacking_edge;    /* +0x4 */
    Sf2Vec3 point;              /* +0x8: on the axis of one capsule, z 0 */
    Sf2Vec3 nearest;            /* +0x14: its counterpart on the other, z 0 */
} Sf2HitContact;

/* 0x4a48aa64. */
void sf2_hit_capsule(const Sf2SceneEdge *edge, const Sf2SceneNode *nodes, Sf2HitCapsule *out);

/* 0x4a21c0dc with both lines given: 1 and point/nearest x, y when they touch;
 * 0 may leave nearest written, as the original does. */
uint32_t sf2_hit_capsules_touch(const Sf2HitCapsule *attacking, const Sf2HitCapsule *target,
    Sf2Vec3 *point, Sf2Vec3 *nearest);

/* The edge loops of 0x4a48a188. edges are indices of attacker's scene. 1 and
 * contact for a touch, otherwise 0 and contact untouched. An index outside
 * the scene ends the search with 0. */
uint32_t sf2_hit_search(const Sf2ModelRuntime *attacker, const uint32_t *edges, uint32_t edge_count,
    const Sf2ModelRuntime *target, Sf2HitContact *contact);

#ifdef __cplusplus
}
#endif

#endif
