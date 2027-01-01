#include "sf2/fight_zoom.h"
#include <math.h>
#include <string.h>

static float value(uint32_t bits) {
    float result;
    memcpy(&result, &bits, sizeof result);
    return result;
}
static uint32_t bits(float number) {
    uint32_t result;
    memcpy(&result, &number, sizeof result);
    return result;
}

/* VFP with DN=0: first signaling NaN, then first quiet NaN. C does not
 * specify payload priority and optimizers may commute arithmetic operands.
 * Keep that ISA rule explicit; finite operations still use real binary32. */
static int nan_bits(uint32_t b) {
    return (b & 0x7fffffffu) > 0x7f800000u;
}
enum Operation { ADD, SUB, MUL, DIV };
static float binary(float a, float b, enum Operation op) {
    uint32_t x = bits(a), y = bits(b);
    if (nan_bits(x) && (x & 0x00400000u) == 0u) return value(x | 0x00400000u);
    if (nan_bits(y) && (y & 0x00400000u) == 0u) return value(y | 0x00400000u);
    if (nan_bits(x)) return value(x);
    if (nan_bits(y)) return value(y);
    float result;
    switch (op) {
        case ADD: result = a + b; break;
        case SUB: result = a - b; break;
        case MUL: result = a * b; break;
        default: result = a / b; break;
    }
    return nan_bits(bits(result)) ? value(0x7fc00000u) : result;
}

static float model_scale(const Sf2FightZoomModel *model,
    const Sf2FightZoomSettings *settings) {
    if ((model->locked & 255u) != 0u) return value(model->scale_bits);
    if (!(value(settings->width_bits) > 0.0f)) return value(model->scale_bits);
    float divisor = binary(value(settings->width_bits), value(model->info->scale_bits), DIV);
    float result = binary(value(model->scale_bits), divisor, DIV);
    return value(model->scale_bits) > result ? value(model->scale_bits) : result;
}

static float distance(const Sf2FightZoomModel *model) {
    if (!model->first || !model->second) return 0.0f;
    float dy = binary(value(model->second->y_bits), value(model->first->y_bits), SUB);
    float dx = binary(value(model->second->x_bits), value(model->first->x_bits), SUB);
    float yy = binary(dy, dy, MUL);
    float xx = binary(dx, dx, MUL);
    return sqrtf(binary(yy, xx, ADD)); /* non-fused VMLA */
}

static float model_ratio(const Sf2FightZoomModel *model) {
    float result = binary(value(model->width_bits), binary(distance(model), 300.0f, ADD), DIV);
    if (result > 1.0f) return 1.0f;
    /* The original calls both distance getters a second time on this branch. */
    return binary(value(model->width_bits), binary(distance(model), 300.0f, ADD), DIV);
}

Sf2AnimResult sf2_fight_zoom_notify(Sf2FightZoomState *state,
    const Sf2FightZoomPayload *payload, const Sf2FightZoomSettings *settings) {
    if (!payload) return SF2_ANIM_OK;
    if (!state || !state->model) return SF2_ANIM_ARGUMENT;
    const Sf2FightZoomModel *model = state->model;
    if ((model->locked & 255u) == 0u) {
        if (!settings) return SF2_ANIM_ARGUMENT;
        if (value(settings->width_bits) > 0.0f && !model->info)
            return SF2_ANIM_ARGUMENT;
    }
    volatile Sf2FightZoomState *out = state;
    out->active = 1u;
    for (unsigned i = 0; i < 5; ++i) out->words[i] = payload->words[i];
    float scale = model_scale(model, settings);
    if (scale > value(out->words[4])) out->words[4] = bits(scale);
    uint32_t ratio = bits(model_ratio(model));
    out->words[1] = 0u;
    out->initial_time = out->words[0];
    out->words[2] = ratio;
    out->words[3] = ratio;
    return SF2_ANIM_OK;
}
