#ifndef SF2_PERK_TRIGGER_H
#define SF2_PERK_TRIGGER_H
#include <stddef.h>
#include <stdint.h>
#include "sf2/animation.h"
#include "sf2/item.h"
#include "sf2/perk_interpreter.h"

/* Checked Event/Condition bodies, not the C++ Trigger layout.
 * Names, actors, lists and child nodes are borrowed for the whole call.
 * Namespace entries/values and Animation names/templates are borrowed. Misses
 * insert null values in caller storage; these writes persist on later errors.
 * Required original null payload dereferences are rejected, not emulated.
 */
typedef enum {
    SF2_PERK_EVENT_CODE = 1, SF2_PERK_EVENT_STAGE = 2,
    SF2_PERK_EVENT_FRAME = 3, SF2_PERK_CONDITION_AREA = 4,
    SF2_PERK_CONDITION_STAGE = 5, SF2_PERK_CONDITION_MOD = 6,
    SF2_PERK_CONDITION_OPERATOR = 7, SF2_PERK_EVENT_ANIMATION = 8,
    SF2_PERK_EVENT_HIT = 9, SF2_PERK_EVENT_MOD_EXPIRES = 10,
    SF2_PERK_CONDITION_RANDOM = 11, SF2_PERK_CONDITION_STYLE = 12,
    SF2_PERK_CONDITION_COMBO = 13, SF2_PERK_CONDITION_ANIMATION = 14,
    SF2_PERK_CONDITION_INTERVAL = 15, SF2_PERK_CONDITION_HEALTH = 16,
    SF2_PERK_CONDITION_ITEM = 17, SF2_PERK_CONDITION_ROUND = 18,
    SF2_PERK_CONDITION_BULLETS = 19, SF2_PERK_CONDITION_CHARGE = 20,
    SF2_PERK_CONDITION_PAIN = 21, SF2_PERK_CONDITION_START = 22,
    SF2_PERK_CONDITION_COMPARE = 23
} Sf2PerkPredicateKind;
typedef struct {
    Sf2ItemText name;
    const Sf2ItemText *templates;
    size_t count;
} Sf2PerkEventAnimation;
/* Namespace words are decoded current values, never guest pointers. NONE is
 * the null value inserted on a miss; required original pointer dereferences
 * are rejected safely. Inserted keys refer to static strings in this module. */
typedef enum {
    SF2_PERK_NS_NONE = 0, SF2_PERK_NS_WORD = 1, SF2_PERK_NS_TEXT = 2,
    SF2_PERK_NS_BYTE = 3, SF2_PERK_NS_FLOAT = 4,
    SF2_PERK_NS_ANIMATION = 5, SF2_PERK_NS_PERK = 6
} Sf2PerkNamespaceKind;
typedef struct {
    Sf2ItemText key;
    uint32_t kind, word;
    Sf2ItemText text;
    const Sf2PerkEventAnimation *animation;
} Sf2PerkNamespaceEntry;
typedef struct {
    Sf2PerkNamespaceEntry *entries;
    size_t count, capacity;
} Sf2PerkEventNamespace;
typedef struct {
    Sf2ItemText namespace_name, animation;
    uint32_t block, critical, shock, damage_min_bits, damage_max_bits, parent_perk;
} Sf2PerkEventFilter;
/* Caller compiles present original expressions once, including present empty
 * bounds; absent bounds use sf2_perk_string_init (no parser/Root). Random and
 * Round always compile, even with empty text. Compare tags compile
 * ?Compare[Value1,Value2,Tag]. Style has static
 * enum bounds and does not run its two empty interpreters at runtime. The
 * mutable bits retain the last converted bounds, just as the original does. */
typedef struct {
    Sf2PerkStringProgram first, second;
    uint32_t min_bits, max_bits, min_absent, max_absent;
    Sf2ItemText namespace_name, type, subtype;
} Sf2PerkConditionData;
typedef struct Sf2PerkPredicate {
    uint32_t kind, invert, player, value, parameter, selected;
    Sf2ItemText name;
    struct Sf2PerkPredicate *children;
    size_t count;
    union {
        const Sf2PerkEventFilter *filter;
        Sf2PerkConditionData *condition;
    };
} Sf2PerkPredicate;
typedef struct { uint32_t enemy, stage, area; } Sf2PerkPredicateActor;
typedef struct {
    uint32_t code, emitter, target, stage, has_namespace;
    Sf2ItemText namespace_name;
} Sf2PerkPredicateEvent;
typedef struct { Sf2ItemText name; uint32_t type; } Sf2PerkConditionInterval;
/* Current playback membership, with stable borrowed object identities. Erase
 * preserves stale pointer slots up to the captured old end. */
typedef struct { const Sf2PerkConditionInterval **records; size_t count, capacity; } Sf2PerkLiveIntervals;
/* Live actor MagicCharge/AddBullets fields (+0x620 parent, +0x6ec charge,
 * +0x6f0 magic_bullet, +0x684 magic_spends). */
typedef struct { uint32_t parent, charge_bits, magic_bullet, magic_spends; } Sf2PerkMagicActor;
/* Live actor Health/Lifesteal fields:
 *   health_bits: ModelInfo+0x1a8 ObfuscatedFloat (4a27cd54/4a27ca8c)
 *   max_health_bits: ModelInfo+0xfc binary32
 *   is_dead: ModelInfo+0x106 raw byte (written 1 when ordered health <= 0.0f)
 *   damage_converter_bits: ModelObject+0x6ac binary32 (4a49788c)
 *   hit_player: ModelObject+0x1c8 (Hit+0x58) actor index (UINT32_MAX=NULL) */
typedef struct {
    uint32_t health_bits, max_health_bits, is_dead;
    uint32_t damage_converter_bits, hit_player;
} Sf2PerkHealthActor;
typedef struct { Sf2ItemText name, type, subtype; } Sf2PerkConditionItem;
typedef struct {
    uint32_t parent; /* UINT32_MAX for a root; Combo follows this chain */
    uint32_t health_bits, pain_bits, combo, magic_bullet, raid_bullet;
    uint32_t charge_bits, style, round, frame, is_player, player_info;
    const Sf2PerkEventAnimation *animation;
    const Sf2PerkConditionInterval *intervals;
    size_t interval_count;
    const Sf2PerkConditionItem *items;
    size_t item_count;
} Sf2PerkConditionActor;
typedef struct {
    Sf2ItemText name;
    const Sf2ItemText *mods;
    size_t count;
} Sf2PerkModifierNamespace;
typedef struct {
    Sf2PerkModifierNamespace *entries;
    size_t count, capacity;
} Sf2PerkModifierNamespaces;
typedef struct { Sf2ItemText name; uint32_t count; } Sf2PerkStartEntry;
typedef struct {
    Sf2PerkStartEntry *entries;
    size_t count, capacity;
} Sf2PerkStarts;
/* Current account hash-table values read by 4a5b1d68 (entry+0x14).
 * A supplied empty table really yields zero on a missing key. NULL means the
 * account is unavailable and a cache miss remains UNSUPPORTED. */
typedef struct {
    const Sf2PerkStartEntry *entries;
    size_t count;
} Sf2PerkStartAccount;
/* 4a6fd13c: exact lookup, otherwise load the account value and cache it.
 * Inserted names are BORROWED and must live until that cache entry is removed.
 * The account is read only. Outputs are atomic; a successful insertion remains
 * visible when a later predicate fails. No counter increment occurs here. */
Sf2AnimResult sf2_perk_start_count(Sf2PerkStarts *cache,
    const Sf2PerkStartAccount *account, Sf2ItemText name, uint32_t *count);
/* Receives the parent Perk's owner, independently of Condition.Player.
 * Query/ordinary/external bindings and their actor selection belong to caller.
 * Runtime scratch, outputs and numeric scratch must be mutually disjoint. */
typedef Sf2AnimResult (*Sf2PerkConditionResolver)(void *context, uint32_t selected,
    const Sf2PerkStringQuery *query, char *output, size_t capacity, size_t *length);
typedef struct {
    const Sf2PerkConditionActor *actors;
    size_t actor_count;
    uint32_t owner; /* Perk+0xe8; PerkStart ignores Player and incoming actor */
    uint32_t *random_state;
    Sf2PerkModifierNamespaces *namespaces;
    Sf2PerkStarts *starts;
    Sf2PerkConditionResolver resolve;
    void *resolve_context;
    Sf2PerkStringWorkspace workspace;
    char *first_output, *second_output;
    size_t output_capacity;
    void *numeric_scratch;
    size_t numeric_size;
    const Sf2PerkStartAccount *start_account;
    const Sf2PerkLiveIntervals *live_intervals; /* optional actor_count entries */
    const Sf2PerkMagicActor *live_magic; /* optional actor_count entries */
    const Sf2PerkHealthActor *live_health; /* optional actor_count entries */
} Sf2PerkConditionRuntime;
typedef struct {
    const Sf2PerkPredicateActor *actors;
    size_t actor_count;
    uint32_t me;
    const Sf2PerkPredicateEvent *event;
    const Sf2ItemText *mods;
    size_t mod_count;
    Sf2PerkEventNamespace *event_namespace;
    Sf2PerkConditionRuntime *conditions;
} Sf2PerkPredicateContext;
/* Literal ARM EOR #1 then UXTB, not logical negation. */
uint32_t sf2_perk_predicate_result(uint32_t raw, uint32_t invert);
Sf2AnimResult sf2_perk_predicate_run(Sf2PerkPredicate *predicate,
    const Sf2PerkPredicateContext *context, uint32_t *raw);
/* Events OR: empty false. Conditions AND: empty true. Lists must be stable;
 * no concurrent or reentrant mutation. On error prior selected writes persist,
 * output remains untouched. max nesting is 32, cycles are rejected by depth.
 */
Sf2AnimResult sf2_perk_trigger_events(Sf2PerkPredicate *predicates, size_t count,
    const Sf2PerkPredicateContext *context, uint32_t *result);
Sf2AnimResult sf2_perk_trigger_conditions(Sf2PerkPredicate *predicates, size_t count,
    const Sf2PerkPredicateContext *context, uint32_t *result);
#endif
