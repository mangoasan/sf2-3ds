#include "sf2/fight_camera.h"
#include "sf2/sine.h"
#include <math.h>
#include <string.h>

_Static_assert(sizeof(Sf2FightScene) == 40, "scene layout");
_Static_assert(sizeof(Sf2FightHitShake) == 24, "shake layout");
_Static_assert(sizeof(Sf2FightCamera) == 124, "camera layout");

static uint32_t bits(float f) { uint32_t b; memcpy(&b, &f, 4); return b; }
static float value(uint32_t b) { float f; memcpy(&f, &b, 4); return f; }

void sf2_fight_scene_init(Sf2FightScene *s, float width, float height, float floor, float screen_width, float screen_height) {
    if (!s) return;
    s->width = width;
    s->height = height;
    s->floor = floor;
    s->binding = 100.0f;
    s->delta = 50.0f;
    s->max_width = 1100.0f;
    s->unit = screen_height / height;
    s->view_width = screen_width / s->unit;
    s->min_scale = s->view_width / width;
    s->lift = (height * 0.5f - floor) * 0.5f;
}

static void put(Sf2CameraMotion *m, Sf2Vec3 v) {
    m->current[0] = bits(v.x);
    m->current[1] = bits(v.y);
    m->current[2] = bits(v.z);
}

void sf2_fight_camera_init(Sf2FightCamera *c, const Sf2Vec3 *centre) {
    if (!c || !centre) return;
    const Sf2FightCamera zero = {0};
    *c = zero;
    put(&c->target, *centre);
    put(&c->camera, *centre);
    memcpy(c->target.previous, c->target.current, sizeof(c->target.current));
    memcpy(c->camera.previous, c->camera.current, sizeof(c->camera.current));
    c->scale = 1.0f;
}

void sf2_fight_camera_shake(Sf2FightCamera *c, const Sf2FightHitShake *shake) {
    if (!c || !shake) return;
    c->shake = *shake;
    c->pause_active = 1u;
    c->effect_active = 1u;
    c->pause_left = (float)shake->pause_time;
    c->effect_left = (float)shake->effect_time;
    c->effect_total = (float)shake->effect_time;
}

/* 4a4a9868 without its layers. */
static void aim(Sf2FightCamera *c, const Sf2FightScene *s, Sf2Vec3 first, Sf2Vec3 second, float pivot_x) {
    float x = s->width * 0.5f - value(c->camera.current[0]);
    const float dy = second.y - first.y, dx = second.x - first.x;
    const float apart = sqrtf(dy * dy + dx * dx);                       /* 4a21bd78 */
    float scale = s->view_width / (apart + 300.0f);
    if (scale > 1.0f) scale = 1.0f;
    const float most = s->max_width > 0.0f ? s->max_width / s->width : 1.0f;
    const float least = s->min_scale / most;
    if (least > scale) {                                                /* too far apart: keep the player in sight */
        scale = least;
        const float half = s->view_width / least * 0.5f;
        float from = x + (pivot_x - s->width * 0.5f);
        if (from > 0.0f ? s->binding + from > half : half < s->binding - from) {
            const float side = from > 0.0f ? -1.0f : 1.0f;
            if (!(from > 0.0f)) from = -from;
            x = x + side * ((from - half) + s->binding);
        }
    }
    if (scale < s->min_scale) scale = s->min_scale;
    float edge = scale * (s->width - s->delta) * 0.5f - s->view_width * 0.5f;
    x = scale * x;
    if (!(edge >= (x < 0.0f ? -x : x))) x = x < 0.0f ? -edge : edge;
    c->scale = scale;
    c->x = x;
}

void sf2_fight_camera_step(Sf2FightCamera *c, const Sf2FightScene *s, const Sf2Vec3 *one, const Sf2Vec3 *two, float pivot_x, float hud_scale) {
    if (!c || !s || !one || !two) return;
    const Sf2Vec3 first = *one, second = *two;
    if (c->pause_active) {
        if (c->pause_left <= 0.0f) c->pause_active = 0u;
        c->pause_left -= 1.0f;
    }
    if (c->effect_active) {
        if (c->effect_left <= 0.0f) {
            c->effect_total = 0.0f;
            c->effect_active = 0u;
        }
        c->effect_left -= 1.0f;
    }
    memcpy(c->target.previous, c->target.current, sizeof(c->target.current));       /* 4a48c488 */
    const Sf2Vec3 d = {(second.x - first.x) * 0.5f, (second.y - first.y) * 0.5f, (second.z - first.z) * 0.5f};
    put(&c->target, (Sf2Vec3){first.x + d.x, first.y + d.y, first.z + d.z});         /* 4a4959c8 */
    const Sf2CameraFollow follow = {&c->target, &c->camera, 1u, {0u, 0u, 0u}};
    (void)sf2_camera_follow_step(&follow);                                          /* 4a3f0730 */
    aim(c, s, first, second, pivot_x);
    if (c->effect_active) {
        const float total = c->effect_total, gone = total - c->effect_left;
        const float left = total - gone;
        c->shake_x = sf2_sine(gone * c->shake.frequency_x) * c->shake.amplitude_x * left / total * hud_scale;
        c->shake_y = left * (sf2_sine(gone * c->shake.frequency_y) * c->shake.amplitude_y) / total * hud_scale;
    }
}

void sf2_fight_camera_layer(const Sf2FightCamera *c, const Sf2FightScene *s, float factor, uint32_t scales, Sf2FightLayerPlace *out) {
    if (!c || !s || !out) return;
    out->scale = scales ? c->scale : 1.0f;
    out->y = scales ? 0.0f : (1.0f - c->scale) * s->lift;
    out->x = c->x * factor;
}
