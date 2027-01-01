#include "sf2/move_select.h"

#include "sf2/random.h"

/* One list: the best priority, the size of the top set and its k-th member
 * (in list order, as the top vector of 0x4a487ac0 holds them). */
Sf2AnimResult sf2_move_select_choose(const Sf2MoveCandidateList *list, uint32_t *rng, Sf2MoveSelectChoice *out)
{
    if (!list || !rng || !out || !list->items) return SF2_ANIM_ARGUMENT;
    int32_t best = SF2_MOVE_SELECT_PRIORITY_FLOOR;   /* 4a487bdc: 0x88ca6c00 */
    uint32_t top = 0u;
    uint8_t chained = 0u;
    for (uint32_t j = 0; j < list->count; ++j) {
        const Sf2MoveCandidate *c = &list->items[j];
        if (!c->move) return SF2_ANIM_ARGUMENT;
        if (c->chained) chained = 1u;                /* 4a487c34: ldrb [c, #9] */
        int32_t p = c->move->priority;               /* 4a487bfc: ldr [move, #0x68] */
        if (p < best) continue;                      /* 4a487c04: blt */
        if (p > best) { best = p; top = 0u; }        /* 4a487c08: movgt / ldrgt */
        ++top;
    }
    /* 4a487cf4: 0x4a20ef80(&rng, top.size()). */
    uint32_t k = sf2_random_scaled(rng, top);
    out->top_count = top;
    out->random = k;
    out->chained = chained;
    out->reserved[0] = out->reserved[1] = out->reserved[2] = 0u;
    out->chosen = SF2_MOVE_SELECT_NONE;
    if (k >= top) return SF2_ANIM_OK;                /* 4a487d00: bhs -> throw */
    uint32_t seen = 0u;
    for (uint32_t j = 0; j < list->count; ++j) {
        if (list->items[j].move->priority != best) continue;
        if (seen++ == k) { out->chosen = j; break; }
    }
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_select_check(const Sf2MoveSelectModel *model, const Sf2MoveCandidate *c,
                                    const Sf2MoveConditionContext *const *contexts, uint32_t context_count)
{
    if (!model || !c || !c->move || !model->state) return SF2_ANIM_ARGUMENT;
    const Sf2MoveSelectMove *move = c->move;
    if (move->physical) {                            /* 0x4a494b54 stores the Move itself */
        return move->play && move->play->fields && move->play->fields->id ? SF2_ANIM_OK : SF2_ANIM_ARGUMENT;
    }
    if (!model->pending || !move->play) return SF2_ANIM_ARGUMENT;
    if (c->context >= context_count || !contexts) return SF2_ANIM_ARGUMENT;
    return sf2_move_transition_check(model->target, move->play, move->transitions, move->transition_count,
                                     contexts[c->context]);
}

Sf2AnimResult sf2_move_select_one(const Sf2MoveSelectModel *model, const Sf2MoveCandidate *c,
                                  const Sf2MoveConditionContext *const *contexts, Sf2MoveSelectResult *r)
{
    const Sf2MoveSelectMove *move = c->move;
    if (!move->physical) {
        /* 4a487f60: 0x4a483b00(model, (*(manager+0x3c))[c+0xc], move, c+4). */
        Sf2AnimResult rc = sf2_move_transition_select(model->pending, model->target, move->play,
                                                      move->transitions, move->transition_count,
                                                      contexts[c->context], c->sign, &r->transition);
        if (rc != SF2_ANIM_OK) return rc;            /* unreachable after the check */
        r->applied = SF2_MOVE_SELECT_TRANSITION;
    } else {
        /* 4a487ed0: 0x4a494b54(model, move, ldrb c+8). */
        model->state->physical_move = move->play->fields->id;
        model->state->physical_ref = move->ref_a8;
        model->state->physical_byte = c->byte_8;
        r->applied = SF2_MOVE_SELECT_PHYSICAL;
    }
    /* 4a487ef0..4a487f04 (after the log gate 0x4a90cc6b). */
    model->state->word_22c = move->word_5c;
    model->state->word_228 = c->word_10;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_move_select_apply(
    const Sf2MoveSelectModel *models,
    uint32_t model_count,
    const Sf2MoveCandidateList *lists,
    uint32_t list_count,
    const Sf2MoveConditionContext *const *contexts,
    uint32_t context_count,
    uint32_t *random_state,
    Sf2MoveSelectResult *results)
{
    if (!random_state || !results || (!lists && list_count)) return SF2_ANIM_ARGUMENT;

    /* Pass 1 on a copy of the random state: every refusal before a write. */
    uint32_t rng = *random_state;
    for (uint32_t i = 0; i < list_count; ++i) {
        if (!lists[i].count) continue;               /* 4a487b74 */
        if (!models || i >= model_count) return SF2_ANIM_ARGUMENT;
        Sf2MoveSelectChoice choice;
        Sf2AnimResult rc = sf2_move_select_choose(&lists[i], &rng, &choice);
        if (rc != SF2_ANIM_OK) return rc;
        if (choice.chosen == SF2_MOVE_SELECT_NONE) return SF2_ANIM_UNSUPPORTED;  /* out_of_range */
        if (choice.chained) return SF2_ANIM_UNSUPPORTED;                         /* 0x4a4872c0 */
        rc = sf2_move_select_check(&models[i], &lists[i].items[choice.chosen], contexts, context_count);
        if (rc != SF2_ANIM_OK) return rc;
    }

    /* Pass 2: the same decisions on the live state, applied in order. */
    for (uint32_t i = 0; i < list_count; ++i) {
        Sf2MoveSelectResult *r = &results[i];
        *r = (Sf2MoveSelectResult){0};
        r->chosen = SF2_MOVE_SELECT_NONE;
        r->transition.transition_index = SF2_MOVE_TRANSITION_NONE;
        if (!lists[i].count) continue;
        Sf2MoveSelectChoice choice;
        (void)sf2_move_select_choose(&lists[i], random_state, &choice);
        r->chosen = choice.chosen;
        r->top_count = choice.top_count;
        r->random = choice.random;
        Sf2AnimResult rc = sf2_move_select_one(&models[i], &lists[i].items[choice.chosen], contexts, r);
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

_Static_assert(sizeof(Sf2MoveSelectState) == 20, "Sf2MoveSelectState layout");
_Static_assert(sizeof(Sf2MoveSelectChoice) == 16, "Sf2MoveSelectChoice layout");
_Static_assert(sizeof(Sf2MoveSelectResult) == 64, "Sf2MoveSelectResult layout");
_Static_assert(offsetof(Sf2MoveSelectResult, chosen) == 48, "Sf2MoveSelectResult layout");
_Static_assert(offsetof(Sf2MoveSelectResult, applied) == 60, "Sf2MoveSelectResult layout");
#if UINTPTR_MAX == 0xffffffffu
_Static_assert(sizeof(Sf2MoveSelectMove) == 28, "Sf2MoveSelectMove ARM32 layout");
_Static_assert(sizeof(Sf2MoveCandidate) == 24, "Sf2MoveCandidate ARM32 layout");
_Static_assert(offsetof(Sf2MoveCandidate, byte_8) == 20, "Sf2MoveCandidate ARM32 layout");
_Static_assert(sizeof(Sf2MoveCandidateList) == 8, "Sf2MoveCandidateList ARM32 layout");
_Static_assert(sizeof(Sf2MoveSelectModel) == 12, "Sf2MoveSelectModel ARM32 layout");
#endif
