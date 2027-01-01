#include "sf2/animation.h"
#include "sf2/guest_layout.h"

#include <float.h>
#include <string.h>

_Static_assert(sizeof(float) == 4 && FLT_RADIX == 2 && FLT_MANT_DIG == 24 &&
               FLT_MAX_EXP == 128, "IEEE-754 binary32 required");
_Static_assert(sizeof(Sf2Vec3) == 12, "original point stride");

static uint32_t read_u32(const uint8_t *p)
{
    /* Frame headers and point data are often unaligned on ARM11. */
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 |
           (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

Sf2AnimResult sf2_anim_open(Sf2Animation *out, const void *data, size_t size)
{
    const uint8_t *bytes = data;
    size_t offset = 4;
    uint32_t total = 0, frames;
    if (!out) return SF2_ANIM_ARGUMENT;
    memset(out, 0, sizeof(*out));
    if (!data) return SF2_ANIM_ARGUMENT;
    if (size < 4) return SF2_ANIM_TRUNCATED;
    frames = read_u32(bytes);
    if (frames > (size - 4) / 5) return SF2_ANIM_TRUNCATED;
    for (uint32_t i = 0; i < frames; ++i) {
        uint32_t count;
        if (size - offset < 5) return SF2_ANIM_TRUNCATED;
        count = read_u32(bytes + offset + 1);
        offset += 5;
        if (count > (size - offset) / 12) return SF2_ANIM_TRUNCATED;
        if (count > UINT32_MAX - total) return SF2_ANIM_FORMAT;
        total += count;
        offset += (size_t)count * 12;
    }
    if (offset != size) return SF2_ANIM_FORMAT;
    out->data = bytes;
    out->size = size;
    out->frame_count = frames;
    out->point_count = total;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_anim_cursor(Sf2AnimCursor *out, const Sf2Animation *animation)
{
    if (!out || !animation || !animation->data) return SF2_ANIM_ARGUMENT;
    out->animation = animation;
    out->offset = 4;
    out->index = 0;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_anim_next(Sf2AnimCursor *cursor, Sf2AnimFrame *out)
{
    const uint8_t *header;
    if (!cursor || !out || !cursor->animation || !cursor->animation->data)
        return SF2_ANIM_ARGUMENT;
    if (cursor->index >= cursor->animation->frame_count) return SF2_ANIM_END;
    header = cursor->animation->data + cursor->offset;
    out->source_flags = header[0];
    out->point_count = read_u32(header + 1);
    out->xyz_le = header + 5;
    cursor->offset += 5 + (size_t)out->point_count * 12;
    ++cursor->index;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_anim_frame(const Sf2Animation *animation, uint32_t index,
                           Sf2AnimFrame *out)
{
    Sf2AnimCursor cursor;
    Sf2AnimResult result;
    if (!out) return SF2_ANIM_ARGUMENT;
    result = sf2_anim_cursor(&cursor, animation);
    if (result != SF2_ANIM_OK) return result;
    if (index >= animation->frame_count) return SF2_ANIM_RANGE;
    do {
        result = sf2_anim_next(&cursor, out);
    } while (result == SF2_ANIM_OK && cursor.index <= index);
    return result;
}

Sf2AnimResult sf2_anim_point(const Sf2AnimFrame *frame, uint32_t index,
                           Sf2Vec3 *out)
{
    const uint8_t *p;
    uint32_t words[3];
    if (!frame || !out || !frame->xyz_le) return SF2_ANIM_ARGUMENT;
    if (index >= frame->point_count) return SF2_ANIM_RANGE;
    p = frame->xyz_le + (size_t)index * 12;
    words[0] = read_u32(p);
    words[1] = read_u32(p + 4) ^ UINT32_C(0x80000000);
    words[2] = read_u32(p + 8);
    /* Mirrors VNEG.F32 at 0x4a46ad58 without FP rounding, NaN conversion,
     * unaligned loads, aliasing violations or a host/guest pointer cast. */
    memcpy(out, words, sizeof(words));
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_anim_decode(const Sf2Animation *animation, Sf2Vec3 *out,
                            size_t capacity)
{
    Sf2AnimCursor cursor;
    Sf2AnimFrame frame;
    Sf2AnimResult result = sf2_anim_cursor(&cursor, animation);
    size_t written = 0;
    if (result != SF2_ANIM_OK) return result;
    if (!out && animation->point_count) return SF2_ANIM_ARGUMENT;
    if (capacity < animation->point_count) return SF2_ANIM_RANGE;
    while (sf2_anim_next(&cursor, &frame) == SF2_ANIM_OK) {
        for (uint32_t i = 0; i < frame.point_count; ++i) {
            result = sf2_anim_point(&frame, i, out + written++);
            if (result != SF2_ANIM_OK) return result;
        }
    }
    return SF2_ANIM_OK;
}

uint8_t sf2_anim_end_frame(const Sf2Animation *animation, uint8_t configured)
{
    if (configured || !animation) return configured;
    return (uint8_t)(animation->frame_count - UINT32_C(1));
}
