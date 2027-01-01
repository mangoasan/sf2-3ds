#include "sf2/camera_follow.h"
#include <assert.h>
#include <string.h>

int main(void) {
    Sf2CameraMotion camera = {{0,0,0},{0,0,0},0,0,{0xa5,0x5a,0xc3}};
    Sf2CameraMotion target = {{0x42c80000,0,0x7f800001},{0x42c80000,0,0xff800001},0,255,{1,2,3}};
    Sf2CameraFollow follow = {&target,&camera,255,{4,5,6}};
    Sf2CameraMotion saved = camera, input = target;
    assert(sf2_camera_follow_step(NULL) == SF2_ANIM_ARGUMENT);
    assert(sf2_camera_integrate(NULL,0) == SF2_ANIM_ARGUMENT);
    follow.target = NULL;
    assert(sf2_camera_follow_step(&follow) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&saved,&camera,sizeof camera) == 0);
    follow.enabled = 0; follow.camera = NULL;
    assert(sf2_camera_follow_step(&follow) == SF2_ANIM_OK);
    follow.enabled = 1; follow.target = &target;
    assert(sf2_camera_follow_step(&follow) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&saved,&camera,sizeof camera) == 0);
    follow.enabled = 1; follow.camera = &camera; follow.target = &camera;
    assert(sf2_camera_follow_step(&follow) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&saved,&camera,sizeof camera) == 0);
    follow.target = &target;
    assert(sf2_camera_follow_step(&follow) == SF2_ANIM_OK);
    assert(camera.current[0] == 0x41700001u); /* 100 * binary32 0.15 */
    assert(camera.current[1] == 0 && camera.current[2] == 0);
    assert(memcmp(&input,&target,sizeof target) == 0);
    assert(camera.reserved[0] == 0xa5 && camera.reserved[2] == 0xc3);
    camera = (Sf2CameraMotion){{0x3f800000,0x40000000,0x40400000},{0,0,0},0x3f000000,2,{0,0,0}};
    assert(sf2_camera_integrate(&camera,0x40000000) == SF2_ANIM_OK);
    assert(camera.current[0] == 0x3fc00000 && camera.current[1] == 0x40a00000 && camera.current[2] == 0x40900000);
    assert(camera.previous[0] == 0x3f800000 && camera.previous[1] == 0x40000000 && camera.previous[2] == 0x40400000);
    return 0;
}
