#include "sf2/animation.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv)
{
    assert(argc == 2);
    FILE *file = fopen(argv[1], "rb");
    assert(file && fseek(file, 0, SEEK_END) == 0);
    long size = ftell(file);
    assert(size > 0 && fseek(file, 0, SEEK_SET) == 0);
    uint8_t *data = malloc((size_t)size);
    assert(data && fread(data, 1, (size_t)size, file) == (size_t)size);
    assert(fclose(file) == 0);
    Sf2Animation animation;
    assert(sf2_anim_open(&animation, data, (size_t)size) == SF2_ANIM_OK);
    Sf2Vec3 *points = malloc(81 * 67 * sizeof(*points));
    assert(points);
    memset(points, 0xa5, 81 * 67 * sizeof(*points));
    Sf2AnimWorking work;
    assert(sf2_anim_prepare_new(&work, &animation, 0, 78, points, 1) == SF2_ANIM_RANGE);
    assert(((uint8_t *)points)[0] == 0xa5 && !work.points);
    assert(sf2_anim_prepare_new(&work, &animation, 0, 78, points, 81 * 67) == SF2_ANIM_OK);
    assert(work.frame_count == 81 && work.node_count == 67);
    for (size_t i = 0; i < 2 * 67 * sizeof(*points); ++i) assert(((uint8_t *)points)[i] == 0);
    Sf2AnimFrame frame;
    Sf2Vec3 first;
    assert(sf2_anim_frame(&animation, 0, &frame) == SF2_ANIM_OK);
    assert(sf2_anim_point(&frame, 0, &first) == SF2_ANIM_OK);
    assert(memcmp(&first, points + 2 * 67, sizeof(first)) == 0);
    assert(sf2_anim_prepare_new(&work, &animation, 79, 78, points, 81 * 67) == SF2_ANIM_RANGE);
    assert(sf2_anim_prepare_new(&work, &animation, 0, 79, points, 81 * 67) == SF2_ANIM_RANGE);
    Sf2Vec3 curve[21];
    assert(sf2_anim_curve(points + 2 * 67, points + 3 * 67, points + 4 * 67, 21, curve, 21) == SF2_ANIM_OK);
    assert(sf2_anim_curve(points, points, points, 0, curve, 21) == SF2_ANIM_RANGE);
    assert(sf2_anim_curve(points, points, points, 21, curve, 20) == SF2_ANIM_RANGE);
    free(points); free(data);
    puts("working frames: bounds, zero service frames and curve capacities passed");
    return 0;
}
