/* Test-only binding of Conditions to real C query handlers over current fields.
 * No predicate or expression result is supplied by this bridge. */
#include "sf2/perk_trigger.h"
#include "sf2/perk_handlers.h"
#include <string.h>
typedef struct {
    Sf2PerkConditionRuntime *runtime;
    const Sf2PerkPredicateActor *actors;
    Sf2PerkHandlers *handlers;
} Binding;
Sf2AnimResult sf2_test_condition_resolve(void *opaque, uint32_t owner,
    const Sf2PerkStringQuery *q, char *out, size_t capacity, size_t *length) {
    Binding *b = opaque;
    if (!b || !b->runtime || b->runtime->actor_count > 4) return SF2_ANIM_ARGUMENT;
    if (b->handlers) {
        Sf2PerkContext *base = b->handlers->base;
        base->queries.numbers.me = owner;
        base->random_state = *b->runtime->random_state;
        Sf2AnimResult status = sf2_perk_handlers_resolve(b->handlers,q,out,capacity,length);
        *b->runtime->random_state = base->random_state;
        return status;
    }
    Sf2PerkActorNumbers numbers[4] = {{0}};
    Sf2PerkActorQueries extras[4] = {{0}};
    Sf2PerkContext context = {0};
    Sf2PerkHandlers handlers = {0};
    for (size_t i = 0; i < b->runtime->actor_count; ++i) {
        const Sf2PerkConditionActor *a = &b->runtime->actors[i];
        numbers[i] = (Sf2PerkActorNumbers){a->parent,b->actors[i].enemy,
            a->health_bits,a->pain_bits,0,a->combo,a->magic_bullet,a->charge_bits,
            0x3f800000u,0,0,0,a->is_player};
        extras[i].info_present = 1;
    }
    context.queries.numbers = (Sf2PerkStringNumbers){numbers,
        (uint32_t)b->runtime->actor_count,owner,{0x3f800000u,0x40000000u,0},1};
    context.queries.actors = extras;
    context.queries.actor_count = (uint32_t)b->runtime->actor_count;
    context.random_state = *b->runtime->random_state;
    handlers.base = &context;
    handlers.numeric_scratch = b->runtime->numeric_scratch;
    handlers.numeric_scratch_size = b->runtime->numeric_size;
    Sf2AnimResult status = sf2_perk_handlers_resolve(&handlers,q,out,capacity,length);
    *b->runtime->random_state = context.random_state;
    return status;
}
