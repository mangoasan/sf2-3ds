#include "sf2/move_inner.h"
#include "sf2/random.h"

/* SF2 1.9.38 inner Move selector 0x4a4872c0, exclusions 0x4a46ccc4, Keys lookup 0x4a46b980 and the
 * Keys comparison 0x4a45c494. Freestanding: no libc, no allocation. */

static int exclusions_valid(const Sf2MoveExclusionList *list)
{
    return list->items || !list->count;
}

/* 0x4a46ccc4 on a validated list. */
static uint32_t allows(const Sf2MoveExclusionList *list, const Sf2MoveSelectMove *other)
{
    for (uint32_t i = 0; i < list->count; ++i) {
        if (list->items[i] == other) return 0u;   /* 4a46cce4 / 4a46ccf0: cmp; beq -> 0 */
    }
    return 1u;
}

Sf2AnimResult sf2_move_exclusion_allows(const Sf2MoveExclusionList *list, const Sf2MoveSelectMove *other,
                                        uint32_t *out)
{
    if (!list || !out || !exclusions_valid(list)) return SF2_ANIM_ARGUMENT;
    *out = allows(list, other);
    return SF2_ANIM_OK;
}

static Sf2AnimResult validate(const Sf2MoveCandidate *candidates, const Sf2MoveInnerInfo *info, uint32_t count,
                              const uint32_t *work)
{
    if (count && (!candidates || !info || !work)) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0; i < count; ++i) {
        if (!candidates[i].move) return SF2_ANIM_ARGUMENT;   /* 4a487338: ldr r7,[slot]; [r7,#4] */
        if (!exclusions_valid(&info[i].exclusions)) return SF2_ANIM_ARGUMENT;
        if (!info[i].tactics && info[i].tactic_count) return SF2_ANIM_ARGUMENT;
    }
    return SF2_ANIM_OK;
}

/* Phase 1 on validated input. The inner loop walks the partially
 * compacted copy: slots [0, kept) hold the kept candidates, slots
 * [kept, count) still the original ones (4a48786c writes slot kept from
 * slot i >= kept). */
static void exclude(const Sf2MoveCandidate *candidates, const Sf2MoveInnerInfo *info, uint32_t count,
                    uint32_t *work, uint32_t *kept_out, uint32_t *calls_out)
{
    uint32_t kept = 0u, calls = 0u;
    for (uint32_t i = 0; i < count; ++i) work[i] = i;
    for (uint32_t i = 0; i < count; ++i) {
        const Sf2MoveExclusionList *list = &info[work[i]].exclusions;   /* 4a487338: r7 = move+4 */
        uint32_t keep = 1u;
        if (!list->count) calls += count;                                /* nothing to reject with */
        for (uint32_t j = 0; list->count && j < count; ++j) {
            ++calls;                                                     /* 4a487384 */
            if (!allows(list, candidates[work[j]].move)) { keep = 0u; break; }
        }
        if (keep) work[kept++] = work[i];                                /* 4a48786c */
    }
    *kept_out = kept;
    *calls_out = calls;
}

Sf2AnimResult sf2_move_inner_exclude(const Sf2MoveCandidate *candidates, const Sf2MoveInnerInfo *info,
                                     uint32_t count, uint32_t *work, uint32_t *kept, uint32_t *calls)
{
    if (!kept || !calls) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = validate(candidates, info, count, work);
    if (rc != SF2_ANIM_OK) return rc;
    exclude(candidates, info, count, work, kept, calls);
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_inner_select_idle(const Sf2MoveCandidate *candidates, const Sf2MoveInnerInfo *info,
                                         uint32_t count, uint32_t enemy_present, uint32_t *work,
                                         Sf2MoveInnerResult *result)
{
    if (!result) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = validate(candidates, info, count, work);
    if (rc != SF2_ANIM_OK) return rc;
    /* Decide on a private pass first: phase 1 needs the work storage, so
     * it is run there, but nothing else is written before every refusal. */
    uint32_t kept = 0u, calls = 0u;
    if (count) exclude(candidates, info, count, work, &kept, &calls);
    for (uint32_t k = 0; k < kept; ++k) {
        /* 4a487424: MoveInfo+0x1c != +0x20 -> ModelConditions fill and
         * 0x4a46a5c4 on the Tactics (Distance, SetDirection points). */
        if (info[work[k]].tactic_count) return SF2_ANIM_UNSUPPORTED;
    }
    /* 0x4a485b80: an empty work returns NULL before the brain (4a485bb4);
     * otherwise 0x4a442298 returns -1 only without an enemy (4a4422b4). */
    if (kept && enemy_present) return SF2_ANIM_UNSUPPORTED;
    result->kept = kept;
    result->filtered = kept;
    result->exclusion_calls = calls;
    result->brain_consulted = kept ? 1u : 0u;
    result->reserved[0] = result->reserved[1] = result->reserved[2] = 0u;
    return SF2_ANIM_OK;
}

static Sf2AnimResult find_validate(const Sf2MoveCondition *const *conditions, uint32_t count, uint32_t depth)
{
    if (!conditions && count) return SF2_ANIM_ARGUMENT;
    if (depth >= SF2_MOVE_CONDITION_MAX_DEPTH) return SF2_ANIM_UNSUPPORTED;
    for (uint32_t i = 0; i < count; ++i) {
        const Sf2MoveCondition *c = conditions[i];
        if (!c) return SF2_ANIM_ARGUMENT;
        if (c->kind == SF2_MOVE_CONDITION_OPERATOR) {
            Sf2AnimResult rc = find_validate(c->children, c->child_count, depth + 1u);
            if (rc != SF2_ANIM_OK) return rc;
        }
    }
    return SF2_ANIM_OK;
}

/* 0x4a46b980 on validated input. */
static const Sf2MoveCondition *find(const Sf2MoveCondition *const *conditions, uint32_t count)
{
    for (uint32_t i = 0; i < count; ++i) {
        const Sf2MoveCondition *c = conditions[i];
        if (c->kind == SF2_MOVE_CONDITION_KEYS) return c;               /* 4a46b9b8: dynamic_cast, popne */
        if (c->kind == SF2_MOVE_CONDITION_OPERATOR) {                   /* 4a46b9f0 */
            const Sf2MoveCondition *found = find(c->children, c->child_count);   /* 4a46ba18 */
            if (found) return found;
        }
    }
    return 0;
}

Sf2AnimResult sf2_move_keys_find(const Sf2MoveCondition *const *conditions, uint32_t count,
                                 const Sf2MoveCondition **found)
{
    if (!found) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = find_validate(conditions, count, 0u);
    if (rc != SF2_ANIM_OK) return rc;
    *found = find(conditions, count);
    return SF2_ANIM_OK;
}

static Sf2AnimResult keyinfo_valid(const Sf2KeyInfo *keys)
{
    const Sf2KeyList *lists[3] = {&keys->tap, &keys->hold, &keys->release};
    for (uint32_t i = 0; i < 3u; ++i) {
        if (!lists[i]->values && lists[i]->count) return SF2_ANIM_ARGUMENT;
        if (lists[i]->count > SF2_MOVE_CONDITION_KEYS_CAPACITY) return SF2_ANIM_UNSUPPORTED;
    }
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_keys_compare(const Sf2MoveCondition *keys, const Sf2KeyInfo *other, uint32_t flag,
                                    uint32_t *value)
{
    if (!keys || !value || keys->kind != SF2_MOVE_CONDITION_KEYS || !keys->keys) return SF2_ANIM_ARGUMENT;
    uint32_t matched = 1u;   /* 4a45c4a0: moveq r0, #1 */
    if (flag) {
        if (!other) return SF2_ANIM_ARGUMENT;
        Sf2AnimResult rc = keyinfo_valid(&keys->keys->direct);
        if (rc == SF2_ANIM_OK) rc = keyinfo_valid(other);
        if (rc != SF2_ANIM_OK) return rc;
        uint8_t scratch[SF2_MOVE_CONDITION_KEYS_CAPACITY];
        /* 4a45c4bc: 0x4a44c658(keys+0x14, other). */
        rc = sf2_keys_match(&keys->keys->direct, other, scratch, sizeof scratch, &matched);
        if (rc != SF2_ANIM_OK) return rc;
    }
    *value = keys->negate ? (matched ^ 1u) & 0xffu : matched;   /* 4a45c4a8: eorne; uxtbne */
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_inner_select(const Sf2MoveCandidate *candidates, const Sf2MoveInnerInfo *info, uint32_t count,
                                    uint32_t model, const Sf2MoveMinds *minds, uint32_t *work, uint32_t *random_state,
                                    Sf2MoveInnerChoice *choice)
{
    if (!minds || !minds->allow || !minds->pick || !random_state || !choice) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = validate(candidates, info, count, work);
    if (rc != SF2_ANIM_OK) return rc;
    uint32_t kept = 0u, calls = 0u, left = 0u;
    if (count) exclude(candidates, info, count, work, &kept, &calls);
    for (uint32_t k = 0u; k < kept; ++k) {                  /* 4a487414: phase 2 */
        uint32_t allowed = 1u;
        if (info[work[k]].tactic_count)
            rc = minds->allow(minds->context, model, &candidates[work[k]], &info[work[k]], &allowed);
        if (rc != SF2_ANIM_OK) return rc;
        if (allowed) work[left++] = work[k];
    }
    *choice = (Sf2MoveInnerChoice){{kept, left, calls, left ? 1u : 0u, {0u, 0u, 0u}},
                                   SF2_MOVE_SELECT_NONE, 0u, 0u, SF2_MOVE_SELECT_NONE};
    if (!left) return SF2_ANIM_OK;                          /* 4a485bb4 */
    uint32_t picked = SF2_MOVE_SELECT_NONE;
    rc = minds->pick(minds->context, model, candidates, work, left, random_state, &picked);
    if (rc != SF2_ANIM_OK || picked == SF2_MOVE_SELECT_NONE) return rc;     /* 4a487550 */
    if (picked >= left) return SF2_ANIM_RANGE;
    choice->picked = work[picked];

    /* 4a4875b0: from here on the original candidates, work only lists them. */
    const Sf2MoveInnerInfo *own = &info[choice->picked];
    const Sf2MoveCondition *keys;
    rc = sf2_move_keys_find(own->conditions, own->condition_count, &keys);
    if (rc != SF2_ANIM_OK) return rc;
    if (keys && !keys->keys) return SF2_ANIM_ARGUMENT;
    uint32_t same = 0u, top = 0u, seen = 0u;
    int32_t best = SF2_MOVE_SELECT_PRIORITY_FLOOR;
    for (uint32_t i = 0u; i < count; ++i) {
        const Sf2MoveCondition *theirs;
        rc = sf2_move_keys_find(info[i].conditions, info[i].condition_count, &theirs);
        if (rc != SF2_ANIM_OK) return rc;
        uint32_t value = 1u;
        if (keys && theirs) rc = sf2_move_keys_compare(theirs, &keys->keys->direct, 1u, &value);    /* vt +0x20 */
        if (rc != SF2_ANIM_OK) return rc;
        if (!value) continue;
        work[same++] = i;
        const int32_t priority = candidates[i].move->priority;
        if (priority < best) continue;                      /* 4a4876b4 */
        if (priority > best) { best = priority; top = 0u; }
        ++top;
    }
    choice->same_keys = same;
    choice->top_count = top;
    const uint32_t k = sf2_random_scaled(random_state, top);
    if (k >= top) return SF2_ANIM_UNSUPPORTED;              /* 0x4a76ea18("vector") */
    for (uint32_t i = 0u; i < same; ++i) {
        if (candidates[work[i]].move->priority != best || seen++ != k) continue;
        choice->chosen = work[i];
        break;
    }
    return SF2_ANIM_OK;
}

_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveExclusionList) == 8, "Sf2MoveExclusionList ARM32 layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveInnerInfo) == 24, "Sf2MoveInnerInfo ARM32 layout");
_Static_assert(sizeof(void *) != 4 || offsetof(Sf2MoveInnerInfo, tactics) == 16, "Sf2MoveInnerInfo ARM32 layout");
_Static_assert(sizeof(Sf2MoveInnerResult) == 16, "Sf2MoveInnerResult layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveMinds) == 12, "Sf2MoveMinds ARM32 layout");
_Static_assert(sizeof(Sf2MoveInnerChoice) == 32, "Sf2MoveInnerChoice layout");
