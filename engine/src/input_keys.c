#include "sf2/input_keys.h"
#include <stddef.h>

#if UINTPTR_MAX == UINT32_MAX
_Static_assert(sizeof(Sf2KeyList) == 8, "KeyList ARM32");
_Static_assert(sizeof(Sf2KeyInfo) == 28, "KeyInfo ARM32");
_Static_assert(offsetof(Sf2KeyInfo, disjoint) == 24, "KeyInfo disjoint");
_Static_assert(sizeof(Sf2ConditionKeys) == 60, "ConditionKeys ARM32");
_Static_assert(offsetof(Sf2ConditionKeys, negate) == 56, "ConditionKeys Not");
_Static_assert(sizeof(Sf2KeyContext) == 12, "KeyContext ARM32");
_Static_assert(offsetof(Sf2KeyContext, check_enabled) == 9, "KeyContext gate");
#endif

static int valid_list(Sf2KeyList list) { return list.count == 0u || list.values != NULL; }
static int valid_info(const Sf2KeyInfo *keys) {
    return keys != NULL && valid_list(keys->tap) && valid_list(keys->hold) && valid_list(keys->release);
}
static void mirror_list(Sf2KeyList list) {
    for (uint32_t i = 0; i < list.count; ++i) {
        uint32_t v = list.values[i];
        if (v >= 2u && v <= 8u && v != 5u) list.values[i] = 10u - v;
    }
}
Sf2AnimResult sf2_keys_mirror(Sf2KeyInfo *keys, int32_t direction) {
    if (keys == NULL) return SF2_ANIM_ARGUMENT;
    if (direction >= 0) return SF2_ANIM_OK;
    if (!valid_info(keys)) return SF2_ANIM_ARGUMENT;
    mirror_list(keys->hold);
    mirror_list(keys->tap);
    mirror_list(keys->release);
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_keys_finalize(Sf2KeyInfo *keys) {
    if (keys == NULL || !valid_list(keys->tap) || !valid_list(keys->hold))
        return SF2_ANIM_ARGUMENT;
    uint32_t disjoint = keys->tap.count == 1u ? 0u : 1u;
    for (uint32_t i = 0; disjoint && i < keys->tap.count; ++i)
        for (uint32_t j = 0; j < keys->hold.count; ++j)
            if (keys->tap.values[i] == keys->hold.values[j]) { disjoint = 0u; break; }
    keys->disjoint = disjoint;
    return SF2_ANIM_OK;
}
static uint32_t match_list(Sf2KeyList available, Sf2KeyList required, uint8_t *used) {
    if (available.count < required.count) return 0u;
    for (uint32_t i = 0; i < available.count; ++i) used[i] = 0u;
    for (uint32_t i = 0; i < required.count; ++i) {
        uint32_t j = 0;
        while (j < available.count && (used[j] || available.values[j] != required.values[i])) ++j;
        if (j == available.count) return 0u;
        used[j] = 1u;
    }
    return 1u;
}
Sf2AnimResult sf2_keys_match(const Sf2KeyInfo *required,
    const Sf2KeyInfo *available, uint8_t *scratch, size_t capacity, uint32_t *matched) {
    if (!matched || !valid_info(required) || !valid_info(available)) return SF2_ANIM_ARGUMENT;
    uint32_t need = available->tap.count;
    if (need < available->hold.count) need = available->hold.count;
    if (need < available->release.count) need = available->release.count;
    if (capacity < need) return SF2_ANIM_RANGE;
    if (need && !scratch) return SF2_ANIM_ARGUMENT;
    uint32_t result = match_list(available->tap, required->tap, scratch);
    if (result) result = match_list(available->hold, required->hold, scratch);
    if (result) result = match_list(available->release, required->release, scratch);
    *matched = result;
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_condition_keys_eval(const Sf2ConditionKeys *condition,
    const Sf2KeyContext *context, uint8_t *scratch, size_t capacity, uint32_t *matched) {
    if (!condition || !context || !context->keys || !matched) return SF2_ANIM_ARGUMENT;
    uint32_t result = 1u;
    if (context->check_enabled) {
        const Sf2KeyInfo *required = (context->orientation_at_40 || context->direction >= 1)
            ? &condition->direct : &condition->mirrored;
        Sf2AnimResult rc = sf2_keys_match(required, context->keys, scratch, capacity, &result);
        if (rc != SF2_ANIM_OK) return rc;
    }
    if (condition->negate) result = (result ^ 1u) & 0xffu;
    *matched = result;
    return SF2_ANIM_OK;
}
