#include "sf2/animation.h"
#include "sf2/guest_layout.h"

#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void put32(uint8_t *p, uint32_t value)
{
    for (unsigned i = 0; i < 4; ++i) p[i] = (uint8_t)(value >> (i * 8));
}

int main(int argc, char **argv)
{
    Sf2Animation anim;
    Sf2AnimFrame frame;
    Sf2AnimCursor cursor;
    Sf2Vec3 point;
    uint32_t words[3];
    /* Deliberately unaligned: empty first frame, one point in second frame. */
    uint8_t storage[27] = {0}, *bytes = storage + 1;
    put32(bytes, 2);
    bytes[4] = 0xff;
    bytes[9] = 5;
    put32(bytes + 10, 1);
    put32(bytes + 14, 0x3f800000); /* x = 1 */
    put32(bytes + 18, 0);          /* y = +0 */
    put32(bytes + 22, 0x7fc12345); /* z = NaN payload */
    assert(sf2_anim_open(&anim, bytes, 26) == SF2_ANIM_OK);
    assert(anim.frame_count == 2 && anim.point_count == 1);
    assert(sf2_anim_cursor(&cursor, &anim) == SF2_ANIM_OK);
    assert(sf2_anim_next(&cursor, &frame) == SF2_ANIM_OK);
    assert(frame.point_count == 0 && frame.source_flags == 0xff);
    assert(sf2_anim_point(&frame, 0, &point) == SF2_ANIM_RANGE);
    assert(sf2_anim_next(&cursor, &frame) == SF2_ANIM_OK);
    assert(frame.point_count == 1 && frame.source_flags == 5);
    assert(sf2_anim_point(&frame, 0, &point) == SF2_ANIM_OK);
    memcpy(words, &point, sizeof(words));
    assert(words[0] == 0x3f800000 && words[1] == 0x80000000 &&
           words[2] == 0x7fc12345);
    assert(sf2_anim_next(&cursor, &frame) == SF2_ANIM_END);
    assert(sf2_anim_next(&cursor, &frame) == SF2_ANIM_END);
    assert(sf2_anim_frame(&anim, 2, &frame) == SF2_ANIM_RANGE);
    assert(sf2_anim_end_frame(&anim, 0) == 1);
    assert(sf2_anim_end_frame(&anim, 9) == 9);
    memset(&point, 0x5a, sizeof(point));
    assert(sf2_anim_decode(&anim, &point, 0) == SF2_ANIM_RANGE);
    memcpy(words, &point, sizeof(words));
    assert(words[0] == 0x5a5a5a5a); /* No partial output on small buffer. */
    assert(sf2_anim_decode(&anim, &point, 1) == SF2_ANIM_OK);
    put32(bytes + 18, 0x7fa12345); /* Signalling NaN: sign only changes. */
    assert(sf2_anim_point(&frame, 0, &point) == SF2_ANIM_OK);
    memcpy(words, &point, sizeof(words));
    assert(words[1] == 0xffa12345);
    for (size_t i = 0; i < 26; ++i)
        assert(sf2_anim_open(&anim, bytes, i) != SF2_ANIM_OK);
    put32(bytes + 10, UINT32_MAX);
    assert(sf2_anim_open(&anim, bytes, 26) == SF2_ANIM_TRUNCATED);
    put32(bytes, UINT32_MAX);
    assert(sf2_anim_open(&anim, bytes, 26) == SF2_ANIM_TRUNCATED);
    put32(bytes, 0);
    assert(sf2_anim_open(&anim, bytes, 4) == SF2_ANIM_OK);
    assert(sf2_anim_end_frame(&anim, 0) == 255); /* Original byte underflow. */
    assert(sf2_anim_decode(&anim, NULL, 0) == SF2_ANIM_OK);
    assert(sf2_anim_open(&anim, bytes, 5) == SF2_ANIM_FORMAT);
    assert(sf2_anim_open(&anim, NULL, 0) == SF2_ANIM_ARGUMENT);
    assert(anim.data == NULL && anim.frame_count == 0);
    assert(sf2_anim_open(NULL, bytes, 4) == SF2_ANIM_ARGUMENT);
    assert(sf2_anim_frame(NULL, 0, &frame) == SF2_ANIM_ARGUMENT);

    /* Deterministic malformed-input coverage with ASan/UBSan enabled. */
    uint8_t fuzz[256];
    uint32_t random = 0x1938;
    for (unsigned trial = 0; trial < 20000; ++trial) {
        for (size_t i = 0; i < sizeof(fuzz); ++i) {
            random = random * 1664525u + 1013904223u;
            fuzz[i] = (uint8_t)(random >> 24);
        }
        size_t length = random % sizeof(fuzz);
        if (trial % 2 == 0) put32(fuzz, trial % 8);
        (void)sf2_anim_open(&anim, fuzz, length);
    }

    assert(argc == 2);
    FILE *file = fopen(argv[1], "rb");
    assert(file);
    assert(fseek(file, 0, SEEK_END) == 0);
    long length = ftell(file);
    assert(length > 0 && fseek(file, 0, SEEK_SET) == 0);
    uint8_t *original = malloc((size_t)length + 1);
    assert(original && fread(original + 1, 1, (size_t)length, file) == (size_t)length);
    assert(fclose(file) == 0);
    for (size_t i = 0; i < (size_t)length; ++i)
        assert(sf2_anim_open(&anim, original + 1, i) != SF2_ANIM_OK);
    assert(sf2_anim_open(&anim, original + 1, (size_t)length) == SF2_ANIM_OK);
    assert(anim.frame_count == 79 && anim.point_count == 79 * 67);
    Sf2Vec3 *decoded = malloc((size_t)anim.point_count * sizeof(*decoded));
    assert(decoded && sf2_anim_decode(&anim, decoded, anim.point_count) == SF2_ANIM_OK);
    assert(decoded[0].x == -382.12353515625f && decoded[0].y == -220.2433624267578f);
    free(decoded);
    free(original);
    puts("animation: real-data truncations, malformed input and float bits passed");
    return 0;
}
