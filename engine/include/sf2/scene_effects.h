#ifndef SF2_SCENE_EFFECTS_H
#define SF2_SCENE_EFFECTS_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* What moves in a location: pictures with oscillating place, angle and opacity (SimpleEffect of
 * params.xml), rows of pictures that move like them (Type Sequention) and particles (NewParticleEffect, ParticleEffect). 4a42c83c updates both in every frame of the fight,
 * never while it stands still. frames: 1 / 0x4a8f414c, so 1 at full speed and less in slow motion. */

/* One Point of params.xml as 4a18b618 keeps it: in it the value is a * (t + b)^2 + c, or t * b + c when a is 0. */
typedef struct { float period, value, a, b, c; } Sf2ScenePoint;
typedef struct { const Sf2ScenePoint *points; uint32_t count, at; float time; } Sf2SceneTrack;
typedef struct { uint32_t on; float low, high; } Sf2SceneBounds;
typedef struct {
    Sf2SceneTrack across, up, turn, opacity;    /* +0x20, +0x34, +0x6c, +0x58 */
    float speed_x, speed_y;                     /* +0x48, +0x4c: of one update, whatever its length */
    float base_x, base_y;                       /* +0x50, +0x54: X and Y of the file */
    Sf2SceneBounds bounds_x, bounds_y;          /* +0x80, +0x8c: a picture that leaves comes in on the other side */
    float x, y, angle;                          /* of the node */
    uint32_t alpha;                             /* 0..255 */
} Sf2ScenePicture;
/* 4a18a7a0 of Type 0 (Picture). */
void sf2_scene_picture_update(Sf2ScenePicture *picture, float frames);

/* SimpleEffect of Type Sequention (Type 1 of the object): a row of count pictures, one every speed frames of
 * the fight. The round of +0x98 and +0xa0 only hands time on to the animation, which nothing starts again:
 * shown stays at the last picture, as in the ARM code. The application shows the picture of the clock at instead, because the fires of
 * the game are seen to burn on (FightScene::turn). */
typedef struct {
    Sf2ScenePicture place;
    float length, pause, offset;                /* +0x9c: speed * count + 1, +0xa4, +0x10; all in frames */
    float duration;                             /* of the animation, seconds */
    uint32_t count;
    float at, rest;                             /* +0x98, +0xa0 */
    float elapsed;                              /* +0x24 of the animation */
    uint32_t next, shown;                       /* +0x34 of it; the picture on the screen */
    uint32_t fresh, begun;                      /* +0x28 of it; the first update was */
} Sf2SceneSequence;
/* 4a189adc, 4a0221a0. The caller fills in the place. */
void sf2_scene_sequence_init(Sf2SceneSequence *sequence, uint32_t count, float speed, float offset, float pause);
/* 4a18a7a0 of Type 1: the first update runs the offset too. */
void sf2_scene_sequence_update(Sf2SceneSequence *sequence, float frames);

/* A wave of 4a185ef8: two sines, each with a frequency (radians a second) and a size. */
typedef struct { float offset, frequency[2], size[2]; } Sf2SceneWave;
/* Settings of a wave: every value is base + share * spread, share from 0 to 1. Frequencies and offset times pi. */
typedef struct { float size[2], size_spread[2], frequency[2], frequency_spread[2], offset, offset_spread; } Sf2SceneWaveRules;
/* A particle file as the original parser 4a04dc70 leaves it: emitterType 0, no tiles, relative to its
 * layer (+0x28c is 1). Pairs are value and variance. A ParticleEffect has the same settings without waves (+0x28c is 2,
 * vtable 4a8a7a10): the waves of such rules are all nothing, and 4a051f04 draws it instead of 4a185ef8. */
typedef struct {
    float rate, duration;                       /* +0x260, +0x1dc: -1 for ever */
    uint32_t capacity;                          /* +0x264 */
    float spread_x, spread_y;                   /* +0x1e8, +0x1ec (+0x1e0, +0x1e4 are 0) */
    float life[2], angle[2], speed[2], radial[2], tangential[2];
    float start_size[2], end_size[2], start_spin[2], end_spin[2];
    float gravity_x, gravity_y;                 /* +0x104 */
    float start_colour[4], start_spread[4], end_colour[4], end_spread[4], middle_colour[4];
    Sf2SceneWaveRules waves[3];                 /* X, Y, rotation */
} Sf2SceneParticleRules;
typedef struct {
    float x, y, left, half;                     /* left: seconds to live */
    float size, size_step, spin, spin_step;
    float speed_x, speed_y, radial, tangential;
    float colour[4], first_step[4], middle[4], last_step[4];
    Sf2SceneWave waves[3];
    /* what 4a185ef8 draws */
    float shift_x, shift_y, angle;              /* radians, from right to up */
    uint8_t shown[4];
} Sf2SceneParticle;
typedef struct {
    const Sf2SceneParticleRules *rules;
    Sf2SceneParticle *particles;
    uint32_t capacity, count;                   /* of particles; the port refuses more than the caller has room for */
    uint32_t active, warm;
    float waiting, elapsed;                     /* +0x1bc, +0x100 */
    uint32_t refused;
} Sf2SceneParticles;
void sf2_scene_particles_init(Sf2SceneParticles *all, const Sf2SceneParticleRules *rules, Sf2SceneParticle *storage, uint32_t capacity);
/* 4a18a7a0 of Type 2 (Particles): the first update also runs 150 double ones, so that the air is full at once.
 * random: state of rand 4a7ab21c, one for every emitter. */
void sf2_scene_particles_update(Sf2SceneParticles *all, float frames, uint64_t *random);
/* 4a04d2a0. */
void sf2_scene_particles_step(Sf2SceneParticles *all, float seconds, uint64_t *random);
/* The corners of the square in the space of the layer: bottom left, bottom right, top left, top right. */
void sf2_scene_particle_corners(const Sf2SceneParticle *particle, float out[8]);
uint32_t sf2_scene_random(uint64_t *state);
#ifdef __cplusplus
}
#endif
#endif
