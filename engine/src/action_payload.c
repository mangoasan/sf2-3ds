#include "sf2/action_payload.h"

Sf2AnimResult sf2_action_type_for_tag(const char *tag, size_t length, uint32_t *type)
{
    static const struct { const char *tag; size_t length; uint32_t type; } types[] = {
        {"CreatePlayer",12,0}, {"Delete",6,1}, {"Sound",5,2}, {"StopSound",9,3},
        {"RandomSound",11,4}, {"Effect",6,5}, {"StopEffect",10,6},
        {"StopFollowEffect",16,7}, {"AddBullets",10,8}, {"ShakeScreen",11,9},
        {"HitEffect",9,10}, {"ZoomEffect",10,11}, {"SetCooldown",11,12}, {"TryOnEnd",8,1}
    };
    if (!tag || !type) return SF2_ANIM_ARGUMENT;
    for (size_t i = 0; i < sizeof(types)/sizeof(types[0]); ++i) {
        if (types[i].length != length) continue;
        size_t j = 0;
        while (j < length && tag[j] == types[i].tag[j]) ++j;
        if (j == length) { *type = types[i].type; return SF2_ANIM_OK; }
    }
    return SF2_ANIM_UNSUPPORTED;
}

Sf2AnimResult sf2_action_add_bullets_init(Sf2ActionAddBullets *out,
    const Sf2ActionBase *base, uint32_t bullet_type, uint32_t value, uint32_t disabled)
{
    if (!out || !base) return SF2_ANIM_ARGUMENT;
    if (bullet_type > 1) return SF2_ANIM_UNSUPPORTED;
    Sf2ActionAddBullets result = {*base, bullet_type, disabled ? 0u : value};
    *out = result;
    return SF2_ANIM_OK;
}
