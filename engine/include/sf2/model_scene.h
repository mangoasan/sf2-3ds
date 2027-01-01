#ifndef SF2_MODEL_SCENE_H
#define SF2_MODEL_SCENE_H

#include <stddef.h>
#include <stdint.h>
#include "sf2/scene.h"

#ifdef __cplusplus
extern "C" {
#endif

#define SF2_MODEL_NODE_NONE UINT32_MAX

/* Offline-compiled multi-file original ModelScene (SFM1).
 * Combines skeleton + equipment XMLs (Nodes, MacroNodes, COM, Edges,
 * Capsule Figures, Triangle Figures) without modifying original XML assets. */
typedef struct {
    const uint8_t *data;
    size_t size;
    uint32_t node_count;
    uint32_t edge_count;
    uint32_t link_count;
    uint32_t capsule_count;
    uint32_t triangle_count;
    uint32_t skeleton_node_count; /* ModelScene +0xe0 */
    uint32_t primary_node;        /* ModelScene +0x00 ("NPivot") or SF2_MODEL_NODE_NONE */
    uint32_t com_first_link;      /* ModelScene +0x28 COM node links */
    uint32_t com_link_count;
    uint32_t nodes_offset;
    uint32_t edges_offset;
    uint32_t links_offset;
    uint32_t capsules_offset;
    uint32_t triangles_offset;
    uint32_t strings_offset;
    uint32_t strings_size;
} Sf2ModelScene;

typedef struct {
    Sf2SceneText name;
    uint32_t edge;
    float radius1;
    float radius2;
    float margin1;
    float margin2;
    float diameter; /* FUN_4a48e0dc +0x2c: Radius1 + Radius1 */
} Sf2ModelCapsule;

typedef struct {
    Sf2SceneText name;
    uint32_t node1;
    uint32_t node2;
    uint32_t node3;
} Sf2ModelTriangle;

/* Explicit graphics adapter boundary for FUN_4a49ecd0 / FUN_4a49f134
 * ("textures/misc/pixel.png", scale 10.0f, retain/release). */
typedef struct {
    void *context;
    int (*create_pixel_sprite)(void *context, const char *path, float scale);
    void (*release_pixel_sprite)(void *context, int is_running);
} Sf2ModelSpriteAdapter;

typedef struct {
    const Sf2ModelScene *asset;
    Sf2SceneNode *nodes;
    Sf2SceneEdge *edges;
    Sf2ModelCapsule *capsules;
    Sf2ModelTriangle *triangles;
    Sf2ScenePair *mirror_pairs;
    uint32_t node_count;
    uint32_t edge_count;
    uint32_t capsule_count;
    uint32_t triangle_count;
    uint32_t mirror_pair_count;
    uint32_t skeleton_node_count;
    uint32_t primary_node;
    Sf2Vec3 com_position; /* ModelScene +0x94 _CenterOfMass_ current */
    Sf2Vec3 com_previous; /* ModelScene +0x94 _CenterOfMass_ previous */
    float total_mass;     /* ModelScene +0xdc */
    float pixel_sprite_scale;
    uint8_t shock_mode;            /* ModelScene +0xe4 */
    uint8_t pixel_sprite_retained; /* 1 after build, 0 after destroy */
    uint8_t pixel_sprite_running;  /* isRunning gate in FUN_4a49f134 */
    uint8_t reserved;
} Sf2ModelRuntime;

typedef struct {
    float gravitation; /* internalSettings Gravitation (0.4f) */
    float friction;    /* internalSettings FrictionForce (0.2f) */
    int32_t iterations; /* internalSettings IterativeProcess (2) */
    float left_wall;   /* Physics +0x10 */
    float right_wall;  /* Physics +0x14 */
    uint32_t time_scale; /* DAT_4a8f414c (1) */
    uint8_t ragdoll_active; /* Physics +0x24 */
    uint8_t reserved[3];
    uint32_t physics_frames; /* Physics +0x34 */
} Sf2ModelPhysics;

/* Visual output of FUN_4a48b04c + FUN_4a15c780 for each Capsule figure. */
typedef struct {
    Sf2Vec3 p1;
    Sf2Vec3 p2;
    Sf2Vec3 midpoint;
    float length;
    float angle_deg;
    float diameter;
} Sf2ModelCapsuleVisual;

/* Packed 2D triangle vertex matching FUN_4a4a8ee4. */
typedef struct {
    float x;
    float y;
} Sf2ModelVertex2D;

/* Open and fully validate an SFM1 multi-file model asset. Clears out on error. */
Sf2SceneResult sf2_model_scene_open(Sf2ModelScene *out, const void *data, size_t size);

/* Build mutable runtime state from an opened SFM1 asset into caller buffers.
 * Matches FUN_4a49ecd0 + FUN_4a493134 (Nodes, Edges, Capsules, Triangles,
 * primary node 0x4a49c99c, total mass 0x4a49c6ac, mirror pairs 0x4a49d344). */
Sf2SceneResult sf2_model_scene_build(
    const Sf2ModelScene *asset,
    Sf2ModelRuntime *runtime,
    Sf2SceneNode *nodes, size_t node_capacity,
    Sf2SceneEdge *edges, size_t edge_capacity,
    Sf2ModelCapsule *capsules, size_t capsule_capacity,
    Sf2ModelTriangle *triangles, size_t triangle_capacity,
    Sf2ScenePair *mirror_pairs, size_t mirror_pair_capacity,
    const Sf2ModelSpriteAdapter *adapter);

/* Teardown runtime matching FUN_4a49f134 -> FUN_4a49d350. Releases the pixel
 * sprite only when retained and !pixel_sprite_running, then resets state. */
Sf2SceneResult sf2_model_scene_destroy(
    Sf2ModelRuntime *runtime,
    const Sf2ModelSpriteAdapter *adapter);

/* FUN_4a49c81c: translate all nodes so reference_node (or primary_node when
 * SF2_MODEL_NODE_NONE) reaches target for both position and previous. */
Sf2SceneResult sf2_model_scene_shift(
    Sf2ModelRuntime *runtime,
    Sf2Vec3 target,
    uint32_t reference_node);

/* FUN_4a49c938: move every node by the same vector, then the center of mass. */
Sf2SceneResult sf2_model_scene_translate(Sf2ModelRuntime *runtime, Sf2Vec3 by);

/* FUN_4a49d614 -> FUN_4a4937dc -> FUN_4a493b30: every node as its XML file has
 * it (place, mass, flags of Cloth, Fixed and Visible); shocked nodes let go. */
Sf2SceneResult sf2_model_scene_reload(Sf2ModelRuntime *runtime);

/* FUN_4a49d5dc: copy position -> previous for every node. */
Sf2SceneResult sf2_model_scene_sync_previous(Sf2ModelRuntime *runtime);

/* FUN_4a49f8e8: Verlet step (0x4a49f410 -> 0x4a48c510) + active flags &
 * iterations of floor/wall (0x4a49f578) and edge length (0x4a48aaf8) solver. */
Sf2SceneResult sf2_model_scene_physics_step(
    Sf2ModelRuntime *runtime,
    Sf2ModelPhysics *physics);

/* FUN_4a49f6b0 alone: active flags, walls, floor and edge lengths, without the
 * integration and the frame counter of the step above. */
Sf2SceneResult sf2_model_scene_solve(Sf2ModelRuntime *runtime, const Sf2ModelPhysics *physics);

/* FUN_4a49d830 -> FUN_4a48c430: the start of a fall, every dynamic node takes
 * its own Attenuated flag (+0x3b = +0x3c). */
Sf2SceneResult sf2_model_scene_loosen(Sf2ModelRuntime *runtime);

/* FUN_4a494db8: the Weak nodes (+0x42) come loose. */
Sf2SceneResult sf2_model_scene_drop_weak(Sf2ModelRuntime *runtime);

/* FUN_4a4a0bd0: halve the speed of every node, then move the ends of the
 * struck edge by the impulse, shared by the place of point along it and by
 * mass. edge is scene edge index + 1; 0 changes nothing. */
Sf2SceneResult sf2_model_scene_push(Sf2ModelRuntime *runtime, uint32_t edge, Sf2Vec3 point, Sf2Vec3 impulse);

/* FUN_4a49c714: recompute _CenterOfMass_ position and previous. */
Sf2SceneResult sf2_model_scene_update_com(Sf2ModelRuntime *runtime);

/* FUN_4a49d624: recompute MacroNode position/previous from ChildNodes/LCC,
 * honoring and clearing the per-node animated flag (+0x43 / flags[11]). */
Sf2SceneResult sf2_model_scene_update_macros(Sf2ModelRuntime *runtime);

/* FUN_4a48b04c + FUN_4a15c780 + FUN_4a4a8ee4: evaluate visual capsule
 * geometry and packed 2D triangle vertices from current node positions. */
Sf2SceneResult sf2_model_scene_build_visuals(
    const Sf2ModelRuntime *runtime,
    Sf2ModelCapsuleVisual *capsules_out, size_t capsule_capacity,
    Sf2ModelVertex2D *tri_verts_out, size_t tri_vert_capacity);
/* The same without midpoint, length and angle_deg, which stay as they were: the figures are drawn from
 * the ends and the diameter. */
Sf2SceneResult sf2_model_scene_build_outline(
    const Sf2ModelRuntime *runtime,
    Sf2ModelCapsuleVisual *capsules_out, size_t capsule_capacity,
    Sf2ModelVertex2D *tri_verts_out, size_t tri_vert_capacity);

Sf2SceneResult sf2_model_scene_text(
    const Sf2ModelScene *asset,
    Sf2SceneText text,
    const char **out,
    size_t *length);

#ifdef __cplusplus
}
#endif
#endif
