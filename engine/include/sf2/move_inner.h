#ifndef SF2_MOVE_INNER_H
#define SF2_MOVE_INNER_H

#include <stddef.h>
#include <stdint.h>

#include "sf2/move_select.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 inner Move selector 0x4a4872c0(manager, model, &candidates).
 * What depends on the AI brain comes from the caller (Sf2MoveMinds).
 *
 *   work = copy(candidates)                                   0x4a4852d0
 *   if (work.size) {
 *     kept = 0                                                phase 1, in place
 *     for (i : work)                                          slot i, before writes
 *       for (j : work)                                        the partially
 *         if (!0x4a46ccc4(work[i].move + 4, work[j].move))    compacted vector
 *           goto next;                                        rejected
 *       work[kept++] = work[i];
 *     next:;
 *     if (kept < size) 0x4a487240(&work, kept)
 *     if (kept) for (c : work)                                phase 2 (Tactics)
 *       if (MoveInfo+0x1c != +0x20) { ModelConditions +0x14/+0x84/+0x88 fill,
 *         0x4a46a5c4(move, ctx, MoveInfo+0x1c, c+0x14) }      minds->allow
 *   }
 *   p = 0x4a485b80(manager, model, &work)    empty work -> NULL without the brain;
 *       else 0x4a442298(*(model+0x634), moves): *(brain+0x14)+0x1e4 == 0 -> -1
 *       -> NULL; otherwise the AI 0x4a44218c / 0x4a435a14      minds->pick
 *   if (!p) return;                                           nothing applied
 *   Keys of p (0x4a46ba58), Keys filter over the ORIGINAL candidates with
 *   vtable +0x20 (0x4a45c494, flag 1), priorities, 0x4a20ef80, apply
 *
 * So the brain picks a Move, then every candidate with the same Keys competes
 * by priority: the AI chooses which buttons to press, not which Move comes out.
 *
 *   0x4a46ccc4(vector *v, move): 0 if move is in v (Move +4..+8), else 1
 *   0x4a46ba58(move) = 0x4a46b980(MoveInfo+0x10): first Keys (kind 4,
 *       dynamic_cast) depth first through Operator (kind 8) children +0x18;
 *       other kinds are skipped; NULL when none
 *   0x4a45c494(keys, other, flag): flag ? 0x4a44c658(keys+0x14, other) : 1,
 *       then ^ 1 when Not (byte +0xc) is nonzero */

/* Move +4..+8: vector of Move pointers. ARM32: 8 bytes. */
typedef struct {
    const Sf2MoveSelectMove *const *items;
    uint32_t count;
} Sf2MoveExclusionList;

/* What the inner selector reads of a candidate's Move beyond
 * Sf2MoveSelectMove. ARM32: 24 bytes.
 *   exclusions  Move +4..+8
 *   conditions  MoveInfo +0x10..+0x14 (<Conditions>, read by 0x4a46ba58)
 *   tactics     MoveInfo +0x1c..+0x20 (<Tactics><Conditions>, phase 2) */
typedef struct {
    Sf2MoveExclusionList exclusions;
    const Sf2MoveCondition *const *conditions;
    uint32_t condition_count;
    const Sf2MoveCondition *const *tactics;
    uint32_t tactic_count;
} Sf2MoveInnerInfo;

/* ARM32/native: 16 bytes. */
typedef struct {
    uint32_t kept;             /* candidates left by phase 1 */
    uint32_t filtered;         /* candidates passed to 0x4a485b80 */
    uint32_t exclusion_calls;  /* 0x4a46ccc4 calls */
    uint8_t brain_consulted;   /* 0x4a442298 ran (non-empty work) */
    uint8_t reserved[3];
} Sf2MoveInnerResult;

/* 0x4a46ccc4: 0 when other is one of the list's Moves, otherwise 1.
 * Returns SF2_ANIM_ARGUMENT for NULL list/allows or NULL items with a
 * nonzero count. */
Sf2AnimResult sf2_move_exclusion_allows(
    const Sf2MoveExclusionList *list,
    const Sf2MoveSelectMove *other,
    uint32_t *allows);

/* Phase 1 of 0x4a4872c0 on candidates[0..count) (info[i] describes
 * candidates[i].move). work holds count entries of caller storage; on
 * success work[0..*kept) are the indices of the kept candidates in order
 * and *calls the number of 0x4a46ccc4 calls. Refused before any write:
 * NULL arguments, NULL candidate Moves, invalid exclusion lists. */
Sf2AnimResult sf2_move_inner_exclude(
    const Sf2MoveCandidate *candidates,
    const Sf2MoveInnerInfo *info,
    uint32_t count,
    uint32_t *work,
    uint32_t *kept,
    uint32_t *calls);

/* 0x4a4872c0 when it applies nothing: phase 1, then phase 2 with every
 * kept Move's Tactics empty, then 0x4a485b80 returning NULL (empty work,
 * or enemy_present == 0, i.e. *(*(model+0x634)+0x14)+0x1e4 == 0).
 * Refused with SF2_ANIM_UNSUPPORTED before any write: a kept candidate
 * with Tactics (phase 2 fill / 0x4a46a5c4 / Distance) and a non-empty
 * work with an enemy present (the AI 0x4a44218c / 0x4a435a14). work as
 * for sf2_move_inner_exclude; result written only on success. */
Sf2AnimResult sf2_move_inner_select_idle(
    const Sf2MoveCandidate *candidates,
    const Sf2MoveInnerInfo *info,
    uint32_t count,
    uint32_t enemy_present,
    uint32_t *work,
    Sf2MoveInnerResult *result);

/* The brain behind 0x4a4872c0. model is the index in the manager. ARM32: 12.
 *   allow  phase 2 for one kept candidate that has Tactics
 *   pick   0x4a485b80 on the candidates work[0..count), count > 0: *picked is an
 *          index into work, SF2_MOVE_SELECT_NONE for -1. It may draw. */
typedef struct {
    Sf2AnimResult (*allow)(void *context, uint32_t model, const Sf2MoveCandidate *candidate,
        const Sf2MoveInnerInfo *info, uint32_t *allowed);
    Sf2AnimResult (*pick)(void *context, uint32_t model, const Sf2MoveCandidate *candidates,
        const uint32_t *work, uint32_t count, uint32_t *random_state, uint32_t *picked);
    void *context;
} Sf2MoveMinds;

/* ARM32/native: 32 bytes. */
typedef struct {
    Sf2MoveInnerResult inner;
    uint32_t picked;     /* candidate the brain took, SF2_MOVE_SELECT_NONE: nothing follows */
    uint32_t same_keys;  /* candidates left by the Keys filter */
    uint32_t top_count;  /* of those, sharing the best priority */
    uint32_t chosen;     /* the candidate to apply */
} Sf2MoveInnerChoice;

/* 0x4a4872c0 up to the application of the chosen candidate. work as above.
 * Refused: a draw outside the top set, also an empty one (the original throws).
 * An error leaves what the callbacks have done. */
Sf2AnimResult sf2_move_inner_select(
    const Sf2MoveCandidate *candidates,
    const Sf2MoveInnerInfo *info,
    uint32_t count,
    uint32_t model,
    const Sf2MoveMinds *minds,
    uint32_t *work,
    uint32_t *random_state,
    Sf2MoveInnerChoice *choice);

/* 0x4a46b980 over conditions[0..count): the first Keys condition, depth
 * first through Operator children, or NULL. Only kind, children and
 * child_count are read. Refused: NULL output, NULL conditions or
 * children with a nonzero count (SF2_ANIM_ARGUMENT), Operator nesting of
 * SF2_MOVE_CONDITION_MAX_DEPTH or more (SF2_ANIM_UNSUPPORTED). */
Sf2AnimResult sf2_move_keys_find(
    const Sf2MoveCondition *const *conditions,
    uint32_t count,
    const Sf2MoveCondition **found);

/* 0x4a45c494 (Keys vtable +0x20): flag ? match(direct set of keys,
 * other) : 1, then Not. keys must be a Keys condition with sets; other
 * is read only when flag is nonzero. Lists longer than
 * SF2_MOVE_CONDITION_KEYS_CAPACITY are SF2_ANIM_UNSUPPORTED. */
Sf2AnimResult sf2_move_keys_compare(
    const Sf2MoveCondition *keys,
    const Sf2KeyInfo *other,
    uint32_t flag,
    uint32_t *value);

#ifdef __cplusplus
}
#endif

#endif
