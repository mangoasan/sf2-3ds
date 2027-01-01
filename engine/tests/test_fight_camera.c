#include "sf2/fight_camera.h"
#include <assert.h>
#include <stdio.h>
int main(void) {
    Sf2FightScene scene;
    Sf2FightCamera camera;
    Sf2FightLayerPlace far_layer, near_layer;
    const Sf2FightHitShake shake = {5.0f, 15.0f, 1.1f, 1.0f, 60, 90};
    const Sf2Vec3 centre = {968.0f, -94.0f, 0.0f}, a = {868.0f, -94.0f, 0.0f}, b = {1068.0f, -94.0f, 0.0f}, wall = {1900.0f, -94.0f, 0.0f};
    sf2_fight_scene_init(&scene, 1936.0f, 512.0f, 80.0f, 400.0f, 240.0f);
    assert(scene.lift == 88.0f && scene.view_width > 853.0f && scene.min_scale > 0.44f);
    sf2_fight_camera_init(&camera, &centre);
    sf2_fight_camera_step(&camera, &scene, &a, &b, 868.0f, 0.3125f);
    assert(camera.scale == 1.0f && camera.x == 0.0f && !camera.pause_active);
    sf2_fight_camera_shake(&camera, &shake);
    unsigned standing = 0u;
    for (int i = 0; i < 200; ++i) { sf2_fight_camera_step(&camera, &scene, &a, &b, 868.0f, 0.3125f); standing += camera.pause_active; }
    assert(standing == 60u && !camera.effect_active);
    for (int i = 0; i < 200; ++i) sf2_fight_camera_step(&camera, &scene, &a, &wall, 868.0f, 0.3125f);
    assert(camera.scale < 0.8f && camera.x < 0.0f);
    sf2_fight_camera_layer(&camera, &scene, 0.1f, 0u, &far_layer);
    sf2_fight_camera_layer(&camera, &scene, 1.0f, 1u, &near_layer);
    assert(far_layer.scale == 1.0f && far_layer.y > 0.0f && near_layer.x == camera.x && near_layer.y == 0.0f);
    sf2_fight_scene_init(0, 1.0f, 1.0f, 1.0f, 1.0f, 1.0f);
    sf2_fight_camera_init(0, &centre);
    sf2_fight_camera_shake(&camera, 0);
    sf2_fight_camera_step(0, &scene, &a, &b, 0.0f, 1.0f);
    sf2_fight_camera_layer(&camera, &scene, 1.0f, 1u, 0);
    puts("test_fight_camera: PASS");
}
