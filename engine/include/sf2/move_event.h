#ifndef SF2_MOVE_EVENT_H
#define SF2_MOVE_EVENT_H

#include <stddef.h>
#include <stdint.h>

#include "sf2/move_transition.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 Move event spec (an element of MoveInfo +4, made by the factory
 * 0x4a4693f4 and the base parse 0x4a46608c). ARM32: 32 bytes.
 *   name       +0x10..+0x14 (Name, as_string(""))
 *   type_name  +0x1c..+0x20 (Type, as_string(""))
 *   type       +8 (RoundStageStart 1, KeyPressed 2, KeyReleased 3, Hit 6,
 *              Strike 7, AnimationStart 9, AnimationEnd 10, IntervalStart
 *              11, IntervalEnd 12, EveryFrame 13, Birth 14, ModExpires 15)
 *   player     +0x38 (Player, Me by default)
 *   stage      +0x3c of RoundStageStart: 0x4a4c562c(Name) -- StartStance 1,
 *              Fight 2, EndStance 3, PeacefulStart 4, ShopPurchase 5,
 *              PeacefulRestore 6, TryOn 7, otherwise a log and 0 (the
 *              Stage attribute is parsed into +0x28 and never read)
 *   negate     byte +0x34 (Not, as_bool(false)) */
typedef struct {
    Sf2MoveText name;
    Sf2MoveText type_name;
    uint32_t type;
    uint32_t player;
    int32_t stage;
    uint8_t negate;
    uint8_t reserved[3];
} Sf2MoveEventSpec;

/* A dispatched event as 0x4a488368 reads it. ARM32: 16 bytes.
 *   interval  +8 of IntervalStart / IntervalEnd (name +0xc..+0x10, type
 *             +0x18 = Sf2MoveLiveInterval)
 *   type      +0x10
 *   stage     +8 of RoundStageStart
 *   chained   byte +0xc (read by the candidate producer, not here) */
typedef struct {
    const Sf2MoveLiveInterval *interval;
    uint32_t type;
    int32_t stage;
    uint8_t chained;
    uint8_t reserved[3];
} Sf2MoveEvent;

/* 0x4a488368 without its manager / ctx arguments: spec type against event
 * type (different -> 0), then RoundStage (stage equality), KeyPressed /
 * EveryFrame / Birth (true), IntervalStart / IntervalEnd (0x4a4843ac: Type
 * Attack/Block/Invulnerable against interval type 4/5/6, Name against the
 * interval name), each under Not; RoundStart / RoundEnd / WallHit and unknown
 * types -> 0. KeyReleased, AnimationStart, AnimationEnd (0x4a487fcc), Hit,
 * Strike (0x4a48449c) and ModExpires (0x4a484604) of the same type as the
 * event are refused with SF2_ANIM_UNSUPPORTED before any write. */
Sf2AnimResult sf2_move_event_match(const Sf2MoveEventSpec *spec, const Sf2MoveEvent *event, uint32_t *matched);

/* 0x4a488368 with its ctx argument: as sf2_move_event_match, plus
 * KeyReleased 3 / AnimationStart 9 / AnimationEnd 10 through 0x4a487fcc:
 * empty Name -> 1 (no Not); Player 1/5 -> context animations[0] (+0x20), 2 ->
 * 0 (no Not) when the event's ModelObject has a parent (+0x620, 0x4a495f64)
 * else animations[1] (+0x2c), 3 -> animations[2], 4 -> animations[3], other
 * -> no names; Name "$Move": the first of those names ("" when there is none)
 * against all the Move names (+0x14); 0x4a484ab0 (some equal name) then Not. Hit / Strike /
 * ModExpires stay refused. */
Sf2AnimResult sf2_move_event_match_context(const Sf2MoveEventSpec *spec, const Sf2MoveEvent *event,
                                           const Sf2MoveConditionContext *context, uint32_t event_model_has_parent,
                                           uint32_t *matched);

/* Borrowed concrete class views for 0x4a48449c. class_kind is 1 for the
 * IntervalAnimation base class and 2 for Attack (genuine RTTI), not +0x18's
 * interval type. Attack +0x6c holds parts: name +0, inclusive frames +0xc/+0x10.
 * These views do not construct, own or retire original C++ objects. */
typedef struct {
    Sf2MoveText name;
    int32_t first_frame;
    int32_t last_frame;
} Sf2MoveEventHitPart;

typedef struct {
    const Sf2MoveEventHitPart *parts;
    uint32_t count;
    uint32_t class_kind;
} Sf2MoveEventHitInterval;

typedef struct {
    const Sf2MoveEventHitInterval *interval; /* event +8, may be NULL */
    int32_t physics_frame;                  /* event+4 model -> +0x628 -> +0x34 */
    int32_t animation_start;                /* event+4 model -> +0x630 -> +0x60 */
    uint32_t animation_counter;             /* +0x6c */
    uint32_t animation_move;                /* nonzero +0x20 */
    uint8_t physics_active;                 /* +0x628 -> +0x24 */
    uint8_t critical;                       /* event+0 model -> +0x215 */
    uint8_t shock;                          /* event+0 model -> +0x216 */
    uint8_t reserved;
} Sf2MoveEventHitContext;

/* Hit 6 / Strike 7 via 0x4a48449c then Not. Type empty, Critical or Shock;
 * Strike forces shock=0. Name is tested only for a non-NULL Attack. Frame
 * getter 0x4a494bc0 and first inclusive part 0x4a4708b0 are evaluated here.
 * A missing part reaches an unverified static guard in the original: refuse
 * UNSUPPORTED before writing. Other types retain the checkpointed matcher. */
Sf2AnimResult sf2_move_event_match_hit(const Sf2MoveEventSpec *spec, const Sf2MoveEvent *event,
                                       const Sf2MoveEventHitContext *hit, uint32_t *matched);

/* Name of the first part whose frames hold the attacker's frame, as a nested
 * Hit condition (0x4a467aa4) reads it; NULL without a live Attack and where
 * the original would return its static empty string. */
const Sf2MoveText *sf2_move_event_hit_name(const Sf2MoveEventHitContext *hit);

/* ModExpires 15 via 0x4a484604 / 0x4a469260: exact Name equality then Not.
 * The original getter reads its own Name string +0x3c, parsed by 0x4a468f7c
 * from the same XML attribute as base Name +0x10. Empty Name is an exact
 * empty string, not a wildcard. expired_name is borrowed (event +8).
 * Other types retain sf2_move_event_match's checkpointed refusals. */
Sf2AnimResult sf2_move_event_match_mod_expires(const Sf2MoveEventSpec *spec, const Sf2MoveEvent *event,
                                               const Sf2MoveText *expired_name, uint32_t *matched);

#ifdef __cplusplus
}
#endif

#endif
