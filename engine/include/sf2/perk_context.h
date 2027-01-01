#ifndef SF2_PERK_CONTEXT_H
#define SF2_PERK_CONTEXT_H
#include "sf2/perk_queries.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Decoded current Hit fields, not Attack.Damage or final HP damage.
 * Indices identify actors; UINT32_MAX denotes null. The two signed values
 * are the results of the original block/critical attribute getters. */
typedef struct {
    uint32_t present, player, enemy, block, critical, shock;
    uint32_t damage, base_damage;
    int32_t block_attribute, critical_attribute;
    uint32_t block_scale, critical_scale;
    Sf2ItemText defense_attribute;
    const Sf2ItemText *animations;
    uint32_t animation_count;
} Sf2PerkHit;

typedef struct {
    Sf2PerkQueries queries;
    Sf2PerkHit hit;
    /* Actual decoded Fight getter results, signed int32 bit patterns. */
    uint32_t round_number, time_left, time_passed, round_time;
    uint32_t random_state; /* shared mutable LCG state, two steps per sample */
} Sf2PerkContext;

/* 4a20ee98: unsigned LCG -> binary32 divisions/add/multiply, no FMA.
 * State and output change only on valid pointers. scale is binary32 bits. */
Sf2AnimResult sf2_perk_uniform(uint32_t *state, const uint32_t *scale, uint32_t *bits);

/* Raw BaseDamage arithmetic before fixed-7 and default-6 string boundaries. */
Sf2AnimResult sf2_perk_hit_base(const Sf2PerkHit *hit, uint32_t *bits);
/* Round numeric primitive: mode floor=0, ceil=1, trunc=2, inf=3.
 * inf rounds any nonintegral magnitude away from zero. */
Sf2AnimResult sf2_perk_round(uint32_t *bits, const uint32_t *input, int32_t digits, uint32_t mode);

/* Hit / RoundParameter / Round / UniformFloatRandom / StringInArray. Other names
 * delegate to sf2_perk_queries_resolve. END preserves the existing string.
 * Query effects (notably random_state) persist even on later output failure.
 * No full actor/Fight construction, attribute recomputation or HP update. */
Sf2AnimResult sf2_perk_context_resolve(void *context,
    const Sf2PerkStringQuery *query, char *output, size_t capacity, size_t *length);
#ifdef __cplusplus
}
#endif
#endif
