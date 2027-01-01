#ifndef SF2_ANIMATION_H
#define SF2_ANIMATION_H

#include <stddef.h>
#include <stdint.h>
#include "sf2/vector.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38, FUN_4a46ab60. No allocation, file I/O or guest pointers.
 * Input must remain alive and immutable while views/cursors are in use.
 * Views are created by this API; do not construct them from unchecked data.
 * Output objects/buffers must not overlap the immutable input bytes. */
typedef enum {
    SF2_ANIM_OK = 0,
    SF2_ANIM_END,
    SF2_ANIM_ARGUMENT,
    SF2_ANIM_TRUNCATED,
    SF2_ANIM_FORMAT,
    SF2_ANIM_RANGE,
    SF2_ANIM_UNSUPPORTED
} Sf2AnimResult;

typedef struct {
    const uint8_t *data;
    size_t size;
    uint32_t frame_count;
    uint32_t point_count; /* Sum over frames; not the skeleton node count. */
} Sf2Animation;

typedef struct {
    const uint8_t *xyz_le;
    uint32_t point_count;
    uint8_t source_flags; /* Preserved; ignored by the original binary loader. */
} Sf2AnimFrame;

typedef struct {
    const Sf2Animation *animation;
    size_t offset;
    uint32_t index;
} Sf2AnimCursor;

/* Validates every count and exact EOF, even if only one frame will be used.
 * On failure, a non-NULL output is cleared. Zero frames/points are supported. */
Sf2AnimResult sf2_anim_open(Sf2Animation *out, const void *data, size_t size);
Sf2AnimResult sf2_anim_cursor(Sf2AnimCursor *out, const Sf2Animation *animation);
Sf2AnimResult sf2_anim_next(Sf2AnimCursor *cursor, Sf2AnimFrame *out);
Sf2AnimResult sf2_anim_frame(const Sf2Animation *animation, uint32_t index,
                           Sf2AnimFrame *out);
/* Converts (x,y,z) to (x,-y,z), including the IEEE-754 sign of zero/NaN. */
Sf2AnimResult sf2_anim_point(const Sf2AnimFrame *frame, uint32_t index,
                           Sf2Vec3 *out);
Sf2AnimResult sf2_anim_decode(const Sf2Animation *animation, Sf2Vec3 *out,
                            size_t capacity);
/* Original +0x78 byte: explicit nonzero EndFrame survives loading. */
uint8_t sf2_anim_end_frame(const Sf2Animation *animation, uint8_t configured);

typedef struct {
    Sf2Vec3 *points;
    uint32_t frame_count, node_count, source_first, source_last;
} Sf2AnimWorking;

/* FUN_4a46f764 on a NEW empty working container: two zero service frames,
 * then source[first..last], inclusive. Does not implement reuse/history. */
Sf2AnimResult sf2_anim_prepare_new(Sf2AnimWorking *out, const Sf2Animation *animation,
                                 uint32_t first, uint32_t last,
                                 Sf2Vec3 *storage, size_t capacity);

/* FUN_4a202b7c + FUN_4a202f00: the original three-point curve for one node.
 * samples is supplied by the caller; game timing is not inferred here.
 * Output must not overlap inputs. n == 0 is rejected before FP division. */
Sf2AnimResult sf2_anim_curve(const Sf2Vec3 *a, const Sf2Vec3 *b, const Sf2Vec3 *c,
                            uint32_t samples, Sf2Vec3 *out, size_t capacity);
/* FUN_4a44de08: seeds service frames from current/previous model positions. */
Sf2AnimResult sf2_anim_seed_history(Sf2AnimWorking *working,
                                   const Sf2Vec3 *current, const Sf2Vec3 *previous,
                                   size_t pose_count, uint16_t mid_frames);

#ifdef __cplusplus
}
#endif

#endif
