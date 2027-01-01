#ifndef SF2_MOVE_TRANSITION_H
#define SF2_MOVE_TRANSITION_H

#include <stddef.h>
#include <stdint.h>

#include "sf2/model_play.h"
#include "sf2/input_keys.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 Move transitions: the caller 0x4a483b00 of the deferred-Move
 * setter 0x4a494ab8 and the Conditions it evaluates.
 *
 *   0x4a483b00(model, conditions_context, move, sign)
 *     for (record : *(move+0x94) +0x40..+0x44)          MoveInfo transitions
 *         if (0x4a47ffe0(record, context)) {
 *             resume = byte record+0; frame = record+4; goto set;
 *         }
 *     resume = 0; frame = -1;
 *   set:
 *     0x4a494ab8(model, move, sign, resume, frame)       sf2_model_object_set_pending
 *
 *   0x4a47ffe0(record, context): for (c : record +0x8..+0xc)
 *       if (!c->vtable[+8](c, context)) return 0;         short circuit
 *     return 1;
 *
 * Records are parsed by 0x4a47a7e0 from <Transitions>: 0x14 bytes, byte +0
 * is 0 for FirstFrame and 1 for FrameShift (FrameShift wins when both are
 * present), +4 the pugixml as_int of that attribute, +0x8..+0x10 the
 * Conditions vector of 0x4a47a3e4 (factory 0x4a465374, then the base parse
 * 0x4a458ab0: Not (+0xc, as_bool), Player (+0x10, 0x4a704424: Me 1, Enemy 2,
 * Parent 3, Child 4, Both 5, Null 0)).
 *
 * Predicates of the Move-Condition kinds used by every original transition
 * (vtable +8):
 *   kind 10  CurrentAnimation 0x4a45973c (vtable 0x4a8d0df0, ctor 0x4a45999c)
 *   kind 9   CurrentInterval  0x4a45b390 (vtable 0x4a8d0f08, ctor 0x4a45b4f4)
 *   kind 8   Operator         0x4a45cfb4 (vtable 0x4a8d0fb0, ctor 0x4a45d088)
 *   kind 1   RoundStage       0x4a4634fc (vtable 0x4a8d1138, ctor 0x4a463624)
 *   kind 20  ModExists        0x4a461cc0 (vtable 0x4a8d0fe8, ctor 0x4a45d630)
 *   kind 17  Name             0x4a462434 (vtable 0x4a8d1058, ctor 0x4a4624d8)
 *   kind 6   Player           0x4a463218 (vtable 0x4a8d1100, ctor 0x4a463294)
 *   kind 12  RoundResult      0x4a463a78 (vtable 0x4a8d1170, ctor 0x4a463b6c)
 *   kind 14  Bullets          0x4a459248 (vtable 0x4a8d0db8, ctor 0x4a459320)
 *   kind 7   Health           0x4a45b0a4 (vtable 0x4a8d0ed0, ctor 0x4a45b150)
 *   kind 11  PhysicsFrameNumber 0x4a462f30 (vtable 0x4a8d10c8, ctor 0x4a46300c)
 *   kind 4   Keys             0x4a45c438 (vtable 0x4a8d0f78; direct set
 *            +0x14, mirrored set +0x58, see sf2_condition_keys_eval)
 *   kind 2   Distance  0x4a45a83c (vtable 0x4a8d0e60, ctor 0x4a45ab08) and
 *   kind 0x16 Direction 0x4a459cdc (vtable 0x4a8d0e28, ctor 0x4a45a138), only
 *            through the *_points evaluators and with their points set
 *            (move_points.h)
 *   kind 0x15 Event 0x4a45aeb8 -> 0x4a466060, only through the *_event
 *            evaluators and with its event set; the nested event must be a
 *            Hit (0x4a467aa4) or a named AnimationEnd (0x4a467070) with Player Me
 * Any other kind is refused with SF2_ANIM_UNSUPPORTED before any write.
 *
 * The context is the ModelConditions object the selector passes (caller
 * 0x4a4872c0 / 0x4a487ac0: *(selector+0x3c)[candidate[3]]); its fields are
 * typed views here, never precomputed answers. */

#define SF2_MOVE_CONDITION_ROUND_STAGE 1u
#define SF2_MOVE_CONDITION_DISTANCE 2u
#define SF2_MOVE_CONDITION_KEYS 4u
#define SF2_MOVE_CONDITION_PLAYER 6u
#define SF2_MOVE_CONDITION_HEALTH 7u
#define SF2_MOVE_CONDITION_OPERATOR 8u
#define SF2_MOVE_CONDITION_CURRENT_INTERVAL 9u
#define SF2_MOVE_CONDITION_CURRENT_ANIMATION 10u
#define SF2_MOVE_CONDITION_PHYSICS_FRAME 0xbu
#define SF2_MOVE_CONDITION_ROUND_RESULT 0xcu
#define SF2_MOVE_CONDITION_BULLETS 0xeu
#define SF2_MOVE_CONDITION_NAME 0x11u
#define SF2_MOVE_CONDITION_MOD_EXISTS 0x14u
#define SF2_MOVE_CONDITION_EVENT 0x15u
#define SF2_MOVE_CONDITION_DIRECTION 0x16u
#define SF2_MOVE_CONDITION_MAX_DEPTH 16u
#define SF2_MOVE_TRANSITION_NONE 0xffffffffu
/* Port limit: each list of the context KeyInfo may hold at most this many
 * keys (the matcher's per-slot scratch lives on the stack). Larger lists
 * are refused with SF2_ANIM_UNSUPPORTED before any write. */
#define SF2_MOVE_CONDITION_KEYS_CAPACITY 64u

/* A std::string as begin/length. ARM32: 8 bytes. */
typedef struct {
    const char *data;
    uint32_t length;
} Sf2MoveText;

/* The event of an Event condition, *(+0x14): Name +0x10, Type +0x1c, code
 * +0x8. Its third string +0x28 must be empty. negate is the condition's own
 * +0xc, read here and not from Sf2MoveCondition: an SFMV file written before
 * this kind was ported does not hold it. ARM32: 24 bytes. */
typedef struct {
    Sf2MoveText name;
    Sf2MoveText type_name;
    uint32_t type;              /* 6 Hit, 10 AnimationEnd */
    uint32_t negate;
} Sf2MoveConditionEvent;

/* The event spec a Move or Trigger is being matched with (ModelConditions
 * +0x7c), as a nested Hit reads it. ARM32: 16 bytes. */
typedef struct {
    uint32_t type;
    Sf2MoveText type_name;      /* with the temporary Type of a Hit */
    const Sf2MoveText *hit_name;    /* 0x4a4708b0 of the live Attack of my attacker (+0x1cc); NULL without one */
} Sf2MoveCurrentEvent;

typedef struct Sf2MoveCondition Sf2MoveCondition;
struct Sf2MovePointPair;

/* One parsed Move Condition. ARM32: 64 bytes.
 *   kind       base +0x8
 *   negate     base +0xc (Not)
 *   player     base +0x10
 *   name       CurrentAnimation *(+0x14) (has_name = +0x14 != NULL),
 *              CurrentInterval +0x1c..+0x20, RoundStage / ModExists
 *              +0x14..+0x18 (Name, as_string("")), Name kind +0x14..+0x18
 *              (Value, as_string(""))
 *   perk       ModExists +0x20..+0x24 (Perk, as_string(""))
 *   type       CurrentInterval +0x14 (absent 0, Attack 4, Block 5,
 *              Invulnerable 6), Operator +0x14 (Or 1, otherwise 0), Player
 *              byte +0x14 (Number as_int(1) == 1, so 0 or 1), RoundResult +0x14
 *              (Name: Victory 1, Defeat 2, otherwise 0), Bullets +0x14
 *              (Type: MagicBullet 0, RaidChargeBullet 1)
 *   round_type RoundResult +0x18 (Type: Timeout 1, Ringout 2, otherwise 0)
 *   range_min / range_max  Bullets +0x18 / +0x1c (Min as_int(0), Max
 *              as_int(2000000000); the ctor zeroes Min when the global byte
 *              0x4a90ca34 is set, which callers resolve at parse time)
 *   event      Event, in place of keys; NULL keeps the Condition refused
 *   children   Operator +0x18..+0x1c
 *   no_animation / physics: CurrentAnimation +0x18 / +0x19
 *   keys       Keys +0x14 (direct) / +0x58 (mirrored) KeyInfo; only its
 *              direct and mirrored sets are read, Not comes from negate
 *   points     Distance / Direction points (move_points.h), in place of keys;
 *              NULL keeps the Condition refused. Their caches are mutable.
 *              Distance reads value_min / value_max (Min +0x14, Max +0x18) */
struct Sf2MoveCondition {
    const Sf2MoveCondition *const *children;
    Sf2MoveText name;
    uint32_t kind;
    uint32_t player;
    uint32_t type;
    uint32_t child_count;
    uint8_t negate;
    uint8_t has_name;
    uint8_t no_animation;
    uint8_t physics;
    Sf2MoveText perk;
    union {
        const Sf2ConditionKeys *keys;
        struct Sf2MovePointPair *points;
        const Sf2MoveConditionEvent *event;
    };
    uint32_t round_type;
    int32_t range_min;
    int32_t range_max;
    float value_min;
    float value_max;
};

/* A live interval of the context vector: name +0xc..+0x10, type +0x18.
 * ARM32: 12 bytes. */
typedef struct {
    Sf2MoveText name;
    uint32_t type;
} Sf2MoveLiveInterval;

/* One active modifier of the ModelConditions mod vectors (0x24 bytes in
 * the original: +0x0 Perk string, +0xc Mod name string). ARM32: 16 bytes. */
typedef struct {
    Sf2MoveText perk;
    Sf2MoveText name;
} Sf2MoveMod;

/* ARM32: 8 bytes. */
typedef struct {
    const Sf2MoveMod *items;
    uint32_t count;
} Sf2MoveModList;

/* A vector of 12-byte std::string. ARM32: 8 bytes. */
typedef struct {
    const Sf2MoveText *items;
    uint32_t count;
} Sf2MoveTextList;

/* ModelConditions fields the predicates read. ARM32: 124 bytes.
 *   intervals    *(+0x8) vector of Interval pointers (NULL +0x8 == empty)
 *   moves        +0x14 ("$Move" candidates)
 *   animations   +0x20 / +0x2c / +0x38 / +0x44 for Player 1 / 2 / 3 / 4
 *   physics      bytes +0xac / +0xad / +0xae for Player 1 / 2 / 3
 *   round_stage  +0xa4 (RoundStage: 1 StartStance, 2 Fight, 3 EndStance,
 *                7 TryOn; any other value matches no name)
 *   mods         +0xc8 (Me) / +0xd4 (Enemy) mod vectors (ModExists)
 *   keys         *(+0x0) current KeyInfo (Keys; required whenever a Keys
 *                condition is present, as the original always reads it)
 *   keys_orientation  current KeyInfo byte +0x40
 *   direction    +0x84 (Keys picks the mirrored set when <= 0)
 *   keys_check   byte +0xa8 (0: Keys matches without comparing)
 *   model_name   +0x5c..+0x60 (Name compares Value with it)
 *   player_one   byte +0xa9 (Player compares its byte with it)
 *   round_end    +0x80 (RoundResult Type holds only for 2..5)
 *   bullets      +0xfc (MagicBullet) / +0x100 (RaidChargeBullet) counts
 *   round_over   byte +0xb8, round_won byte +0xb9 (RoundResult; under Not
 *                the predicate returns these raw bytes, not 1)
 *   health / max_health  floats +0x9c / +0xa0 (Health: health / max_health)
 *   physics_frame  +0xb0 (PhysicsFrameNumber, converted to float) */
typedef struct {
    const Sf2MoveLiveInterval *intervals;
    uint32_t interval_count;
    Sf2MoveTextList moves;
    Sf2MoveTextList animations[4];
    uint8_t physics[3];
    uint8_t reserved;
    int32_t round_stage;
    Sf2MoveModList mods[2];
    const Sf2KeyInfo *keys;
    int32_t direction;
    uint8_t keys_orientation;
    uint8_t keys_check;
    uint8_t keys_reserved[2];
    Sf2MoveText model_name;
    uint8_t player_one;
    uint8_t player_reserved[3];
    int32_t round_end;
    int32_t bullets[2];
    uint8_t round_over;
    uint8_t round_won;
    uint8_t round_reserved[2];
    float health;
    float max_health;
    int32_t physics_frame;
} Sf2MoveConditionContext;

/* One record of *(move+0x94)+0x40. ARM32: 16 bytes. */
typedef struct {
    const Sf2MoveCondition *const *conditions;
    uint32_t condition_count;
    int32_t frame;        /* +4 */
    uint8_t frame_shift;  /* +0: 1 FrameShift, 0 FirstFrame (setter resume byte) */
    uint8_t reserved[3];
} Sf2MoveTransition;

/* ARM32/native: 12 bytes. */
typedef struct {
    uint32_t value;        /* the predicate's r0 (0 or 1) */
    uint32_t predicates;   /* vtable+8 calls, nested Operator children included */
    uint32_t diagnostics;  /* "ConditionCurrentAnimation: ... wrong type" (0x4a1d5570) */
} Sf2MoveConditionResult;

/* ARM32/native: 48 bytes. */
typedef struct {
    Sf2ModelSetPendingResult pending;    /* the setter's shift */
    Sf2MoveConditionResult conditions;   /* summed over every record tested */
    uint32_t transition_index;           /* matched record, SF2_MOVE_TRANSITION_NONE */
    uint32_t records_tested;             /* 0x4a47ffe0 calls */
    int32_t frame;                       /* [sp] passed to 0x4a494ab8 */
    uint8_t resume;                      /* r3 passed to 0x4a494ab8 */
    uint8_t reserved[3];
} Sf2MoveTransitionResult;

/* One predicate (vtable +8). The condition tree is validated first:
 * unsupported kinds, NULL children/names with a nonzero count and a
 * depth beyond SF2_MOVE_CONDITION_MAX_DEPTH are refused, and so is a
 * context with NULL lists of nonzero count. result is written only on
 * success. */
Sf2AnimResult sf2_move_condition_eval(
    const Sf2MoveCondition *condition,
    const Sf2MoveConditionContext *context,
    Sf2MoveConditionResult *result);

/* 0x4a47ffe0 over one Conditions vector. An empty list is 1 and reads no
 * context (context may then be NULL). Every condition is validated before
 * the first predicate, including those a short circuit would skip. */
Sf2AnimResult sf2_move_conditions_eval(
    const Sf2MoveCondition *const *conditions,
    uint32_t count,
    const Sf2MoveConditionContext *context,
    Sf2MoveConditionResult *result);

/* The two evaluators above with Distance and Direction accepted. context is
 * Sf2MovePointContext (move_points.h); its prepared->condition is the
 * ModelConditions view. The lists of Tactics (0x4a46a5c4) use the second.
 * A point that the original would read through NULL is SF2_ANIM_UNSUPPORTED;
 * nothing is written on any refusal. */
struct Sf2MovePointContext;
Sf2AnimResult sf2_move_condition_eval_points(
    const Sf2MoveCondition *condition,
    const struct Sf2MovePointContext *context,
    Sf2MoveConditionResult *result);
Sf2AnimResult sf2_move_conditions_eval_points(
    const Sf2MoveCondition *const *conditions,
    uint32_t count,
    const struct Sf2MovePointContext *context,
    Sf2MoveConditionResult *result);
/* The second one with Event conditions compared with current. */
Sf2AnimResult sf2_move_conditions_eval_event(
    const Sf2MoveCondition *const *conditions,
    uint32_t count,
    const struct Sf2MovePointContext *context,
    const Sf2MoveCurrentEvent *current,
    Sf2MoveConditionResult *result);

/* 0x4a483b00. transitions is *(move+0x94)+0x40..+0x44 of the same Move as
 * move. Every record and condition is validated (and context whenever a
 * record has conditions), then the setter's own refusals are evaluated:
 * nothing is written unless all pass. pending/target/move/sign follow
 * sf2_model_object_set_pending. */
Sf2AnimResult sf2_move_transition_select(
    Sf2ModelPendingMove *pending,
    const Sf2ModelPlayTarget *target,
    const Sf2ModelPlayMove *move,
    const Sf2MoveTransition *transitions,
    uint32_t transition_count,
    const Sf2MoveConditionContext *context,
    uint32_t sign,
    Sf2MoveTransitionResult *result);

/* Every refusal of sf2_move_transition_select (records, conditions,
 * context, then sf2_model_object_set_pending_check), without writing. */
Sf2AnimResult sf2_move_transition_check(
    const Sf2ModelPlayTarget *target,
    const Sf2ModelPlayMove *move,
    const Sf2MoveTransition *transitions,
    uint32_t transition_count,
    const Sf2MoveConditionContext *context);

#ifdef __cplusplus
}
#endif

#endif
