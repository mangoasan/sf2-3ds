#ifndef SF2_PERK_H
#define SF2_PERK_H

#include "sf2/item.h"

typedef struct { Sf2ItemText name, value; } Sf2PerkParameter;
typedef struct {
    Sf2ItemText name;
    uint32_t id, has_rating;
    const Sf2PerkParameter *parameters;
    uint32_t parameter_count;
} Sf2PerkDefinition;
typedef struct {
    Sf2ItemText name;
    uint32_t has_set, has_rating;
    const Sf2PerkParameter *parameters;
    uint32_t parameter_count;
} Sf2PerkRequest;
typedef struct {
    uint32_t definition_index, id, specialized, request_rating, parameter_count;
} Sf2PerkInstancePlan;

#ifdef __cplusplus
extern "C" {
#endif

/* Defined selection/Set-overlay stage of 4a256af0 -> 4a6e16fc.
 * Exact byte lookup, first definition wins; no whitespace trimming. Merely
 * having Set or RatingEvaluation (even empty) requests a private instance.
 * Incoming Set overwrites values in place; new names append in source order.
 * Incoming RatingEvaluation is used only if the definition has none.
 * The plan borrows immutable strings; caller owns the output parameter array.
 * Does not create/execute triggers, evaluate expressions/ratings, override
 * Description, instantiate modifiers, or implement C++ object ownership.
 * Duplicate parameter keys/invalid spans/insufficient capacity fail atomically.
 * Inputs, output parameters and plan must not overlap. Missing name returns
 * SF2_ANIM_END without modifying outputs. No allocation. */
Sf2AnimResult sf2_perk_instance_plan(Sf2PerkInstancePlan *out,
    const Sf2PerkDefinition *definitions, uint32_t definition_count,
    const Sf2PerkRequest *request, Sf2PerkParameter *parameters, size_t capacity);

/* Defined map specialization stage of 4a6e1a84. Always private, even for an
 * empty map. Reopens the cached definition by request.name: a previously
 * specialized source's Set changes are not inherited. Existing parameter
 * positions are retained; new keys append in unsigned byte lexical order,
 * independent of input array order. has_set is ignored (the map is present).
 * Rating precedence, borrowed strings and atomic errors match the XML API.
 * Copying source runtime field +0x24 and creating/destroying objects are the
 * caller's responsibility; this function returns a plan only. */
Sf2AnimResult sf2_perk_map_instance_plan(Sf2PerkInstancePlan *out,
    const Sf2PerkDefinition *definitions, uint32_t definition_count,
    const Sf2PerkRequest *request, Sf2PerkParameter *parameters, size_t capacity);

/* Whole-attribute substitution from Rating parser 4a6dae00: only an initial
 * underscore is removed; exact key lookup returns its value, or the name
 * without that underscore when missing. No recursive/expression evaluation.
 * Empty input is rejected because the original enters basic_string error.
 * Output borrows input/parameter bytes; errors leave it unchanged. */
Sf2AnimResult sf2_perk_rating_parameter(Sf2ItemText *out, Sf2ItemText input,
    const Sf2PerkParameter *parameters, uint32_t parameter_count);

#ifdef __cplusplus
}
#endif
#endif
