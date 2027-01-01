#ifndef SF2_PERK_MODIFIER_H
#define SF2_PERK_MODIFIER_H
#include "sf2/perk_trigger.h"
#include "sf2/perk_queries.h"
#include "sf2/perk.h"
#include "sf2/fight_cooldown.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Perk Action DATA factory 4a6e49d8; unrelated to Moves/Actions. */
Sf2AnimResult sf2_perk_action_kind(Sf2ItemText tag, uint32_t *kind);
typedef struct { Sf2ItemText tag, player, name, namespace_name, frames; const Sf2PerkParameter *attributes; size_t count; void *numeric_scratch; size_t numeric_size; } Sf2PerkModRequest;
typedef struct { uint32_t kind, player, retained; Sf2ItemText tag, name, namespace_name, frames; size_t attribute_count; uint32_t bound_flags; uint32_t cooldown_frames; Sf2ItemText cooldown_button; uint32_t impulse_bits[3]; uint32_t hit_effect_scale_bits; uint32_t additional_damage_bits; Sf2ItemText interval_name, interval_type; uint32_t hit_flags[4]; Sf2ItemText bullet_type; Sf2ItemText provoke_trigger; uint32_t lifesteal_damage_part_bits; uint32_t health_change_bits; uint32_t effect_type; Sf2ItemText icon_image, icon_stack; uint32_t icon_show_expiration, icon_expiration_ver; } Sf2PerkModPayload;
/* All 21 Perk Action kinds supported: ModIcon/ModAttributes/ClearMods/ModFlag/DisableInterval/AddBullets/AddMagicCharge/SetHit/SetModFrames/ApplyModEffect/ModHealthChange/Provoke/Lifesteal/ModInvisibility/SetTactic/ModVariable/SetVariable/SetCooldown/ChangeImpulse/ChangeHitEffectScale/ChangeAdditionalDamageValue. Attributes are selected in
 * Settings order, including present empty values. Unknown attributes ignored.
 * Outputs atomic; input/output arrays must not overlap. All spans borrowed. Compile nonempty Frames and every
 * selected Attribute into persistent programs; no precomputed query values.
 * For ModVariable, AddBullets and AddMagicCharge the output is exactly one
 * {"Value", text} entry, including absent/empty Value. Compile that entry
 * unconditionally; for ModVariable payload.name is the exact variable key
 * (retained=1); for AddBullets payload.bullet_type is exact BulletType (empty
 * when absent) and retained=0; for AddMagicCharge retained=0. Base Frames
 * remains independent in all three.
 * SetVariable always emits Value, MinValue, MaxValue in that order (empty
 * text when absent). Compile all three into independent persistent programs.
 * bound_flags bit 0/1 enables MinValue/MaxValue by attribute PRESENCE, even
 * when empty. Absent disabled bounds still have parsed empty Root trees.
 * SetCooldown emits no expression attributes: cooldown_frames is parsed from
 * raw Frames, cooldown_button is exact Button (empty when absent). Optional
 * base Frames remains a separate persistent interpreter, evaluated in queue.
 * ChangeImpulse parses exact MultiplierX/Y/Z once as strtod prefix -> float,
 * no expressions/fallback. Missing/empty attributes produce +0. request numeric
 * scratch must hold the longest present multiplier plus NUL; output remains
 * atomic on failure. Scratch must not overlap input or output arrays.
 * ChangeHitEffectScale uses the same raw float path for exact Scale, with
 * missing/empty Scale = +0 and no expressions or dependence on base Frames.
 * ChangeAdditionalDamageValue parses exact Value through the independently
 * compared float path; missing/empty Value = +0. It is retained.
 * DisableInterval copies exact IntervalName/IntervalType, missing/empty = "".
 * Nonempty Type takes priority even for unknown types (enum 0); no expressions.
 * It is nonretained. Optional base Frames remains independent.
 * SetHit parses exact Critical/Block/Shock/Disarm into hit_flags[0..3] via
 * pugixml as_int (0xffffffff when absent; present empty "" parses as 0).
 * Nonempty Damage emits one {"Damage", text} attribute; absent or empty Damage
 * emits zero attributes. Nonretained; optional base Frames stays independent.
 * SetTactic (kind 16) is nonretained, emits zero expression attributes, and
 * reads exact Name (empty when absent) into both base Name (+0x1c) and
 * tactic name (+0x44); optional base Frames remains independent.
 * Provoke (kind 13) is nonretained, emits zero expression attributes, and
 * reads exact Trigger (empty when absent) into provoke_trigger (+0x44);
 * optional base Frames remains independent.
 * Lifesteal (kind 14) is nonretained, emits zero expression attributes, and
 * parses exact DamagePart through the xml float path (missing/empty = +0) into
 * lifesteal_damage_part_bits (+0x44); optional base Frames stays independent.
 * ModHealthChange (kind 12) is retained (retained=1), emits zero expression
 * attributes, and parses exact PerFrameValue through the xml float path
 * (missing/empty = +0) into health_change_bits (+0x44); optional base Frames
 * stays independent. Apply registers the record without changing health; each
 * timer tick (0x4a7010d8) invokes 0x4a40ab44 when Fight is present BEFORE
 * checking Frames/expiration.
 * ApplyModEffect (kind 11) is nonretained (retained=0), emits zero expression
 * attributes, reads exact Name into base Name (+0x1c/+0x44), and classifies
 * exact Type=="Pulse" as effect_type=1 (all other/missing/empty values = 0);
 * optional base Frames stays independent.
 * ModIcon (kind 1) is retained (retained=1), emits zero expression attributes,
 * reads exact Image/Stack (empty when absent), ShowExpiration via pugixml
 * as_bool (1 iff first char is 1/t/T/y/Y, else 0), and ExpirationVer via
 * pugixml as_int (0 when absent/empty); optional base Frames stays independent. */
Sf2AnimResult sf2_perk_mod_payload(Sf2PerkModPayload *out, const Sf2PerkModRequest *request,
    const Sf2ItemText *definitions, size_t count, Sf2PerkParameter *attributes, size_t capacity);
typedef struct { Sf2ItemText name; Sf2PerkStringProgram expression; } Sf2PerkModAttribute;
typedef struct {
    Sf2PerkModPayload payload;
    uint32_t owner, perk_id;
    Sf2PerkStringProgram frames;
    Sf2PerkModAttribute *attributes;
    uint32_t perk_identity; /* distinct private instances may share perk_id */
    /* SetModFrames has an independent embedded interpreter. Compile it even
     * for absent/empty Frames; the optional base Frames program is separate. */
    Sf2PerkStringProgram set_frames;
    Sf2ItemText perk_name; /* borrowed parent Perk name, used by 6fd408 */
    Sf2ItemText perk_icon_dir; /* borrowed parent Perk+0x3c, used by 6fd790 */
    Sf2ItemText perk_default_icon; /* borrowed parent Perk+0x48, used by 6fd790 */
} Sf2PerkModData;
typedef struct {
    uint32_t enemy, is_player;
    Sf2PerkNamedNumber *attributes;
    size_t count, capacity;
    uint32_t *damage_perks;
    size_t damage_count, damage_capacity;
} Sf2PerkModActor;
typedef struct { Sf2ItemText name, attribute; uint32_t limit_bits; } Sf2PerkModAspect;
typedef struct Sf2PerkModRecord {
    Sf2PerkModData *data;
    uint32_t expired, source, target, elapsed_bits, frames;
} Sf2PerkModRecord;
typedef struct { Sf2PerkModRecord **records; size_t count, capacity; } Sf2PerkModState;
typedef struct { Sf2ItemText name; Sf2PerkModState values; } Sf2PerkModNamespace;
/* Unused entries must already have their caller-owned values buffers/capacity.
 * A missing name inserts an empty entry, preserving that preallocated buffer. */
typedef struct { Sf2PerkModNamespace *entries; size_t count, capacity; } Sf2PerkModNamespaces;
typedef struct Sf2PerkModFight Sf2PerkModFight;
typedef struct Sf2PerkProvoke Sf2PerkProvoke;
typedef struct { Sf2ItemText name; uint32_t flag; } Sf2PerkModConsumable;
/* Mutable binary32 variable map for each runtime actor. Keys are unique,
 * borrowed and exact (including empty); capacity and storage belong to caller.
 * Queries must refresh their live views after insertion as well as overwrite. */
typedef struct { Sf2PerkNamedNumber *values; size_t count, capacity; } Sf2PerkModVariables;
typedef struct { uint32_t perk_id, time; } Sf2PerkModUse;
/* Current account consumable flags and player-result append projection for
 * 6fd408. This does not construct Account/Fight or own C++ command objects.
 * A NULL start_usage means unavailable account flags, not an empty account. */
typedef struct {
    const Sf2PerkModConsumable *flags;
    size_t flag_count;
    uint32_t player_result_present, time;
    Sf2PerkModUse *uses;
    size_t count, capacity;
} Sf2PerkModStartUsage;
/* SetCooldown model fields in enum order Punch/Kick/Ranged/RaidCharge.
 * active is a raw byte; elapsed/frames preserve their original 32-bit bits. */
typedef struct { uint32_t active, elapsed_bits, frames; } Sf2PerkCooldownSlot;
typedef struct { Sf2PerkCooldownSlot slots[4]; } Sf2PerkCooldownActor;
/* Current Fight indicator +1b8 and its +1d4/+1d0 outputs. Four indicators
 * in the same enum order as slots; SetCooldown leaves Magic untouched. */
/* Already registered real Fight listener 4076ac. Observer 202560/202330 executes
 * every member registered for event 12 in the original order.
 * These are field bindings, never callbacks or precomputed notification results. */
typedef struct { uint32_t actor; Sf2PerkCooldownIndicator *indicators; } Sf2PerkCooldownListener;
typedef struct {
    Sf2PerkCooldownActor *actors;
    size_t actor_count;
    Sf2ItemText *misses; /* borrowed exact MovesMaps button keys, enum=0 */
    size_t miss_count, miss_capacity;
    const Sf2PerkCooldownListener *listeners;
    size_t listener_count;
} Sf2PerkCooldown;
/* Real pugixml as_int: decimal or detected hex prefix, saturation, no RPN.
 * Unlike Frames interpreter conversion, a parsed zero stays zero. */
Sf2AnimResult sf2_perk_cooldown_integer(Sf2ItemText text, uint32_t *value);
/* MovesMaps map 0 lookup/insert, reset -> real Fight notification-12 listener
 * -> signed max(Frames,1) install. Missing context is UNSUPPORTED. Earlier
 * map inserts/resets/listener effects survive a subsequent error. Unknown
 * enums (including Magic=16) have no model effect and tolerate null target. */
Sf2AnimResult sf2_perk_cooldown_apply(Sf2PerkCooldown *cooldown, uint32_t target,
    Sf2ItemText button, uint32_t frames);
/* ChangeImpulse 497804 model fields +764/+768/+76c, stored as raw bits.
 * This is the current multiplier state, not a new velocity or HP effect. */
typedef struct { uint32_t bits[3]; } Sf2PerkImpulse;
/* Pugixml as_float: decimal/hex strtod prefix -> binary32. Zero stays zero,
 * no string interpreter, RPN or default-6 formatting. Scratch is caller-owned. */
Sf2AnimResult sf2_perk_xml_float(Sf2ItemText text, void *scratch, size_t size,
    uint32_t *value);
/* Source actor embedded Hit fields mutated by SetHit 6fca30:
 * source+0x1a4 (Hit+0x34 damage), source+0x1a8 (Hit+0x38 raw_damage),
 * source+0x1c2..+0x1c5 (Hit+0x52..+0x55 block/critical/shock/disarm).
 * Untouched flags preserve their prior raw bytes (including 165/255). */
typedef struct {
    uint32_t damage_bits, raw_damage_bits;
    uint32_t block, critical, shock, disarm;
} Sf2PerkHitFields;
/* Already registered real Fight listener 4076ac for event 12 / button 16 (Magic).
 * Magic indicator is hud+0x2e8+0x134; duration=-1 skips rate (+0x1d4) and writes
 * only target (+0x1d0) after the strictly ordered 97..100 visual clamp.
 * These are direct field bindings, never callbacks or precomputed answers. */
typedef struct {
    uint32_t actor;
    Sf2PerkCooldownIndicator *indicator;
} Sf2PerkMagicListener;
typedef struct {
    Sf2PerkMagicActor *actors;
    size_t actor_count;
    const Sf2PerkMagicListener *listeners;
    size_t listener_count;
} Sf2PerkMagic;
/* 4a496d3c -> 4a496e1c -> optional 4a202560(12, {16, frac_or_1, -1, -1}) -> 4a4076ac.
 * Adds amount to target+0x6ec when target+0x6f0 == 0 (ordered >1 -> 1, ordered <0 -> +0,
 * preserving -0 and NaN), then normalizes root via parent (+0x620) chain: ordered >=1
 * increments magic_bullet and resets charge to +0; signed >1 clamps magic_bullet to 1.
 * Notifies registered Magic listeners only when (root.is_player & 255) != 0. */
Sf2AnimResult sf2_perk_magic_charge_apply(Sf2PerkMagic *magic, const Sf2PerkModActor *actors,
    size_t actor_count, uint32_t target, uint32_t amount_bits);
/* 4a6fbbd8 bullet-type filter + 4a496dd0 -> 4a496e1c -> optional Fight listener 4a4076ac.
 * Exact BulletType=="MagicBullet" adds delta to target+0x6f0 with uint32 wrap,
 * increments target+0x684 (magic_spends) first when (int32_t)delta < 0, then
 * normalizes/clamps/notifies root via parent (+0x620) chain. Any other BulletType
 * (including RaidChargeBullet, empty or unknown) is a no-op and tolerates NULL target. */
Sf2AnimResult sf2_perk_add_bullets_apply(Sf2PerkMagic *magic, const Sf2PerkModActor *actors,
    size_t actor_count, uint32_t target, Sf2ItemText bullet_type, uint32_t delta);
/* CCSprite visibility and batch-node dirty flags (4a10335c -> 4a027954 / 4a042b30):
 * visible (+0xdc), batch_node (+0x10c != 0), dirty (+0x110), recursive_dirty (+0x111). */
typedef struct {
    uint32_t visible, batch_node, dirty, recursive_dirty;
} Sf2PerkVisibilitySprite;
/* One bone-capsule renderable in 4a4a8b0c: sprites in exact original call order
 * +0x138 (0), +0x140 (1), +0x13c (2). */
typedef struct {
    Sf2PerkVisibilitySprite *sprites[3];
} Sf2PerkVisibilityPart;
/* One SkeletonRenderer entry (+0x128..+0x12c): actor index, visible byte (+4), parts (+8/+0xc). */
typedef struct {
    uint32_t actor, visible;
    const Sf2PerkVisibilityPart *parts;
    size_t part_count;
} Sf2PerkVisibilityEntry;
typedef struct {
    Sf2PerkVisibilityEntry *entries;
    size_t entry_count;
} Sf2PerkVisibility;
/* 4a6fb1b8 / 4a700c34 case 0xf -> 4a40b268 -> 4a40b17c -> 4a4a8b0c -> 4a10335c.
 * No-op when fight_present == 0 (tolerates NULL visibility and NULL target).
 * When fight_present != 0, finds first entry matching target (UINT32_MAX never
 * matches), writes entry->visible = visible & 255, then updates each part's
 * sprites in exact +0x138 -> +0x140 -> +0x13c order. */
Sf2AnimResult sf2_perk_invisibility_apply(Sf2PerkVisibility *visibility,
    uint32_t fight_present, uint32_t target, uint32_t visible);
/* One loaded AI tactic in global vector 0x4a902b18..0x4a902b1c (0x4a42e3ac).
 * 0x4a42dcf4 linearly scans by exact name (0x4a435898 = tactic+8) and returns
 * the FIRST matching non-zero handle (0 represents NULL Tactic*). */
typedef struct {
    Sf2ItemText name;
    uint32_t handle;
} Sf2PerkTacticEntry;
/* Live global tactics registry (0x4a902b18..0x4a902b24) and per-actor
 * Computer+0x6c current tactic handle (via ModelObject+0x634).
 * fallback_handle models 0x4a902b24 (0 in .bss by default). */
typedef struct {
    const Sf2PerkTacticEntry *entries;
    size_t entry_count;
    uint32_t fallback_handle;
    uint32_t *actor_tactics;
    size_t actor_count;
} Sf2PerkTactics;
/* 4a6fb4d0 -> 4a49721c -> 4a443294 -> 4a42dcf4 -> 4a435898.
 * Independent of Fight singleton. Linearly scans entries by exact C-string
 * name (first match wins; miss yields fallback_handle) and writes
 * actor_tactics[target] ONLY when the resolved handle != 0 (strne). */
Sf2AnimResult sf2_perk_tactic_apply(Sf2PerkTactics *tactics, uint32_t target,
    Sf2ItemText name);
/* Live Fight health context (Fight+0x22c -> +0x140 fight_type, 4a2a1734)
 * and per-actor health/converter/Hit+0x58 fields. When fight_type == 0,
 * 4a40ab44 returns 0 immediately without modifying health_bits or is_dead. */
typedef struct {
    Sf2PerkHealthActor *actors;
    size_t actor_count;
    uint32_t fight_type;
} Sf2PerkHealth;
/* 4a40ab44 -> 4a2a1734 -> 4a497298/4a6d541c -> 4a6d54b8 -> info+0x106 = 1.
 * When fight_type == 0, no-op. Otherwise adds delta_bits to target health_bits
 * (ordered < 0 -> +0, else ordered > max_health -> max_health, preserving -0
 * and NaN) and writes is_dead = 1 ONLY when ordered health <= 0.0f (NaN leaves
 * is_dead untouched). */
Sf2AnimResult sf2_perk_health_add(Sf2PerkHealth *health, uint32_t target,
    uint32_t delta_bits);
/* 4a6fb13c -> 4a40b268 -> 4a6d540c -> 4a495b08/4a49788c -> 4a40ab44.
 * Fight-singleton-gated: when fight_present == 0, immediate safe no-op
 * (tolerates NULL health/hits/target/source). Otherwise computes
 *   (damage_part * hits[source].damage) *
 *   (actors[target].enemy.damage_converter / hit_player[source].damage_converter)
 * in exact binary32 order and delegates to sf2_perk_health_add on target. */
Sf2AnimResult sf2_perk_lifesteal_apply(Sf2PerkHealth *health,
    const Sf2PerkModActor *actors, size_t actor_count,
    const Sf2PerkHitFields *hits, uint32_t fight_present,
    uint32_t source, uint32_t target, uint32_t damage_part_bits);
/* One HUD PerkIcon widget (+0x128 ModRecord* identity, +0x160 pulse counter,
 * +0x140 active byte, +0x141 fading byte) inside
 * Fight+0x138->+0x12c->(+0x140 player / +0x144 enemy)->+0x174->+0x134. */
typedef struct {
    const Sf2PerkModRecord *record;
    uint32_t pulse_count;
    uint32_t active;
    uint32_t fading;
} Sf2PerkIcon;
/* Non-graphical ModIcon add handoff delivered to 4a3f8048 -> 4a3f7a20
 * (the Cocos2d PerkIcon/PerkIconStack PNG/font constructor boundary). */
typedef struct {
    const Sf2PerkModRecord *record;
    Sf2ItemText icon_path;
    Sf2ItemText stack;
    uint32_t show_expiration;
    uint32_t expiration_ver;
} Sf2PerkIconAdd;
typedef struct {
    Sf2PerkIcon *icons;
    size_t count, capacity;
    Sf2PerkIconAdd *adds;
    size_t add_count, add_capacity;
    char *path_buffer;
    size_t path_used, path_capacity;
} Sf2PerkIconPanel;
typedef struct {
    Sf2PerkIconPanel *player_panel; /* hud + 0x140 -> +0x174; NULL = absent */
    Sf2PerkIconPanel *enemy_panel;  /* hud + 0x144 -> +0x174; NULL = absent */
} Sf2PerkModEffects;
/* Real pugixml as_bool (0x4a23831c): 1 iff non-empty and first char is
 * '1'/'t'/'T'/'y'/'Y'; else 0 (no whitespace skipping). */
Sf2AnimResult sf2_perk_xml_bool(Sf2ItemText text, uint32_t *value);
/* 4a494d84 -> 4a40b268 -> 4a40b214 -> 4a495b88 -> 4a405fd0/4a405fd8 -> 4a401fb8 -> 4a3f681c.
 * Fight-singleton-gated: when fight_present == 0, immediate safe no-op
 * (tolerates NULL effects and NULL target). Otherwise routes by
 * (actors[target].is_player & 255) to player_panel or enemy_panel (NULL panel
 * is a safe no-op) and increments pulse_count (uint32 wrap) on EVERY icon in
 * that panel whose record == matched when effect_type == 1 ("Pulse"). */
Sf2AnimResult sf2_perk_mod_effect_apply(Sf2PerkModEffects *effects,
    const Sf2PerkModActor *actors, size_t actor_count,
    uint32_t fight_present, uint32_t target,
    const Sf2PerkModRecord *matched, uint32_t effect_type);
/* 4a494d50 -> 4a40b268 -> 4a40b1b4 -> 4a495b88 -> 4a405fd0/4a405fd8 -> 4a401fa8/4a401fc8.
 * Fight-singleton-gated: when fight_present == 0, immediate safe no-op
 * (tolerates NULL effects and NULL target). Otherwise routes by
 * (actors[target].is_player & 255) to player_panel or enemy_panel (NULL panel
 * is a safe no-op):
 * - undo == 0: records the non-graphical add-icon handoff (resolved icon_path,
 *   stack, show_expiration, expiration_ver) at the 4a3f8048 -> 4a3f7a20 boundary.
 * - undo != 0: real 4a3f6888 behavior, scanning icons for the FIRST entry with
 *   record == rec and writing active = 0, fading = 1 (stopping after first match). */
Sf2AnimResult sf2_perk_mod_icon_apply(Sf2PerkModEffects *effects,
    const Sf2PerkModActor *actors, size_t actor_count,
    uint32_t fight_present, const Sf2PerkModRecord *rec, uint32_t undo);
typedef struct {
    Sf2PerkConditionRuntime *expressions;
    Sf2PerkModActor *actors;
    size_t actor_count;
    Sf2PerkModNamespaces *namespaces;
    const Sf2PerkModAspect *aspects;
    size_t aspect_count;
    uint32_t level, range_bits, per_level, fight_present;
    Sf2PerkModFight *fight;
    Sf2PerkModStartUsage *start_usage;
    Sf2PerkModVariables *variables; /* actor_count entries; NULL = unavailable */
    Sf2PerkCooldown *cooldown; /* live model/listener fields and MovesMaps misses */
    Sf2PerkImpulse *impulses; /* actor_count entries; NULL = unavailable */
    uint32_t *hit_effect_scales; /* raw target+770 bits, actor_count entries */
    uint32_t *additional_damage_values; /* raw target+774 bits, actor_count entries */
    Sf2PerkLiveIntervals *intervals; /* live playback vector per actor; NULL = unavailable */
    Sf2PerkHitFields *hits; /* source embedded Hit fields per actor; NULL = unavailable */
    uint32_t hit_actor; /* actor whose +0x170 backs Fight+0x1f4/Namespace; UINT32_MAX = none */
    Sf2PerkMagic *magic; /* live MagicCharge actor/listener fields; NULL = unavailable */
    Sf2PerkVisibility *visibility; /* live Fight SkeletonRenderer entries; NULL = unavailable */
    Sf2PerkTactics *tactics; /* live AI tactics table and per-actor Computer+0x6c; NULL = unavailable */
    Sf2PerkProvoke *provoke; /* live Perk+0xcc triggers, registered Fight actors and spare PerkStates */
    Sf2PerkHealth *health; /* live Fight+0x22c fight_type and per-actor health/converter fields */
    Sf2PerkModEffects *effects; /* live Fight+0x138 HUD icon panels; NULL = unavailable */
} Sf2PerkModRuntime;
/* 6fb1e0 ->494d20/494d28 ->44e518/44e5b0. Exact Type classifier 47010c,
 * captured old end, separate erase index, skipped shifted entries and stale
 * tail. No object destruction/undo/notification; empty filters tolerate NULL.
 * Pointer arrays and objects remain borrowed/alive, including erased slots. */
Sf2AnimResult sf2_perk_disable_interval(Sf2PerkLiveIntervals *intervals,
    Sf2ItemText name, Sf2ItemText type);
/* Bounded live manager projection: states are in actor/Perk registration
 * order, candidates in their original per-actor event-index order. Multiple
 * Trigger belonging to one Perk share a state. Constructors/index building,
 * observer registrations and full C++ destruction are separate boundaries.
 * All storage/keys/programs are borrowed. Pool allocation is monotonic: even
 * cleared, retired and stale-tail records must remain alive. */
typedef struct {
    uint32_t owner, perk_identity, enabled;
    Sf2PerkModState active, pending;
    Sf2PerkModRecord *pool;
    size_t used, capacity;
    Sf2ItemText *old_names; /* previous non-null ModExpires values, state+0x28 */
    size_t old_count, old_capacity;
} Sf2PerkModPerkState;
typedef struct {
    Sf2PerkModPerkState *state;
    uint32_t event_mask;
    Sf2PerkPredicate *events;
    size_t event_count;
    Sf2PerkPredicate *conditions;
    size_t condition_count;
    Sf2PerkModData *const *actions;
    size_t action_count;
} Sf2PerkModTrigger;
typedef struct { uint32_t identity, owner; } Sf2PerkModParent;
struct Sf2PerkModFight {
    Sf2PerkEventNamespace *event_namespace;
    const Sf2PerkPredicateActor *actors;
    size_t actor_count;
    Sf2PerkModPerkState *const *states;
    size_t state_count;
    const Sf2PerkModTrigger *triggers;
    size_t trigger_count;
    Sf2PerkModState retired; /* Fight+0x1e8, append AFTER nested delivery */
    /* Reusable predicate snapshots. No nested delivery occurs while these
     * are in use: Actions queue first, then flush after all predicates. */
    Sf2ItemText *local_names, *namespace_names;
    size_t local_capacity, namespace_capacity;
    Sf2PerkModifierNamespace *namespace_views;
    size_t namespace_view_capacity;
    Sf2PerkModParent *parents; /* live Perk+0xe8, shared across actor registrations */
    size_t parent_count;
    uint32_t depth; /* internal; initialize zero; bounded to 32 */
    /* Optional live PerkManager binding set by sf2_perk_manager_init (NULL = legacy projection). */
    void *manager_context;
    Sf2AnimResult (*manager_deliver)(void *manager_context, Sf2PerkModRuntime *runtime,
        uint32_t emitter, uint32_t code);
    Sf2PerkModPerkState *(*manager_find_state)(void *manager_context,
        const Sf2PerkModState *active);
};
/* One Trigger entry in a Perk's trigger vector (Perk+0xcc..+0xd0), in XML order.
 * Provoke (0x4a7013e4) matches exact name against data->payload.provoke_trigger
 * for all triggers sharing data->perk_identity, ignores Events and association
 * enabled byte, does not overwrite parent Perk+0xe8 owner, evaluates Conditions
 * against the single pre-scan local modifier snapshot of (target, perk_identity),
 * and executes every passing trigger synchronously via 0x4a700298. */
typedef struct {
    uint32_t perk_identity;
    Sf2ItemText name;
    Sf2PerkPredicate *conditions;
    size_t condition_count;
    Sf2PerkModData *const *actions;
    size_t action_count;
} Sf2PerkProvokeTrigger;
/* Live Provoke projection attached to Sf2PerkModRuntime:
 * triggers: all Perk+0xcc triggers across active Perks in XML order.
 * actor_entries: actors registered in Fight+0x1dc..+0x1e0 (0x4a7013e4 phase 2).
 * extra_states: caller-provided spare PerkStates dynamically claimed by
 *   0x4a700298 when target is in actor_entries but lacks a PerkState for
 *   (target, perk_identity). Buffers inside each spare state are caller-owned.
 * matched: reusable stack-discipline scratch for nested 0x4a7013e4 calls. */
struct Sf2PerkProvoke {
    const Sf2PerkProvokeTrigger *triggers;
    size_t trigger_count;
    const uint32_t *actor_entries;
    size_t actor_entry_count;
    Sf2PerkModPerkState *const *extra_states;
    size_t extra_count, extra_capacity;
    const Sf2PerkProvokeTrigger **matched;
    size_t matched_used, matched_capacity;
};
/* 700814 normal delivery (HitPreCrit=5, HitPostCrit=6, PostHit=7, ModExpires=11)
 * with non-null Fight.Namespace: indexed candidates,
 * enabled associations, local-name copy, Events then Conditions, 6ff9f0-style
 * queue of ALL Frames before bodies, then 700238/7001b4 ordered flush. Empty
 * observer list is the supported projection; no callback replaces delivery.
 * Conditions namespace misses are mirrored into the live modifier map even
 * on subsequent error. Previous effects survive errors. No concurrent entry.
 */
Sf2AnimResult sf2_perk_mod_deliver(Sf2PerkModRuntime *runtime, uint32_t emitter,
    uint32_t code);
/* 6fb5d0 / 6fcc1c: signed atoi prefix; zero falls back to real RPN and
 * saturated VCVT.S32.F64. Invalid unsafe original RPN is refused. */
Sf2AnimResult sf2_perk_action_integer(Sf2ItemText text, void *scratch, size_t size, uint32_t *value);
/* 6fb678: float(strtod prefix); nonzero (including NaN) returns immediately.
 * A zero result runs real numeric RPN, then narrows double to binary32. */
Sf2AnimResult sf2_perk_action_float(Sf2ItemText text, void *scratch, size_t size, uint32_t *value);
Sf2AnimResult sf2_perk_mod_transform(const Sf2PerkModAspect *aspect, uint32_t raw,
    uint32_t level, uint32_t range_bits, uint32_t per_level, uint32_t *value);
/* Bounded 6ff11c dispatch for all 21 Perk Action kinds (1 and 3..22). ModVariable assigns the single
 * Value expression to target's map; expiration reevaluates base Frames only,
 * with no Value evaluation, restoration, subtraction or PerkStart decrement.
 * SetVariable runs Value then each enabled bound, converting/clamping after
 * each run with ordered float comparisons. It is NOT retained, never undoes
 * the assignment, and does not decrement PerkStart. MinValue > MaxValue is
 * applied sequentially; NaN comparisons never select the bound.
 * ChangeImpulse assigns parsed raw XYZ multiplier bits to target in that order,
 * without evaluation, arithmetic, retention, notification or PerkStart.
 * Normal parsed ChangeImpulse is nonretained. Explicit removal of a provided
 * active record nevertheless runs 700c34/497828: reevaluate base Frames, then
 * reset XYZ to 1.0 (never restore prior bits); no retained ModExpires follows.
 * ChangeHitEffectScale assigns parsed Scale bits through 497848, likewise
 * nonretained/no notification/no PerkStart. Explicit removal of an indexed
 * record reevaluates Frames and runs 497854 to reset Scale to 1.0.
 * ChangeAdditionalDamageValue first assigns raw Value through 497864, then
 * checks the current parent owner isPlayer byte and uniquely appends perk_id
 * to SOURCE's damage_perks. No PerkStart decrement. Normal retention and
 * ModExpires apply; removal reevaluates Frames and resets target+774 to +0,
 * without restoring a prior Value or removing the statistical perk ID.
 * Record storage provided per input,
 * never reclaimed/reused while active OR referenced by a namespace. Clear
 * marks local records first, then namespace records, without a target filter.
 * End-of-batch sweep reevaluates Frames/Attributes, then removes local records.
 * Fight-present expiration requires a configured Fight below; missing setup
 * returns UNSUPPORTED before undo. Delivery runs actual C predicates/actions.
 * Successful earlier writes/insertions survive later errors. Trees, data,
 * inserted attribute/namespace names and every referenced record are borrowed;
 * data/keys must live until all references are removed. No reentry/concurrency.
 * This is not the full C++ modifier/Trigger destructor or manager. */
Sf2AnimResult sf2_perk_mod_batch(Sf2PerkModState *state, Sf2PerkModRecord *records,
    Sf2PerkModData *const *data, size_t count, uint32_t incoming, uint32_t source, Sf2PerkModRuntime *runtime);
Sf2AnimResult sf2_perk_mod_sweep(Sf2PerkModState *state, Sf2PerkModRuntime *runtime);
/* Timer captures the original end. Erase shifts entries but leaves the stale
 * tail: some entries are skipped, the last allocation may be undone twice.
 * Caller must preserve the whole original buffer and records through the tick. */
Sf2AnimResult sf2_perk_mod_tick(Sf2PerkModState *state, Sf2PerkModRuntime *runtime);
/* Direct checked attribute apply/undo, reevaluating expressions both times. */
Sf2AnimResult sf2_perk_mod_attributes(Sf2PerkModRecord *record, Sf2PerkModRuntime *runtime, uint32_t undo);
/* Low-level primitives shared by PerkManager (0x4a6ff9f0 / 0x4a700298 / 0x4a6ff11c / 0x4a700c34). */
Sf2AnimResult sf2_perk_mod_prepare(Sf2PerkModRecord *rec, Sf2PerkModData *data,
    uint32_t incoming, uint32_t source, Sf2PerkModRuntime *runtime);
Sf2AnimResult sf2_perk_mod_dispatch(Sf2PerkModState *state, Sf2PerkModRecord *rec,
    Sf2PerkModRuntime *runtime);
Sf2AnimResult sf2_perk_mod_remove(Sf2PerkModState *state, Sf2PerkModRecord *rec,
    Sf2PerkModRuntime *runtime);
Sf2AnimResult sf2_perk_mod_namespace_views(Sf2PerkModFight *fight, Sf2PerkModRuntime *runtime,
    Sf2PerkModifierNamespaces *map);
Sf2AnimResult sf2_perk_mod_namespace_reconcile(Sf2PerkModRuntime *runtime,
    const Sf2PerkModifierNamespaces *map);
Sf2AnimResult sf2_perk_mod_event_slot(Sf2PerkEventNamespace *ns, const char *key,
    Sf2PerkNamespaceEntry **out);
#ifdef __cplusplus
}
#endif
#endif
