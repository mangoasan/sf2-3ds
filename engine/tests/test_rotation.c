#include "sf2/rotation.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

int main(void)
{
    Sf2Vec3 point = {1,2,3}, pivot = {4,5,6}, before = point;
    assert(sf2_vec3_rotate_xy(NULL, 5, &pivot) == SF2_ANIM_ARGUMENT);
    assert(sf2_vec3_rotate_xy(&point, 5, NULL) == SF2_ANIM_ARGUMENT);
    assert(sf2_vec3_rotate_xy(&point, INFINITY, &pivot) == SF2_ANIM_RANGE);
    assert(sf2_vec3_rotate_xy(&point, -INFINITY, &pivot) == SF2_ANIM_RANGE);
    assert(sf2_vec3_rotate_xy(&point, NAN, &pivot) == SF2_ANIM_RANGE);
    assert(memcmp(&point, &before, sizeof(point)) == 0);
    assert(sf2_vec3_rotate_xy(&point, 5, &point) == SF2_ANIM_OK);
    assert(point.x == 0 && point.y == 0 && point.z == 3);
    puts("rotation: invalid arguments, nonfinite angles and pivot alias passed");
    return 0;
}
