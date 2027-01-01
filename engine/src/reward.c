#include "sf2/reward.h"

#include <stdlib.h>
#include <string.h>

static void add(const Sf2Tree *t, uint32_t n, Sf2StageReward *out) {
    out->money += sf2_tree_long(t, n, "Money", 0);
    out->bonus += sf2_tree_integer(t, n, "Bonus", 0);
    out->experience += sf2_tree_long(t, n, "Exp", 0);
    const char *base = sf2_tree_attribute(t, n, "PrizeBase");
    if (base) out->prize_base = strtof(base, NULL);
    for (uint32_t c = sf2_tree_child(t, n, "Currency"); c != SF2_TREE_NONE; c = sf2_tree_next(t, c, "Currency")) {
        const char *name = sf2_tree_attribute_or(t, c, "Name", "");
        if (sf2_tree_integer(t, c, "ShowReward", 0) != 1 || strncmp(name, "ForgeMaterial", 13) || (name[13] != '1' && name[13] != '2') || name[14]) continue;
        out->forge[name[13] - '1'] += (int64_t)strtod(sf2_tree_attribute_or(t, c, "ExpectedValue", "0"), NULL);
    }
}

static void levels(const Sf2Tree *t, uint32_t parent, uint32_t level, Sf2StageReward *out) {
    for (uint32_t r = sf2_tree_child(t, parent, "Level"); r != SF2_TREE_NONE; r = sf2_tree_next(t, r, "Level"))
        if ((int32_t)level >= sf2_tree_integer(t, r, "Min", 0) && (int32_t)level <= sf2_tree_integer(t, r, "Max", 0x7fffffff)) add(t, r, out);
}

uint32_t sf2_stage_rewards(const Sf2Tree *t, uint32_t fight) {
    const uint32_t all = sf2_tree_child(t, fight, "Rewards");
    uint32_t n = 0;
    if (all != SF2_TREE_NONE) for (uint32_t r = sf2_tree_child(t, all, "Reward"); r != SF2_TREE_NONE; r = sf2_tree_next(t, r, "Reward")) ++n;
    return n;
}

int sf2_stage_reward(const Sf2Tree *t, uint32_t fight, uint32_t number, uint32_t level, Sf2StageReward *out) {
    return sf2_stage_reward_mode(t, fight, number, level, 0, out);
}

int sf2_stage_reward_mode(const Sf2Tree *t, uint32_t fight, uint32_t number, uint32_t level, int eclipse, Sf2StageReward *out) {
    const Sf2StageReward nothing = {0, 0, 0, -1.0f, {0, 0}};
    *out = nothing;
    const uint32_t all = sf2_tree_child(t, fight, "Rewards");
    uint32_t r = all == SF2_TREE_NONE ? all : sf2_tree_child(t, all, "Reward");
    if (r == SF2_TREE_NONE) return 0;
    for (uint32_t next; number && (next = sf2_tree_next(t, r, "Reward")) != SF2_TREE_NONE; --number) r = next;
    add(t, r, out);
    levels(t, r, level, out);
    const uint32_t normal = sf2_tree_child(t, r, eclipse ? "EclipseModeReward" : "NormalModeReward");
    if (normal != SF2_TREE_NONE) { add(t, normal, out); levels(t, normal, level, out); }
    return 1;
}
