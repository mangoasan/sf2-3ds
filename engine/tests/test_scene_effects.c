#include "sf2/scene_effects.h"
#include "sf2/sine.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
int main(void) {
    static const Sf2ScenePoint fade[2] = {{1.1f, 25.0f, -1.0f, -34.6409f, 1224.9924f}, {3.5f, 100.0f, 1.0f, -12.4643f, -55.3584f}};
    static const Sf2ScenePoint line[1] = {{1.0f, 0.0f, 0.0f, 8.0f, 1.0f}};
    Sf2ScenePicture p;
    memset(&p, 0, sizeof(p));
    p.opacity = (Sf2SceneTrack){fade, 2u, 0u, 0.0f};
    p.across = (Sf2SceneTrack){line, 1u, 0u, 0.0f};
    p.base_x = -328.0f;
    p.speed_y = 10.0f;
    p.bounds_y = (Sf2SceneBounds){1u, -50.0f, 100.0f};
    unsigned low = 255u, high = 0u;
    for (int i = 0; i < 600; ++i) {
        sf2_scene_picture_update(&p, 1.0f);
        if (p.alpha < low) low = p.alpha;
        if (p.alpha > high) high = p.alpha;
        assert(p.x >= -327.0f && p.x <= -319.0f && p.y <= 110.0f);
    }
    assert(low < 80u && high > 240u);
    sf2_scene_picture_update(0, 1.0f);
    Sf2SceneParticleRules r;
    memset(&r, 0, sizeof(r));
    r.rate = 2.0f;
    r.duration = -1.0f;
    r.capacity = 300u;
    r.spread_x = 750.0f;
    r.life[0] = 12.0f; r.life[1] = 1.0f;
    r.angle[0] = -60.0f; r.speed[0] = 70.0f;
    r.start_size[0] = 20.0f; r.start_size[1] = 5.0f; r.end_size[0] = 23.0f;
    for (int k = 0; k < 4; ++k) r.start_colour[k] = r.end_colour[k] = 1.0f;
    r.waves[0].size[0] = 40.0f; r.waves[0].frequency[0] = 0.25f;
    static Sf2SceneParticle room[32];
    Sf2SceneParticles all;
    uint64_t random = 1u;
    sf2_scene_particles_init(&all, &r, room, 32u);
    sf2_scene_particles_update(&all, 1.0f, &random);
    assert(all.count >= 9u && !all.warm);
    for (int i = 0; i < 3000; ++i) sf2_scene_particles_update(&all, 1.0f, &random);
    assert(all.count >= 22u && all.count <= 27u && !all.refused && room[0].shown[3] == 255u && room[0].y < 0.0f);
    float at[8];
    sf2_scene_particle_corners(&room[0], at);
    assert(fabsf(hypotf(at[2] - at[0], at[3] - at[1]) - room[0].size) < 1.0e-2f);
    sf2_scene_particles_init(&all, &r, room, 4u);
    sf2_scene_particles_update(&all, 1.0f, &random);
    assert(all.count == 4u && all.refused);
    r.duration = 1.0f;
    sf2_scene_particles_init(&all, &r, room, 32u);
    for (int i = 0; i < 1500; ++i) sf2_scene_particles_update(&all, 1.0f, &random);
    assert(!all.count && !all.active);
    for (int k = 0; k < 3; ++k) r.waves[k] = (Sf2SceneWaveRules){{0.0f, 0.0f}, {0.0f, 0.0f}, {0.0f, 0.0f}, {0.0f, 0.0f}, 0.0f, 0.0f};
    r.duration = -1.0f;
    r.start_spin[0] = 90.0f;
    sf2_scene_particles_init(&all, &r, room, 32u);                  /* without waves */
    sf2_scene_particles_update(&all, 1.0f, &random);
    assert(all.count && room[0].shift_x == 0.0f && room[0].shift_y == 0.0f && room[0].waves[0].offset == 0.0f && room[0].angle < 0.0f);
    Sf2SceneSequence q;
    sf2_scene_sequence_init(&q, 13u, 3.0f, 11.0f, 0.0f);
    assert(q.length == 40.0f && !q.shown);
    q.place.speed_x = 1.25f;
    for (int i = 0; i < 24; ++i) sf2_scene_sequence_update(&q, 1.0f);
    assert(q.shown > 8u && q.shown < 13u && q.place.x == 30.0f);
    for (int i = 0; i < 600; ++i) sf2_scene_sequence_update(&q, 0.25f);
    assert(q.shown == 12u && q.at < q.length);                      /* it stays on the last one */
    sf2_scene_sequence_init(&q, 4u, 2.0f, 0.0f, 5.0f);              /* with a rest */
    for (int i = 0; i < 200; ++i) {
        sf2_scene_sequence_update(&q, 1.0f);
        assert(q.rest < q.pause);
    }
    sf2_scene_sequence_update(&q, 100.0f);
    sf2_scene_sequence_init(&q, 0u, 2.0f, 0.0f, 0.0f);
    sf2_scene_sequence_update(&q, 1.0f);
    sf2_scene_sequence_update(0, 1.0f);
    sf2_scene_particles_init(&all, 0, 0, 4u);
    sf2_scene_particles_update(&all, 1.0f, &random);
    assert(fabs(sf2_sine_double(100.0) + 0.5063656411097588) < 1e-15 && fabsf(sf2_cosine(3.0f) + 0.98999250f) < 1e-6f);
    puts("test_scene_effects: PASS");
}
