#ifndef SF2_FIGHT_CAMERA_H
#define SF2_FIGHT_CAMERA_H
#include "sf2/camera_follow.h"
#ifdef __cplusplus
extern "C" {
#endif
/* The camera of a fight: the part of 4a3f0938 that follows the fighters, shakes
 * the picture after a hit and moves the layers of the location (4a4a9868, 4a4aa840).
 *
 * The scene has its origin in the middle of the location, Y up, and its size in the
 * units of params.xml; one unit is screen_height / height pixels (4a4ac208). Model
 * coordinates grow downwards: a point (x, y) of a model is at x - width / 2,
 * height / 2 - floor - y of the layer of type 2. */
typedef struct {
    float width, height, floor;         /* params.xml: +0x38, +0x3c, +0x2c */
    float binding, delta, max_width;    /* CameraSettings BindingLength, MaxWidthDelta, MaxWidth */
    float view_width;                   /* +0x7b4: width of the screen in units */
    float min_scale;                    /* +0x7b8: the whole location is visible */
    float lift;                         /* +0x7b0 */
    float unit;                         /* +0x7ac: pixels of one unit at scale 1 */
} Sf2FightScene;

/* HitEffect of internalSettings.xml; times in frames. */
typedef struct { float amplitude_x, amplitude_y, frequency_x, frequency_y; int32_t pause_time, effect_time; } Sf2FightHitShake;

typedef struct {
    Sf2CameraMotion target, camera;     /* +0x174, +0x1b8 */
    uint32_t pause_active;              /* +0x210: the fight stands still (4a3f0660) */
    float pause_left;                   /* +0x214 */
    uint32_t effect_active;             /* +0x218 */
    float effect_left, effect_total;    /* +0x21c, +0x220 */
    Sf2FightHitShake shake;             /* the last one, *(+0x150) */
    float scale;                        /* +0x7a8 */
    float x;                            /* +0x7bc: shift of a layer with factor 1 */
    float shake_x, shake_y;             /* shift of the whole scene in pixels */
} Sf2FightCamera;

/* 4a4ac208. screen: size in pixels. */
void sf2_fight_scene_init(Sf2FightScene *scene, float width, float height, float floor, float screen_width, float screen_height);
/* Both at rest at the point between the places of the fighters in params.xml (4a3f04c0, 4a42a9cc). */
void sf2_fight_camera_init(Sf2FightCamera *camera, const Sf2Vec3 *centre);
/* 4a3f0660: 4a40fab0 calls it for a critical hit, a head hit that is not blocked, or a shock (4a40acf4). */
void sf2_fight_camera_shake(Sf2FightCamera *camera, const Sf2FightHitShake *shake);
/* 4a3f0938 without zoom Actions, blood and the arrow: once per frame, also while the fight stands still.
 * first, second: centres of mass; pivot_x: node NPivot of the player; hud_scale: 4a1c7ff8 (screen height / 768). */
void sf2_fight_camera_step(Sf2FightCamera *camera, const Sf2FightScene *scene, const Sf2Vec3 *first,
                           const Sf2Vec3 *second, float pivot_x, float hud_scale);

/* The end of 4a4a9868 for one layer: position and scale of its node. scales: Type 2 or Scaling="1". */
typedef struct { float x, y, scale; } Sf2FightLayerPlace;
void sf2_fight_camera_layer(const Sf2FightCamera *camera, const Sf2FightScene *scene, float factor, uint32_t scales, Sf2FightLayerPlace *out);
#ifdef __cplusplus
}
#endif
#endif
