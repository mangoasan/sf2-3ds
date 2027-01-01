#ifndef SF2_PERK_HANDLERS_H
#define SF2_PERK_HANDLERS_H
#include "sf2/perk_context.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Current named scene nodes, in original vector order. Not query XYZ results.
 * Names and positions are borrowed from the live graph. */
typedef struct { Sf2ItemText name; uint32_t position[3]; } Sf2PerkPositionNode;
typedef struct {
    const Sf2PerkPositionNode *nodes;
    uint32_t node_count, cached_node;
    Sf2ItemText cached_name;
    uint32_t center[3]; /* current embedded scene COM node +0x94+0xc */
} Sf2PerkPositionScene;

/* One of ModelState's Me/Enemy/Parent position records. Wall endpoints are
 * the four floats of +0x118/+0x12c/+0x104. The pivot is the fallback node
 * +0x6c/+0x74/+0x70: a freshly parsed query Position has no bound node cache. */
typedef struct {
    uint32_t wall[4], scene_actor, pivot_actor, pivot_node;
} Sf2PerkPositionRecord;
typedef struct {
    Sf2PerkPositionScene scene;
    Sf2PerkPositionRecord positions[3];
    int32_t facing[3], wall_offset_facing;
    Sf2ItemText style;
    uint32_t child_position; /* ModelState+0xab, fresh Position has empty child caches */
} Sf2PerkHandlerActor;

typedef struct { int32_t level, maximum, minimum, value; uint32_t exact; } Sf2PerkLevelEntry;
/* MovesMaps inserts unknown Object names with enum 0. Storage and name spans
 * remain live across runs; no pointers into the interpreter scratch retained. */
typedef struct {
    Sf2ItemText *names;
    uint32_t count, capacity;
    char *storage;
    size_t used, size;
} Sf2PerkObjectMisses;
typedef uint64_t (*Sf2PerkUTC)(void *context);
typedef struct {
    Sf2PerkContext *base;
    const Sf2PerkHandlerActor *actors;
    uint32_t actor_count;
    uint32_t level_override, level_info_present;
    int32_t override_level, info_level; /* decoded account level getter fields */
    const Sf2PerkLevelEntry *level_entries;
    uint32_t level_entry_count;
    Sf2PerkUTC utc;
    void *utc_context;
    /* Separate from the outer string interpreter scratch. Used by Abs/Compare. */
    void *numeric_scratch;
    size_t numeric_scratch_size;
    Sf2PerkObjectMisses *object_misses;
} Sf2PerkHandlers;

/* 4a20f008: two LCG steps, uint32 width/conversion/addition including wrap.
 * Caller does the UTC reseed. Pointer arguments avoid floating ABI changes. */
Sf2AnimResult sf2_perk_random_integer(uint32_t *state, uint32_t minimum,
    uint32_t exclusive_maximum, uint32_t *value);

/* Complete names dispatched by 4a6e0360, composed with perk_context_resolve.
 * Coord resolves Player/Object/name against actual scene and Position state.
 * Absent node/actor and unsafe original inputs are refused, never fabricated.
 * Graph/account/Settings are typed current fields, not complete constructors.
 * UTC/state effects survive a later output error. All spans/context borrowed. */
Sf2AnimResult sf2_perk_handlers_resolve(void *context, const Sf2PerkStringQuery *query,
    char *output, size_t capacity, size_t *length);

#ifdef __cplusplus
}
#endif
#endif
