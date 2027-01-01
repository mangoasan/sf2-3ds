#ifndef SF2_PERK_QUERIES_H
#define SF2_PERK_QUERIES_H

#include "sf2/perk_interpreter.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct { Sf2ItemText name; uint32_t bits; } Sf2PerkNamedNumber;
typedef struct {
    const Sf2PerkNamedNumber *attributes; /* decoded signed int32 getter values */
    uint32_t attribute_count, info_present;
    const Sf2PerkNamedNumber *variables; /* current binary32 map values */
    uint32_t variable_count;
} Sf2PerkActorQueries;

typedef struct {
    Sf2PerkStringNumbers numbers;
    const Sf2PerkActorQueries *actors;
    uint32_t actor_count;
    uint32_t fight_present, fight_type; /* original QuestInfo+0x140 enum */
} Sf2PerkQueries;

/* Actual PlayerAttribute 4a6dd40c, Variable 4a6e0068 and CurrentFight
 * 4a6dede0 semantics over explicit snapshots. Attributes are current decoded
 * getter values, not a recomputation of modifiers. First attribute match wins;
 * variable map keys must be unique. Unknown Attribute -> signed decimal 0;
 * missing Variable -> empty string without insertion. Missing actor/ModelInfo
 * preserves PlayerAttribute's previous string; invalid Variable actor/argument
 * returns RANGE instead of reproducing original null/OOB access.
 * CurrentFight only assigns exact isRaid, and only when a fight exists.
 * Other names delegate to Aspect/numeric PlayerParameter bridge. */
Sf2AnimResult sf2_perk_queries_resolve(void *context,
    const Sf2PerkStringQuery *query, char *output, size_t capacity, size_t *length);

#ifdef __cplusplus
}
#endif
#endif
