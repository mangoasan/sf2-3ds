#ifndef SF2_MODEL_JOIN_H
#define SF2_MODEL_JOIN_H

#include "sf2/data_tree.h"

#ifdef __cplusplus
extern "C" {
#endif

/* A model of a fighter put together on the console from what the fighter wears: skeleton, weapon, armour, helm, in this order
 * (0x4a6d8310, 0x4a493134). A part is one XML file of the original with its names not resolved yet (tools/sf2_model_parts.py);
 * the result is the SFM1 file that tools/sf2_model_assets.py makes from the same XML files, except for its checksum of the XML. */
#define SF2_PART_VERSION 1u
typedef struct {
    const uint32_t *words;              /* word_count pairs (offset, length) in strings */
    const uint32_t *nodes, *edges, *links, *capsules, *triangles;       /* records of SFM1; a name is the number of its word */
    const char *strings;
    uint32_t word_count, node_count, edge_count, link_count, capsule_count, triangle_count, string_bytes;
} Sf2ModelPart;

/* payload: of a file of type PART, aligned to 4, kept by the caller. Checks every number. */
Sf2DataResult sf2_model_part_open(Sf2ModelPart *part, const void *payload, uint32_t bytes);

/* What sf2_model_join needs at most: bytes of the result and words of 4 bytes of scratch memory. */
void sf2_model_join_size(const Sf2ModelPart *parts, uint32_t count, size_t *bytes, size_t *scratch);
/* size: what the result took, 4-aligned. A name that no part has, a node that is there twice: SF2_DATA_DAMAGED. */
Sf2DataResult sf2_model_join(const Sf2ModelPart *parts, uint32_t count, void *out, size_t bytes, uint32_t *scratch, size_t scratch_count, size_t *size);

#ifdef __cplusplus
}
#endif
#endif
