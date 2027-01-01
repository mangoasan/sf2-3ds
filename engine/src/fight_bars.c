#include "sf2/fight_bars.h"

_Static_assert(sizeof(Sf2FightBarChild) == 12, "child layout");
_Static_assert(sizeof(Sf2FightBar) == 76, "bar layout");

/* 4a3fd1a8 / 4a3fd534 for a bar of one section: the section is always the
 * first, so the child is never hidden for good nor tinted. */
static void place(const Sf2FightBar *bar, Sf2FightBarChild *child, float value, float *stored) {
    if (value < 0.0f) value = 0.0f;                     /* vcmpe; vmovpl: NaN passes */
    const float section = 0.0f;                          /* vcvt.f32.s32 of section - 1 */
    child->visible = 1u;                                 /* slot 0x90: 0, then 1 */
    child->scale_x = (value - section * bar->per_bar) * bar->length / bar->per_bar;
    child->position_x = bar->offset + bar->width * 0.5f; /* vmla: two roundings */
    *stored = value;
}

int sf2_fight_bar_init(Sf2FightBar *bar, float health, float width, float length, float offset) {
    if (!bar || !(health - health == 0.0f)) return SF2_FIGHT_BAR_INVALID;
    const Sf2FightBar zero = {0};
    *bar = zero;
    bar->width = width;
    bar->length = length;
    bar->offset = offset;
    bar->per_bar = health <= 1.0f ? 1.0f : health;
    bar->target = health;
    bar->trail_target = health;
    bar->trail.visible = 1u;
    bar->full.visible = 1u;
    return SF2_FIGHT_BAR_OK;
}

int sf2_fight_bar_reset(Sf2FightBar *bar, float health) {
    if (!bar) return SF2_FIGHT_BAR_INVALID;
    bar->frames = 0;                                     /* 4a3fd520 */
    bar->target = health;
    place(bar, &bar->full, health, &bar->shown);
    bar->trail_frames = 0;                               /* 4a3fd8a8 */
    bar->trail_target = health;
    place(bar, &bar->trail, health, &bar->trail_shown);
    return SF2_FIGHT_BAR_OK;
}

int sf2_fight_bar_update(Sf2FightBar *bar, float health, float minimum, uint32_t factor) {
    if (!bar) return SF2_FIGHT_BAR_INVALID;
    if (!bar->frozen) {
        if (health > 0.0f && health < minimum) health = minimum;
        const float change = health - bar->target;
        if (change != 0.0f) {
            if (change > 0.0f) {                         /* healed: both follow */
                bar->target = health;
                bar->trail_target = health;
                bar->frames = 10;
                bar->trail_frames = 30;
            } else {                                     /* hurt, or NaN */
                bar->target = health;
                bar->frames = 10;
                bar->delay = change > -0.01f ? 1.0f : 60.0f;
            }
        }
    }
    if (bar->target != bar->shown) {
        float value = bar->target;
        if (bar->frames > 0) value = bar->shown + (bar->target - bar->shown) / (float)bar->frames;
        place(bar, &bar->full, value, &bar->shown);
        bar->frames -= 1;
    }
    if (bar->trail_shown != bar->trail_target) {
        float value = bar->trail_target;
        if (bar->trail_frames > 0)
            value = bar->trail_shown + (bar->trail_target - bar->trail_shown) / (float)bar->trail_frames;
        place(bar, &bar->trail, value, &bar->trail_shown);
        bar->trail_frames -= 1;
    }
    const float step = 1.0f / (float)factor;
    bar->speed = step;
    if (bar->delay > 0.0f) {
        bar->delay -= step;
        if (bar->delay <= 0.0f) {
            bar->trail_frames = 30;
            bar->trail_target = bar->target;
        }
    }
    return SF2_FIGHT_BAR_OK;
}

void sf2_fight_bar_corners(const Sf2FightBarChild *child, float slope, float height, float out[8]) {
    if (!child || !out) return;
    const float half = height * 0.5f;
    for (unsigned k = 0; k < 4u; ++k) {
        const float x = (float)(k & 1u) - 1.0f, y = (float)(k >> 1) * height - half;
        out[2u * k] = child->position_x + child->scale_x * x + slope * y;
        out[2u * k + 1u] = y;
    }
}
