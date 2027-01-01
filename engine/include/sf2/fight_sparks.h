#ifndef SF2_FIGHT_SPARKS_H
#define SF2_FIGHT_SPARKS_H
#include <stdint.h>
#include "sf2/animation.h"
#ifdef __cplusplus
extern "C" {
#endif
/* What a hit shows over the fighters. Places are in the space of the models (Y grows downwards);
 * angles are degrees of a node inside that mirrored space.
 *
 * The flash: the Triggers CriticalEffect, BlockEffect and HitEffect of moves.xml run a HitEffect
 * Action (4a4540a8 -> 4a496444 -> 4a4aa12c): one node turned along the stroke plays the pictures of
 * FileName once. A flash that starts while another one runs moves the node; both go on changing its
 * picture, in their order, as the action manager of the original runs them. */
enum { SF2_SPARK_RUNS = 4 };
typedef struct { uint32_t clip, frames, next, started; float elapsed, duration; } Sf2FightSparkRun;
typedef struct {
    Sf2FightSparkRun runs[SF2_SPARK_RUNS];
    uint32_t run_count;
    uint32_t playing;                   /* +0x7a0 of the view is set */
    uint32_t visible;
    uint32_t clip, frame;               /* picture of the node: frame 1..frames of clip, 0 before the first flash */
    float x, y, scale, angle;
} Sf2FightSpark;
void sf2_fight_spark_init(Sf2FightSpark *spark);
/* 4a4aa12c. frames: pictures of the clip; delay: seconds of one (Sf2HitEffectRequest.speed). Returns 1 when
 * more than SF2_SPARK_RUNS flashes run at once (the oldest one is dropped). */
int sf2_fight_spark_start(Sf2FightSpark *spark, uint32_t clip, uint32_t frames, float delay, const Sf2Vec3 *point,
                          const Sf2Vec3 *direction, float scale);
/* The action manager 4a0236b4: once per picture, also while the fight stands still, before the frame of the fight. */
void sf2_fight_spark_tick(Sf2FightSpark *spark, float seconds);
/* 4a4ab514, in every frame of the fight: hides the node when nothing runs. */
void sf2_fight_spark_settle(Sf2FightSpark *spark);
/* A point of the picture, right and up from its centre, in the space of the models (transform 4a02855c of the
 * node). The node stands in a mirrored space: on the screen the picture is upside down and then turned by -angle. */
void sf2_fight_spark_place(const Sf2FightSpark *spark, float across, float up, float out[2]);

/* The drops of a critical hit: asked for by 4a3f0e18, they leave the place of the hit when its pause ends. */
enum { SF2_FIGHT_DROPS = 4, SF2_DROP_FRAMES = 90 };
typedef struct { float x, y, speed_x, speed_y, angle; } Sf2FightDrop;
typedef struct {
    Sf2Vec3 point, impulse;             /* +0x12c, +0x138 */
    uint32_t asked;                     /* +0x148 */
    uint32_t count;
    int32_t age;                        /* +0x650 */
    Sf2FightDrop drops[SF2_FIGHT_DROPS];
} Sf2FightDrops;
void sf2_fight_drops_init(Sf2FightDrops *drops);
void sf2_fight_drops_ask(Sf2FightDrops *drops, const Sf2Vec3 *point, const Sf2Vec3 *impulse);
/* 4a4aa7b0, in every frame of the fight. */
void sf2_fight_drops_step(Sf2FightDrops *drops);
/* 4a4aa2e8, in the frame of the camera that ends the pause. random_state: the generator of the fight. */
void sf2_fight_drops_release(Sf2FightDrops *drops, uint32_t *random_state);
#ifdef __cplusplus
}
#endif
#endif
