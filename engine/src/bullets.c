#include "sf2/bullets.h"
#include <string.h>

_Static_assert(sizeof(Sf2BulletModel) == 28, "portable bullet model");
_Static_assert(sizeof(Sf2BulletEvent) == 16, "original bullet notification words");

static void magic(Sf2BulletModel *models, uint32_t index,
    Sf2BulletNotify notify, Sf2BulletDiagnostic diagnostic, void *context)
{
    while (models[index].parent != UINT32_MAX) index = models[index].parent;
    Sf2BulletModel *m = models + index;
    uint32_t fraction_bits = m->magic_fraction_bits;
    float fraction;
    memcpy(&fraction, &fraction_bits, sizeof(fraction));
    uint32_t count = m->magic_count;
    /* VCMPE/BLT takes the below-one path for unordered too. */
    if (fraction >= 1.0f) {
        ++count;
        if (count > 1 && diagnostic) diagnostic(context, index, count);
        m->magic_count = count;
        m->magic_fraction_bits = 0;
        fraction_bits = 0;
    }
    /* The original clamp is signed, unlike the diagnostic above. */
    if (count > 1 && count <= INT32_MAX) m->magic_count = 1;
    if (m->notify_enabled && notify) {
        Sf2BulletEvent event = {16, count == 0 ? fraction_bits : 0x3f800000u,
                               UINT32_MAX, UINT32_MAX};
        notify(context, index, 12, &event);
    }
}

static void raid(Sf2BulletModel *models, uint32_t index,
    Sf2BulletNotify notify, Sf2BulletDiagnostic diagnostic, void *context)
{
    Sf2BulletModel *m = models + index;
    if (m->parent != UINT32_MAX) {
        magic(models, m->parent, notify, diagnostic, context);
    } else if (m->notify_enabled && notify) {
        uint32_t count = m->raid_count;
        if (count == 0) {
            Sf2BulletEvent zero = {17, 0, 0, UINT32_MAX};
            notify(context, index, 12, &zero);
            count = m->raid_count;
        }
        Sf2BulletEvent event = {17, 0xbf800000u, UINT32_MAX, count};
        notify(context, index, 18, &event);
    }
}

Sf2AnimResult sf2_bullets_apply(Sf2BulletModel *models, uint32_t count,
    uint32_t index, const Sf2ActionAddBullets *action,
    Sf2BulletNotify notify, Sf2BulletDiagnostic diagnostic, void *context)
{
    if (!models || !action) return SF2_ANIM_ARGUMENT;
    if (index >= count) return SF2_ANIM_RANGE;
    if (action->bullet_type > 1) return SF2_ANIM_UNSUPPORTED;
    /* Validate before the first original side effect. The original would
     * recurse forever on a parent cycle; don't copy that unsafe behavior. */
    for (uint32_t i = 0; i < count; ++i) {
        uint32_t parent = i, steps = 0;
        while (parent != UINT32_MAX) {
            if (parent >= count || steps++ >= count) return SF2_ANIM_RANGE;
            parent = models[parent].parent;
        }
    }
    Sf2BulletModel *m = models + index;
    uint32_t value = action->value;
    if (action->bullet_type == 0) {
        uint32_t total = m->magic_count + value;
        if (value & 0x80000000u) ++m->magic_spends;
        if (total > 1 && diagnostic) diagnostic(context, index, total);
        m->magic_count = total;
        magic(models, index, notify, diagnostic, context);
    } else {
        m->raid_count += value;
        if (value & 0x80000000u) ++m->raid_spends;
        raid(models, index, notify, diagnostic, context);
        raid(models, index, notify, diagnostic, context);
    }
    return SF2_ANIM_OK;
}
