#ifndef SF2_SCENE_H
#define SF2_SCENE_H

#include <stddef.h>
#include <stdint.h>
#include "sf2/vector.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Offline-compiled original Scene XML; source files stay unchanged. Names
 * reference the scene's immutable string table, never guest addresses. */
typedef struct { uint32_t offset, length; } Sf2SceneText;
typedef enum { SF2_NODE = 0, SF2_CENTER_OF_MASS = 1, SF2_MACRO_NODE = 2 } Sf2NodeKind;
#define SF2_SCENE_SUBTYPE_UNSET UINT32_MAX
/* 0x4a49c47c looks for the end of an edge in its own scene, then in that of the parent: the rope of TitansHarpoon hangs on the neck of the Titan.
 * In a model without its parent such an end is this bit, the length of the name << 24 and its offset in the strings; the birth of a child binds it. */
#define SF2_SCENE_OUTSIDE 0x80000000u
typedef enum {
    SF2_SCENE_OK = 0, SF2_SCENE_ARGUMENT, SF2_SCENE_FORMAT,
    SF2_SCENE_RANGE, SF2_SCENE_CAPACITY
} Sf2SceneResult;

typedef struct {
    const uint8_t *data;
    size_t size;
    uint32_t node_count, edge_count, link_count;
    uint32_t nodes_offset, edges_offset, links_offset, strings_offset, strings_size;
} Sf2Scene;

typedef struct {
    Sf2SceneText name;
    Sf2Vec3 position, previous;
    float mass, attenuation;
    uint32_t first_link, link_count, source_kind;
    /* Original Node +0x38..+0x43. See sf2_scene_defined_flags: the original
     * macro copy does not write Shock/Collisible/Weak. Our storage is zeroed. */
    uint8_t flags[12];
} Sf2SceneNode;

typedef struct {
    Sf2SceneText name;
    uint32_t end1, end2;
    uint32_t kind, subtype, collisible, flags; /* flags: Blood=1, Shock=2 */
    float length, radius, margin1, margin2;
    Sf2SceneText body_part, defense;
} Sf2SceneEdge;

typedef struct { uint32_t node; float coefficient; } Sf2SceneLink;
typedef struct { uint32_t first, second; } Sf2ScenePair;

/* Full bounds/reference validation. Output is cleared on failure. */
Sf2SceneResult sf2_scene_open(Sf2Scene *out, const void *data, size_t size);
/* Restores original node constructor/setter/finalizer behavior. */
Sf2SceneResult sf2_scene_build(const Sf2Scene *scene,
                             Sf2SceneNode *nodes, size_t node_capacity,
                             Sf2SceneEdge *edges, size_t edge_capacity);
Sf2SceneResult sf2_scene_link(const Sf2Scene *scene, uint32_t index, Sf2SceneLink *out);
uint32_t sf2_scene_defined_flags(const Sf2SceneNode *node);
/* FUN_4a49d344: match names ending _1 with the corresponding _2 name.
 * Required count is returned even when capacity is too small; no partial write. */
Sf2SceneResult sf2_scene_mirror_pairs(const Sf2Scene *scene, Sf2ScenePair *pairs,
                                     size_t capacity, uint32_t *count);
Sf2SceneResult sf2_scene_text(const Sf2Scene *scene, Sf2SceneText text,
                            const char **out, size_t *length);

#ifdef __cplusplus
}
#endif
#endif
