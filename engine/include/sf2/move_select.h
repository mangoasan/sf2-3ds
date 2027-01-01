#ifndef SF2_MOVE_SELECT_H
#define SF2_MOVE_SELECT_H

#include <stddef.h>
#include <stdint.h>

#include "sf2/model_play.h"
#include "sf2/move_transition.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 Move selector, outer level 0x4a487ac0 (called twice by the
 * MoveManager update 0x4a489fa0 with (manager, &models, &candidates) for
 * +0x24/+0x58 and +0x30/+0x64), and the physical-Move setter 0x4a494b54.
 *
 *   for (i, list : candidates)                         vector<vector<Cand>>
 *       if (list.empty()) continue;
 *       model = models[i];                             no bounds check
 *       chained = {}; top = {}; best = -2000000000;    0x88ca6c00
 *       for (c : list) {
 *           if (byte c+9) chained.push_back(*c);
 *           p = *(c->move + 0x68);                     signed
 *           if (p >= best) { if (p > best) { best = p; top.clear(); }
 *                            top.push_back(c); }
 *       }
 *       k = 0x4a20ef80(&rng, top.size());              sf2_random_scaled
 *       if (k >= top.size()) 0x4a76ea18("vector");     std::out_of_range
 *       c = top[k];
 *       if (!chained.empty()) {
 *           chained.push_back(*c); 0x4a4872c0(manager, model, &chained);   NOT ported
 *       } else {
 *           if (!byte c->move+0x99)
 *               0x4a483b00(model, (*(manager+0x3c))[c+0xc], c->move, c+4);
 *           else
 *               0x4a494b54(model, c->move, byte c+8);
 *           if (byte 0x4a90cc6b) 0x4a483b90(model, c, manager+0x20);       log only
 *           model+0x22c = *(c->move+0x5c); model+0x228 = c+0x10;
 *       }
 *
 *   0x4a494b54(model, move, byte b):
 *       +0x218 = move; +0x21c = 0x4a46b32c(move) (= move+0xa8); strb +0x220 = b
 *
 * The debug log 0x4a483b90 (gated by the bss byte 0x4a90cc6b, 0 in the
 * shipped image) has no game state and is not reproduced. */

#define SF2_MOVE_SELECT_NONE 0xffffffffu
#define SF2_MOVE_SELECT_PRIORITY_FLOOR (-2000000000)

enum {
    SF2_MOVE_SELECT_SKIPPED = 0,    /* empty candidate list */
    SF2_MOVE_SELECT_TRANSITION = 1, /* 0x4a483b00 */
    SF2_MOVE_SELECT_PHYSICAL = 2    /* 0x4a494b54 */
};

/* The Move fields the outer selector reads. ARM32: 28 bytes.
 *   play         the Move for 0x4a483b00 (fields->id is the Move pointer)
 *   transitions  *(move+0x94)+0x40..+0x44 records
 *   ref_a8       the value 0x4a46b32c returns (address move+0xa8)
 *   priority     +0x68 (signed)
 *   word_5c      +0x5c, copied to ModelObject +0x22c
 *   physical     byte +0x99 */
typedef struct {
    const Sf2ModelPlayMove *play;
    const Sf2MoveTransition *transitions;
    uint32_t transition_count;
    uint32_t ref_a8;
    int32_t priority;
    uint32_t word_5c;
    uint8_t physical;
    uint8_t reserved[3];
} Sf2MoveSelectMove;

/* One 0x18-byte candidate. ARM32: 24 bytes.
 *   move     +0x0
 *   sign     +0x4 (0x4a483b00 r3)
 *   context  +0xc index into *(manager+0x3c)
 *   word_10  +0x10, copied to ModelObject +0x228
 *   word_14  +0x14 (read only by 0x4a4872c0)
 *   byte_8   +0x8 (0x4a494b54 r2)
 *   chained  +0x9 (nonzero: 0x4a4872c0) */
typedef struct {
    const Sf2MoveSelectMove *move;
    uint32_t sign;
    uint32_t context;
    uint32_t word_10;
    uint32_t word_14;
    uint8_t byte_8;
    uint8_t chained;
    uint8_t reserved[2];
} Sf2MoveCandidate;

/* One inner vector. ARM32: 8 bytes. */
typedef struct {
    const Sf2MoveCandidate *items;
    uint32_t count;
} Sf2MoveCandidateList;

/* ModelObject words written by the selector. ARM32/native: 20 bytes. */
typedef struct {
    uint32_t physical_move;  /* +0x218 */
    uint32_t physical_ref;   /* +0x21c */
    uint32_t word_228;       /* +0x228 */
    uint32_t word_22c;       /* +0x22c */
    uint8_t physical_byte;   /* +0x220 */
    uint8_t reserved[3];
} Sf2MoveSelectState;

/* One element of the models vector. ARM32: 12 bytes. */
typedef struct {
    Sf2ModelPendingMove *pending;      /* +0x708..+0x718 */
    const Sf2ModelPlayTarget *target;  /* +0x630 (node shift of the setter) */
    Sf2MoveSelectState *state;
} Sf2MoveSelectModel;

/* Per candidate list. ARM32/native: 64 bytes. */
typedef struct {
    Sf2MoveTransitionResult transition;  /* valid for SF2_MOVE_SELECT_TRANSITION */
    uint32_t chosen;     /* index into the list, SF2_MOVE_SELECT_NONE when skipped */
    uint32_t top_count;  /* candidates sharing the best priority */
    uint32_t random;     /* r0 of 0x4a20ef80 */
    uint8_t applied;     /* SF2_MOVE_SELECT_* */
    uint8_t reserved[3];
} Sf2MoveSelectResult;

/* The pick of one list. ARM32/native: 16 bytes. */
typedef struct {
    uint32_t top_count;  /* candidates sharing the best priority */
    uint32_t random;     /* r0 of 0x4a20ef80 */
    uint32_t chosen;     /* list index, SF2_MOVE_SELECT_NONE: std::out_of_range */
    uint8_t chained;     /* some candidate has byte +9: 0x4a4872c0 path */
    uint8_t reserved[3];
} Sf2MoveSelectChoice;

/* 0x4a487bd0..0x4a487d1c for one non-empty list: best priority, top set and
 * one 0x4a20ef80 draw (*random_state advances, also for a chained list).
 * SF2_ANIM_ARGUMENT for NULL arguments or a NULL candidate Move; nothing is
 * written then. */
Sf2AnimResult sf2_move_select_choose(
    const Sf2MoveCandidateList *list,
    uint32_t *random_state,
    Sf2MoveSelectChoice *choice);

/* Every refusal of applying candidate c to the model without writing. */
Sf2AnimResult sf2_move_select_check(
    const Sf2MoveSelectModel *model,
    const Sf2MoveCandidate *candidate,
    const Sf2MoveConditionContext *const *contexts,
    uint32_t context_count);

/* 4a487ed0..4a487f60, the same tail as in 0x4a4872c0: the setter for a candidate
 * that passed sf2_move_select_check, then +0x22c and +0x228. Writes transition
 * and applied of the result. */
Sf2AnimResult sf2_move_select_one(
    const Sf2MoveSelectModel *model,
    const Sf2MoveCandidate *candidate,
    const Sf2MoveConditionContext *const *contexts,
    Sf2MoveSelectResult *result);

/* 0x4a487ac0. lists[i] belongs to models[i]; contexts is *(manager+0x3c).
 * *random_state is the word of 0x4a8faea0. results has list_count entries.
 *
 * Everything is decided first on a copy of the random state: refused with
 * SF2_ANIM_UNSUPPORTED before any write are a chained candidate in a list
 * (0x4a4872c0) and a random index outside the top set (the original
 * throws std::out_of_range after the earlier lists were applied, also for
 * a list whose priorities all lie below -2000000000); SF2_ANIM_ARGUMENT
 * covers NULL arguments, i >= model_count for a non-empty list, NULL
 * candidate Moves, and the refusals of the chosen candidate's
 * sf2_move_transition_check (context index >= context_count included).
 * Only then are the lists applied in order. */
Sf2AnimResult sf2_move_select_apply(
    const Sf2MoveSelectModel *models,
    uint32_t model_count,
    const Sf2MoveCandidateList *lists,
    uint32_t list_count,
    const Sf2MoveConditionContext *const *contexts,
    uint32_t context_count,
    uint32_t *random_state,
    Sf2MoveSelectResult *results);

#ifdef __cplusplus
}
#endif

#endif
