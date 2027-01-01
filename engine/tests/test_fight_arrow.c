#include "sf2/fight_arrow.h"
#include <assert.h>
#include <stdio.h>
int main(void) {
    Sf2FightScene scene;
    Sf2FightCamera camera;
    Sf2FightArrow arrow = {0, 0.0f, 0.0f, 0u};
    const Sf2Vec3 centre = {968.0f, -94.0f, 0.0f}, a = {868.0f, -94.0f, 0.0f}, b = {1068.0f, -94.0f, 0.0f};
    sf2_fight_scene_init(&scene, 1936.0f, 512.0f, 80.0f, 400.0f, 240.0f);
    sf2_fight_camera_init(&camera, &centre);
    sf2_fight_camera_step(&camera, &scene, &a, &b, 868.0f, 0.3125f);
    unsigned most = 0u;
    for (int i = 0; i < 400; ++i) {
        sf2_fight_arrow_step(&arrow, &camera, &scene, 868.0f, 120);
        if (arrow.alpha > most) most = arrow.alpha;
        assert(arrow.alpha >= 127u && arrow.frame <= 121);
    }
    assert(most == 255u && arrow.x == -100.0f && arrow.y == -186.0f);
    sf2_fight_arrow_step(0, &camera, &scene, 0.0f, 120);
    sf2_fight_arrow_step(&arrow, &camera, &scene, 0.0f, 0);
    puts("test_fight_arrow: PASS");
}
