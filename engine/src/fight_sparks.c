#include "sf2/fight_sparks.h"
#include "sf2/arctan.h"
#include "sf2/random.h"
#include "sf2/sine.h"
#include <math.h>
#include <string.h>

_Static_assert(sizeof(Sf2FightSpark) == 132, "spark layout");
_Static_assert(sizeof(Sf2FightDrops) == 116, "drops layout");

void sf2_fight_spark_init(Sf2FightSpark *spark) {
    if (spark) memset(spark, 0, sizeof(*spark));
}

int sf2_fight_spark_start(Sf2FightSpark *s, uint32_t clip, uint32_t frames, float delay, const Sf2Vec3 *point,
                          const Sf2Vec3 *direction, float scale) {
    if (!s || !point || !direction || !frames) return 1;
    /* 4a21bdc4 with the axis (1, 0) of 0x4a905c84. */
    const float along = direction->y * 0.0f + direction->x * 1.0f, across = direction->x * 0.0f - direction->y * 1.0f;
    const float one = 1.0f / sqrtf(along * along + across * across);
    s->angle = sf2_arctan2f(across * one, along * one) * 57.2957801818847656f;
    s->x = point->x;
    s->y = point->y;
    s->scale = scale;
    s->visible = 1u;
    s->playing = 1u;
    int full = 0;
    if (s->run_count == SF2_SPARK_RUNS) {
        memmove(s->runs, s->runs + 1, sizeof(s->runs[0]) * (SF2_SPARK_RUNS - 1u));
        --s->run_count;
        full = 1;
    }
    const float whole = (float)frames * delay;
    s->runs[s->run_count++] = (Sf2FightSparkRun){clip, frames, 0u, 0u, 0.0f, whole == 0.0f ? 1.1920928955078125e-07f : whole};
    return full;
}

void sf2_fight_spark_tick(Sf2FightSpark *s, float seconds) {
    if (!s) return;
    uint32_t kept = 0u;
    for (uint32_t i = 0u; i < s->run_count; ++i) {
        Sf2FightSparkRun r = s->runs[i];
        if (r.started) r.elapsed += seconds;                    /* 4a019970: the first tick only starts the clock */
        r.started = 1u;
        const float least = r.duration > 1.1920928955078125e-07f ? r.duration : 1.1920928955078125e-07f;
        float t = r.elapsed / least;
        t = t < 1.0f ? t : 1.0f;
        t = t > 0.0f ? t : 0.0f;
        for (; r.next < r.frames; ++r.next) {                   /* split times of 4a0221a0 */
            const float split = ((float)r.next * (r.duration / (float)r.frames)) / r.duration;
            if (!(split <= t)) break;
            s->clip = r.clip;
            s->frame = r.next + 1u;
        }
        if (r.elapsed >= r.duration) continue;
        s->runs[kept++] = r;
    }
    s->run_count = kept;
}

void sf2_fight_spark_settle(Sf2FightSpark *s) {
    if (!s || !s->playing || s->run_count) return;
    s->visible = 0u;
    s->playing = 0u;
}

void sf2_fight_spark_place(const Sf2FightSpark *s, float across, float up, float out[2]) {
    if (!s || !out) return;
    const float turn = -s->angle * 0.0174532925f, sine = sf2_sine(turn), cosine = sf2_sine(turn + 1.57079633f);
    out[0] = s->x + s->scale * (across * cosine - up * sine);
    out[1] = s->y + s->scale * (across * sine + up * cosine);
}

void sf2_fight_drops_init(Sf2FightDrops *d) {
    if (d) memset(d, 0, sizeof(*d));
}

void sf2_fight_drops_ask(Sf2FightDrops *d, const Sf2Vec3 *point, const Sf2Vec3 *impulse) {
    if (!d || !point || !impulse) return;
    d->point = *point;
    d->impulse = *impulse;
    d->asked = 1u;
}

void sf2_fight_drops_step(Sf2FightDrops *d) {
    if (!d || !d->count) return;
    for (uint32_t i = 0u; i < d->count; ++i) {                  /* 4a4aa6a8 */
        Sf2FightDrop *p = &d->drops[i];
        p->x += p->speed_x;
        p->y += p->speed_y;
        p->speed_y += 0.2f;
        const float turned = (float)sf2_arctan((double)(-p->speed_y / p->speed_x));
        p->angle = (float)((double)turned / 3.14159265358979311600 * 180.0 - (p->speed_x >= 0.0f ? 90.0 : -90.0) + 180.0);
    }
    if (d->age > SF2_DROP_FRAMES) d->count = 0u;
    ++d->age;
}

/* 4a20f008(state, low, high) / 10: whole numbers. */
static float tenth(uint32_t *state, int32_t low, int32_t high) {
    return (float)(((int32_t)sf2_random_scaled(state, (uint32_t)(high - low)) + low) / 10);
}

void sf2_fight_drops_release(Sf2FightDrops *d, uint32_t *random_state) {
    if (!d || !random_state || !d->asked) return;
    for (uint32_t i = 0u; i < SF2_FIGHT_DROPS; ++i) {
        Sf2FightDrop *p = &d->drops[i];
        /* 4a196870: the node of a drop draws three parts of a colour that is never shown. */
        for (uint32_t k = 0u; k < 3u; ++k) (void)sf2_random_scaled(random_state, 150u);
        p->speed_x = d->impulse.x / 200.0f;
        p->speed_x += tenth(random_state, -40, 40);
        p->speed_y = d->impulse.y / 200.0f;
        p->speed_y += tenth(random_state, -60, 20);
        p->x = d->point.x;
        p->y = d->point.y;
        p->angle = 0.0f;
    }
    d->count = SF2_FIGHT_DROPS;
    d->age = 0;
    d->asked = 0u;
}
