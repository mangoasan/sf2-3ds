#include "sf2/camera_caller.h"
#include <assert.h>
#include <string.h>

int main(void) {
    Sf2CameraModel a = {{{0x41200000u, 0x41a00000u, 0x41f00000u}, {0}, 0, 0, {0}}};
    Sf2CameraModel b = {{{0x41f00000u, 0x42200000u, 0x42480000u}, {0}, 0, 0, {0}}};
    Sf2CameraRenderer renderer = {&a, &b};
    Sf2CameraView view = {&renderer};
    Sf2CameraMotion target = {{0x3f800000u, 0x40000000u, 0x40400000u}, {0}, 0, 0, {0}};
    Sf2CameraMotion camera = {{0}, {0}, 0, 0, {0}};
    Sf2CameraCaller caller = {&target, &camera, &view, 1, {0x5a, 0xc3, 0x69}};
    assert(sf2_camera_caller_step(&caller) == SF2_ANIM_OK);
    assert(target.previous[0] == 0x3f800000u && target.previous[1] == 0x40000000u);
    assert(target.previous[2] == 0x40400000u && target.current[0] == 0x41a00000u);
    assert(target.current[1] == 0x41f00000u && target.current[2] == 0x42200000u);
    /* The next step reads caller mutations; shared model identity still runs math. */
    renderer.second = &a;
    a.motion.current[0] = 0x42c80000u;
    assert(sf2_camera_caller_step(&caller) == SF2_ANIM_OK);
    assert(target.current[0] == 0x42c80000u && target.previous[0] == 0x41a00000u);
    /* Missing either model keeps current but still copies history and follows. */
    renderer.first = NULL;
    Sf2CameraMotion old = target;
    assert(sf2_camera_caller_step(&caller) == SF2_ANIM_OK);
    assert(memcmp(target.current,old.current,sizeof(target.current)) == 0);
    assert(memcmp(target.current,target.previous,sizeof(target.current)) == 0);
    Sf2CameraMotion saved_camera = camera;
    old = target;
    caller.view = NULL;
    assert(sf2_camera_caller_step(&caller) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&old,&target,sizeof(old)) == 0);
    assert(memcmp(&saved_camera,&camera,sizeof(camera)) == 0);
    caller.view = &view; view.renderer = NULL;
    assert(sf2_camera_caller_step(&caller) == SF2_ANIM_ARGUMENT);
    view.renderer = &renderer; caller.camera = &target;
    assert(sf2_camera_caller_step(&caller) == SF2_ANIM_ARGUMENT);
    caller.camera = &camera; caller.target = NULL;
    assert(sf2_camera_caller_step(&caller) == SF2_ANIM_ARGUMENT);
    caller.target = &target; caller.camera = NULL;
    assert(sf2_camera_caller_step(&caller) == SF2_ANIM_ARGUMENT);
    assert(memcmp(&old,&target,sizeof(old)) == 0);
    caller.enabled = 0; caller.view = NULL; caller.target = NULL;
    assert(sf2_camera_caller_step(&caller) == SF2_ANIM_OK);
    assert(sf2_camera_caller_step(NULL) == SF2_ANIM_ARGUMENT);
    return 0;
}
