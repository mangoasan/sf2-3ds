#ifndef SF2_ATTACK_H
#define SF2_ATTACK_H

#include "sf2/interval.h"
#include "sf2/scene.h"

/* Port-owned SFA1 compiled from original XML; source resources stay intact.
 * No guest pointers, allocation or XML runtime are required. Keep the
 * immutable input alive for all views. Create views only through open(). */
typedef struct { uint32_t first, count; } Sf2AttackRange;
typedef struct {
    const uint8_t *data;
    size_t size;
    uint32_t attack_count, name_count, hit_count, factor_count;
    uint32_t attacks_offset, names_offset, hits_offset, factors_offset, strings_offset, strings_size;
} Sf2Attacks;

typedef struct {
    Sf2Interval interval;
    Sf2SceneText name, owner_move, body_part;
    float damage_value;
    Sf2Vec3 impulse;
    uint32_t combo_time, flags;
    Sf2AttackRange parts, hits, ignore_block_names, ignore_invulnerable_names;
    Sf2AttackRange damage_factors, defense_names;
} Sf2Attack;

typedef struct { Sf2SceneText name; int32_t start, end; } Sf2AttackHit;
typedef struct { Sf2SceneText name; float shift; } Sf2AttackFactor;

enum {
    SF2_ATTACK_EFFECT_ENABLED = 1, SF2_ATTACK_HAS_PARTS = 2,
    SF2_ATTACK_IGNORES_BLOCK = 4, SF2_ATTACK_IGNORES_INVULNERABLE = 8,
    SF2_ATTACK_NO_CRITICAL = 16
};
#define SF2_ATTACK_NOT_FOUND UINT32_MAX

#ifdef __cplusplus
extern "C" {
#endif

Sf2AnimResult sf2_attacks_open(Sf2Attacks *out, const void *data, size_t size);
Sf2AnimResult sf2_attack_at(const Sf2Attacks *data, uint32_t index, Sf2Attack *out);
Sf2AnimResult sf2_attack_name_at(const Sf2Attacks *data, uint32_t index, Sf2SceneText *out);
Sf2AnimResult sf2_attack_hit_at(const Sf2Attacks *data, uint32_t index, Sf2AttackHit *out);
Sf2AnimResult sf2_attack_factor_at(const Sf2Attacks *data, uint32_t index, Sf2AttackFactor *out);
Sf2AnimResult sf2_attack_text(const Sf2Attacks *data, Sf2SceneText text, const char **out, size_t *length);
/* FUN_4a4708b0: first inclusive Hit window, preserving source order.
 * Returns END + NOT_FOUND when none matches; no static C++ string object. */
Sf2AnimResult sf2_attack_select_hit(const Sf2Attacks *data, const Sf2Attack *attack,
                                   int32_t frame, uint32_t *hit_index);
/* Resolved portion of FUN_4a44e17c. Appends source edge IDs, including
 * duplicates; missing names are skipped like the original. Mirroring
 * substitutes a final _1/_2. No output writes on insufficient capacity.
 * Edges must be the validated scene's built edges, in source order. */
Sf2AnimResult sf2_attack_append_edges(const Sf2Attacks *data, const Sf2Attack *attack,
    const Sf2Scene *scene, const Sf2SceneEdge *edges, uint32_t edge_count,
    uint32_t mirrored, uint32_t *output, size_t capacity, size_t *count);

#ifdef __cplusplus
}
#endif
#endif
