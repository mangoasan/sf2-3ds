#ifndef SF2_INPUT_DISPATCH_H
#define SF2_INPUT_DISPATCH_H
#include "sf2/input_history.h"

/* Fight key-down/key-up dispatch (4a408088 / 4a416d8c) and the ModelObject
 * input filters in front of the verified ModelController producer:
 * 4a495860 (press gates, then tail branch to 48d354 with this+0x4fc),
 * 4a495994 (+0x20c gate, then tail branch to 48c9d4) and 4a495138 (input
 * enable + controller reset). Pointer-free portable views, NOT guest C++
 * layouts. The caller owns every object; configure fields between calls,
 * never during one. No allocation, no reentry, no concurrent mutation. */

#define SF2_INPUT_FIGHT_ROSTER 4u
#define SF2_INPUT_NO_OBJECT 0xffffffffu
/* Canonical player/roster entry for the original null model pointer. Any
 * entry whose object index is not below object_count means the same. */
#define SF2_INPUT_NO_SLOT 0xffu
/* Gate slots in the order of the original key codes 13,14,15,17. */
enum { SF2_INPUT_GATE_PUNCH, SF2_INPUT_GATE_KICK, SF2_INPUT_GATE_RANGED,
       SF2_INPUT_GATE_RAID, SF2_INPUT_GATES };

typedef struct {
    Sf2InputHistory controller;   /* ModelObject +0x4fc (identity map) */
    /* Raw IEEE-754 binary32 pairs compared with VFP vcmp != (NaN blocks,
     * -0 == +0): Punch +0x740/+0x744, Kick +0x74c/+0x750,
     * Ranged +0x734/+0x738, RaidCharge +0x758/+0x75c. */
    uint32_t gate_pair[SF2_INPUT_GATES][2];
    uint32_t magic_word;          /* +0x6f0: nonzero passes Magic (16) */
    uint32_t opaque_664;          /* +0x664: cleared by enable, not interpreted */
    int32_t pending_key;          /* +0x25c: Fight mode 1 records one key */
    uint8_t gate_flag[SF2_INPUT_GATES]; /* +0x722, +0x723, +0x721, +0x724 */
    uint8_t enabled;              /* +0x20c: round/input enable byte */
    uint8_t accepts_input;        /* byte (*(this+0x1f4))+0x8f via 4a495ab0 */
    uint8_t reserved[2];
} Sf2InputObject;

typedef struct {
    int32_t mode;                 /* Fight +0x134: 1 records, 2 forwards */
    uint32_t roster_count;        /* Fight +0x234 vector size, <= 4 here */
    uint8_t roster[SF2_INPUT_FIGHT_ROSTER]; /* object index per vector slot */
    uint8_t player[2];            /* Fight +0x6f8 / +0x6fc object indices;
                                     >= object_count (SF2_INPUT_NO_SLOT) = NULL */
    uint8_t active;               /* Fight +0x838 */
    uint8_t swap_keys;            /* Fight +0x80e: 1<->5..4<->8, 9<->10, 11<->12 */
    uint8_t big_buttons;          /* global 4a8f4072 ("BigButtons", ELF 1) */
    uint8_t magic_global;         /* global 4a90ca34 (4a6ae0f0) */
    uint8_t reserved[2];
} Sf2InputFight;

typedef struct {
    int32_t key;                  /* key after accept/swap, or -1 */
    uint32_t object;              /* selected object or SF2_INPUT_NO_OBJECT */
    uint32_t forwarded;           /* ModelObject entry 4a495860/4a495994 ran */
    uint32_t produced;            /* producer 48d354/48c9d4 was entered */
    Sf2InputNotification notification; /* actual producer channel output */
} Sf2InputDispatch;

/* Per roster slot result of the round-start input block (4a40a028..4a40a0b4).
 * key: pending key replayed into 4a495860, or -1 when +0x25c held -1. */
typedef struct {
    int32_t key[SF2_INPUT_FIGHT_ROSTER];
    Sf2InputNotification notification[SF2_INPUT_FIGHT_ROSTER];
    uint8_t produced[SF2_INPUT_FIGHT_ROSTER]; /* producer 48d354 entered */
} Sf2InputRoundStart;

#ifdef __cplusplus
extern "C" {
#endif
/* Portable zero configuration plus the identity controller. This is NOT the
 * original ModelObject constructor; the caller sets every filter field. */
void sf2_input_object_init(Sf2InputObject *object);
/* 4a495138: stores the low byte; any nonzero 32-bit value (even when the
 * stored byte is 0) resets the controller (48c91c) and clears +0x664. */
Sf2AnimResult sf2_input_object_set_enabled(Sf2InputObject *object, uint32_t value);
/* 4a495860 / 4a495994. produced reports whether the producer was entered. */
Sf2AnimResult sf2_input_object_press(Sf2InputObject *object, uint8_t magic_global,
    uint32_t key, Sf2InputNotification *notification, uint32_t *produced);
Sf2AnimResult sf2_input_object_release(Sf2InputObject *object, uint32_t key,
    Sf2InputNotification *notification, uint32_t *produced);
/* 4a408088 / 4a416d8c with index = Fight player slot. Index 0/1 select
 * player[], others roster[index] when index < roster_count; an entry not
 * below object_count is the original null model pointer. The model is
 * checked only where the original dereferences it (accept read under the
 * signed roster gate, mode 1 / key-up +0x25c, ModelObject entry): those
 * paths return SF2_ANIM_ARGUMENT without mutation for a missing (or
 * structurally invalid) model; every other path succeeds without it, e.g.
 * mode 2 / other modes with roster_count 0 and no objects at all.
 * The key-up tail 4a416ba0 runs with the device developer flag 4a8fa441 == 0
 * and therefore has no effect; developer keys are not ported. */
Sf2AnimResult sf2_input_fight_press(const Sf2InputFight *fight, Sf2InputObject *objects,
    size_t object_count, int32_t key, uint32_t index, Sf2InputDispatch *dispatch);
Sf2AnimResult sf2_input_fight_release(const Sf2InputFight *fight, Sf2InputObject *objects,
    size_t object_count, int32_t key, uint32_t index, Sf2InputDispatch *dispatch);
/* Internal block 4a40a028..4a40a0b4 of the Fight round-start member
 * 4a40a010, which runs AFTER the mode switch 4a409e4c(fight, 2) and the
 * scene call 4a3fe73c and BEFORE the +0x86d / 4a409b08 tail (none of these
 * are ported here; fight->mode is neither read nor written). In order:
 * every +0x234 roster slot runs 4a495138(model, 1) (enable, controller
 * reset, +0x664 = 0); the Fight+0x1bc object's byte +0x12c (4a4bfec8) is set
 * to 1 through controls_byte; then every slot whose model holds
 * pending_key != -1 replays it through 4a495860 (all press gates apply,
 * magic_global = fight->magic_global) and stores -1 afterwards. Repeated
 * roster entries are enabled repeatedly and replay at most once. The
 * original faults on a NULL roster model or NULL +0x1bc object after
 * earlier stores; C validates every slot first and rejects without
 * mutation. fight->active/mode/player/swap/BigButtons are not consulted. */
Sf2AnimResult sf2_input_fight_round_start(const Sf2InputFight *fight, Sf2InputObject *objects,
    size_t object_count, uint8_t *controls_byte, Sf2InputRoundStart *result);
/* Project layout rule (HANDOFF/user task), not original code: 3DS A, B, X, Y
 * -> Fight keys 13 Punch, 14 Kick, 16 Magic, 15 Ranged. Index 0..3 = A,B,X,Y.
 * Directions are deliberately not mapped here. Returns -1 when unmapped. */
int32_t sf2_input_3ds_action_key(uint32_t button);
#ifdef __cplusplus
}
#endif
#endif
