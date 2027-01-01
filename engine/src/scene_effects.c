#include "sf2/scene_effects.h"
#include "sf2/sine.h"
#include <math.h>
#include <string.h>

_Static_assert(sizeof(Sf2ScenePoint) == 20, "point layout");
_Static_assert(sizeof(Sf2SceneParticleRules) == 300, "particle rules layout");
_Static_assert(sizeof(Sf2SceneParticle) == 188, "particle layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2ScenePicture) == 120, "picture layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2SceneSequence) == 168, "sequence layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2SceneParticles) == 36, "particles layout");

static float value_of(const Sf2ScenePoint *p, float time) {
    if (p->a != 0.0f) {
        const float t = time + p->b;
        return t * t * p->a + p->c;
    }
    return p->b * time + p->c;
}

static void advance(Sf2SceneTrack *t, float seconds) {
    t->time += seconds;
    while (t->points[t->at].period < t->time) {
        t->time -= t->points[t->at].period;
        if (++t->at >= t->count) t->at = 0u;
    }
}

/* A track without points is nothing, one that gives a place also counts its time. */
static float follow(Sf2SceneTrack *t, float seconds) {
    if (!t->count) {
        t->time += seconds;
        return 0.0f;
    }
    advance(t, seconds);
    return value_of(&t->points[t->at], t->time);
}

/* vcvt.u32.f32 of a value below 2^32. */
static uint32_t whole(float f) { return f >= 1.0f ? (uint32_t)f : 0u; }

static void wrap(const Sf2SceneBounds *b, float at, float *base) {
    if (!b->on) return;
    if (b->high < at) *base = b->low + (at - b->high);
    if (at < b->low) *base = b->high - (b->low - at);
}

void sf2_scene_picture_update(Sf2ScenePicture *p, float frames) {
    if (!p) return;
    const float seconds = frames * 0.0166666675f;
    p->base_x += p->speed_x;
    p->x = p->base_x + follow(&p->across, seconds);
    p->base_y += p->speed_y;
    p->y = p->base_y + follow(&p->up, seconds);
    if (p->turn.count) p->angle = follow(&p->turn, seconds);
    if (p->opacity.count) p->alpha = whole(follow(&p->opacity, seconds) * 2.54999995f) & 0xffu;
    wrap(&p->bounds_x, p->x, &p->base_x);
    wrap(&p->bounds_y, p->y, &p->base_y);
}

#define SMALLEST 1.1920929e-07f

void sf2_scene_sequence_init(Sf2SceneSequence *q, uint32_t count, float speed, float offset, float pause) {
    if (!q) return;
    memset(q, 0, sizeof(*q));
    q->count = count;
    q->length = 1.0f + speed * (float)count;
    q->offset = offset;
    q->pause = pause;
    q->duration = (float)count * (speed / 60.0f);
    if (q->duration == 0.0f) q->duration = SMALLEST;
    q->fresh = q->begun = 1u;
}

static void play(Sf2SceneSequence *q, float frames) {               /* 4a151758, 4a01bc90 */
    q->elapsed = q->fresh ? 0.0f : q->elapsed + frames * 0.0166666675f;
    q->fresh = 0u;
    float t = q->duration < SMALLEST ? q->elapsed * 8388608.0f : q->elapsed / q->duration;
    t = t >= 1.0f ? 1.0f : t > 0.0f ? t : 0.0f;
    const float one = q->duration / (float)q->count;
    while (q->next < q->count && (float)q->next * one / q->duration <= t) q->shown = q->next++;
}

/* The share of these frames that the animation gets; below 0: none, it rests. */
static float turn_round(Sf2SceneSequence *q, float frames) {
    const float all = q->length + q->pause;
    if (!(all > 0.0f)) return frames;
    for (;;) {
        if (all < frames) frames -= all * (float)(int32_t)(frames / all);
        if (q->rest == 0.0f) {
            q->at += frames;
            if (q->at < q->length) return frames;
            q->rest = (q->at - q->length) + q->rest;
            if (q->rest < q->pause) return q->length - ((q->at - frames) + 1.0e-05f);
        } else {
            q->rest += frames;
            if (q->rest < q->pause) return -1.0f;
        }
        frames = q->rest - q->pause;
        q->at = q->rest = 0.0f;
    }
}

void sf2_scene_sequence_update(Sf2SceneSequence *q, float frames) {
    if (!q) return;
    if (q->count) {
        if (q->begun) {
            play(q, 1.0f);
            play(q, turn_round(q, q->offset));
            q->begun = 0u;
        }
        const float share_of = turn_round(q, frames);
        if (share_of > 0.0f) play(q, share_of);
    }
    sf2_scene_picture_update(&q->place, frames);
}

uint32_t sf2_scene_random(uint64_t *state) {
    *state = *state * 0x5851f42d4c957f2dull + 1u;
    return (uint32_t)(*state >> 32) & 0x7fffffffu;
}

#define UNIT 4.656612873077392578125e-10f                           /* 2^-31 */

static float share(uint64_t *state) { return (float)(int32_t)sf2_scene_random(state) * UNIT; }

static float vary(const float pair[2], uint64_t *state) {
    const float r = share(state);
    return pair[0] + pair[1] * ((r + r) - 1.0f);
}

static float vary_unit(float value, float spread, uint64_t *state) {
    const float pair[2] = {value, spread}, v = vary(pair, state);
    return v < 0.0f ? 0.0f : 1.0f <= v ? 1.0f : v;
}

#define RADIANS 0.0174532924f

static float by_pi(float f) { return (float)((double)f * 3.14159265358979311600); }

static void make_wave(Sf2SceneWave *w, const Sf2SceneWaveRules *r, float one, uint64_t *state) {
    w->offset = by_pi(r->offset + one * r->offset_spread);
    w->size[0] = r->size[0] + one * r->size_spread[0];
    w->size[1] = r->size[1] + r->size_spread[1] * share(state);
    w->frequency[0] = by_pi(r->frequency[0] + one * r->frequency_spread[0]);
    w->frequency[1] = by_pi(r->frequency[1] + r->frequency_spread[1] * share(state));
}

static void bear(Sf2SceneParticle *p, const Sf2SceneParticleRules *r, uint64_t *state) {        /* 4a04c9b8 */
    memset(p, 0, sizeof(*p));
    p->left = vary(r->life, state);
    if (!(p->left > 0.0f)) p->left = 0.0f;
    const float across[2] = {0.0f, r->spread_x}, up[2] = {0.0f, r->spread_y};
    p->x = vary(across, state);
    p->y = vary(up, state);
    float end[4];
    for (uint32_t k = 0u; k < 4u; ++k) p->colour[k] = vary_unit(r->start_colour[k], r->start_spread[k], state);
    for (uint32_t k = 0u; k < 4u; ++k) end[k] = vary_unit(r->end_colour[k], r->end_spread[k], state);
    p->half = p->left * 0.5f;
    for (uint32_t k = 0u; k < 4u; ++k) {
        p->middle[k] = r->middle_colour[k] == 0.0f ? (p->colour[k] + end[k]) * 0.5f : r->middle_colour[k];
        const float first = (p->middle[k] - p->colour[k]) / p->left, last = (end[k] - p->middle[k]) / p->left;
        p->first_step[k] = first + first;
        p->last_step[k] = last + last;
    }
    p->size = vary(r->start_size, state);
    if (p->size <= 0.0f) p->size = 0.0f;
    if (r->end_size[0] != -1.0f) {
        float size = vary(r->end_size, state);
        if (!(size > 0.0f)) size = 0.0f;
        p->size_step = (size - p->size) / p->left;
    }
    p->spin = vary(r->start_spin, state);
    p->spin_step = (vary(r->end_spin, state) - p->spin) / p->left;
    const float angle = vary(r->angle, state) * RADIANS;
    const float cosine = sf2_cosine(angle), sine = sf2_sine(angle);
    const float speed = vary(r->speed, state);
    p->speed_x = cosine * speed;
    p->speed_y = sine * speed;
    p->radial = vary(r->radial, state);
    p->tangential = vary(r->tangential, state);
    const float one = share(state);
    for (uint32_t k = 0u; k < 3u; ++k) make_wave(&p->waves[k], &r->waves[k], one, state);
}

static float wave(Sf2SceneWave *w, float seconds, double *out) {
    const float time = w->offset;
    const double first = sf2_sine_double((double)(time * w->frequency[0]));
    w->offset = seconds + time;
    const double second = sf2_sine_double((double)(time * w->frequency[1]));
    *out = (double)w->size[1] * second + (double)w->size[0] * first;
    return (float)*out;
}

/* whole(f * 255), told from the bits: the comparison of floats makes the VFP wait. */
static uint8_t shade(float f) {
    union { float f; uint32_t u; } v;
    v.f = f * 255.0f;
    return v.u - 0x3f800000u <= 0x7f800000u - 0x3f800000u ? (uint8_t)(uint32_t)v.f : 0u;
}

/* Rules without waves are those of a ParticleEffect. */
static uint32_t is_still(const Sf2SceneParticleRules *r) {
    for (uint32_t k = 0u; k < 3u; ++k)
        for (uint32_t i = 0u; i < 2u; ++i)
            if (r->waves[k].size[i] != 0.0f || r->waves[k].size_spread[i] != 0.0f) return 0u;
    return 1u;
}

static void show(Sf2SceneParticle *p, float seconds, uint32_t still) {      /* 4a185ef8; still: 4a051f04 */
    double sum;
    for (uint32_t k = 0u; k < 4u; ++k) p->shown[k] = shade(p->colour[k]);
    if (still) {
        p->shift_x = p->shift_y = 0.0f;
        p->angle = -(p->spin * RADIANS);
        return;
    }
    p->shift_x = wave(&p->waves[0], seconds, &sum);
    p->shift_y = wave(&p->waves[1], seconds, &sum);
    p->angle = wave(&p->waves[2], seconds, &sum) - p->spin * RADIANS;
}

void sf2_scene_particles_init(Sf2SceneParticles *a, const Sf2SceneParticleRules *rules, Sf2SceneParticle *storage, uint32_t capacity) {
    if (!a) return;
    memset(a, 0, sizeof(*a));
    a->rules = rules;
    a->particles = storage;
    a->capacity = storage && rules ? capacity : 0u;
    a->active = a->warm = a->capacity != 0u;
}

void sf2_scene_particles_step(Sf2SceneParticles *a, float seconds, uint64_t *random) {
    if (!a || !a->capacity || !random) return;
    const Sf2SceneParticleRules *r = a->rules;
    const uint32_t most = r->capacity < a->capacity ? r->capacity : a->capacity;
    if (a->active && r->rate != 0.0f) {
        const float every = 1.0f / r->rate;
        if (a->count < r->capacity) {
            a->waiting += seconds;
            while (every < a->waiting && a->count < most) {
                bear(&a->particles[a->count++], r, random);
                a->waiting -= every;
            }
            if (every < a->waiting && a->count < r->capacity) ++a->refused;
        }
        a->elapsed += seconds;
        if (r->duration != -1.0f && r->duration < a->elapsed) {
            a->elapsed = r->duration;
            a->active = 0u;
            a->waiting = 0.0f;
        }
    }
    const uint32_t still = is_still(r);
    for (uint32_t i = 0u; i < a->count;) {
        Sf2SceneParticle *p = &a->particles[i];
        __builtin_prefetch(&p[1].x);
        __builtin_prefetch(&p[1].speed_x);
        __builtin_prefetch(&p[1].middle);
        __builtin_prefetch(&p[1].shown);
        p->left -= seconds;
        if (p->left <= 0.0f) {                                      /* the last one takes its place */
            if (i != a->count - 1u) *p = a->particles[a->count - 1u];
            --a->count;
            continue;
        }
        /* Nothing pulls along or across: the direction would only add zeros to speeds that are not zero. */
        if (p->radial == 0.0f && p->tangential == 0.0f && p->speed_x != 0.0f && p->speed_y != 0.0f) {
            p->speed_x += r->gravity_x * seconds;
            p->speed_y += r->gravity_y * seconds;
        } else {
        float out_x = 0.0f, out_y = 0.0f;
        if (p->x != 0.0f || p->y != 0.0f) {
            const float length = sqrtf(p->y * p->y + p->x * p->x);
            out_x = length == 0.0f ? 1.0f : p->x / length;
            out_y = length == 0.0f ? 0.0f : p->y / length;
        }
        const float along_x = -out_y * p->tangential, along_y = out_x * p->tangential;
        p->speed_x += (out_x * p->radial + along_x + r->gravity_x) * seconds;
        p->speed_y += (out_y * p->radial + along_y + r->gravity_y) * seconds;
        }
        p->x += p->speed_x * seconds;
        p->y += p->speed_y * seconds;
        if (p->left <= p->half) {
            const float past = p->half - p->left;
            for (uint32_t k = 0u; k < 4u; ++k) p->colour[k] = p->middle[k] + past * p->last_step[k];
        } else {
            const float ahead = p->left - p->half;
            for (uint32_t k = 0u; k < 4u; ++k) p->colour[k] = p->middle[k] - ahead * p->first_step[k];
        }
        p->size += seconds * p->size_step;
        if (p->size <= 0.0f) p->size = 0.0f;
        p->spin += seconds * p->spin_step;
        show(p, seconds, still);
        ++i;
    }
}

void sf2_scene_particles_update(Sf2SceneParticles *a, float frames, uint64_t *random) {
    if (!a || !a->capacity || !random) return;
    const float seconds = frames * 0.0166666675f;
    if (a->warm) {                                                  /* 150 steps at once: the application does this one while it loads */
        const float twice = seconds + seconds > 0.0f ? seconds + seconds : 0.0f;
        for (uint32_t i = 0u; i < 150u; ++i) sf2_scene_particles_step(a, twice, random);
        a->warm = 0u;
    }
    sf2_scene_particles_step(a, seconds <= 0.0f ? 0.0f : seconds, random);
}

void sf2_scene_particle_corners(const Sf2SceneParticle *p, float out[8]) {
    if (!p || !out) return;
    const float half = p->size * 0.5f, cosine = sf2_cosine(p->angle), sine = sf2_sine(p->angle);
    const float lc = -half * cosine, rc = half * cosine, ls = -half * sine, rs = half * sine;
    out[0] = (lc - ls) + p->x + p->shift_x;
    out[1] = lc + ls + p->y + p->shift_y;
    out[2] = (rc - ls) + p->x + p->shift_x;
    out[3] = lc + rs + p->y + p->shift_y;
    out[4] = (lc - rs) + p->x + p->shift_x;
    out[5] = ls + rc + p->y + p->shift_y;
    out[6] = (rc - rs) + p->x + p->shift_x;
    out[7] = rc + rs + p->y + p->shift_y;
}
