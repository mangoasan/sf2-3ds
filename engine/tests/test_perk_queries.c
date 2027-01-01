#include "sf2/perk_queries.h"
#include <assert.h>
#include <string.h>

#define T(s) {s, sizeof(s) - 1}

int main(void)
{
    Sf2PerkActorNumbers numbers[2] = {{0}};
    numbers[0].enemy = 1;
    numbers[1].enemy = UINT32_MAX;
    const Sf2PerkNamedNumber attrs[] = {{T("A"), UINT32_MAX}, {T("A"), 5}, {T("B"), 0x80000000}};
    const Sf2PerkNamedNumber vars[] = {{T("z"), 0x3eaaaaab}, {T("a"), 0x80000000}};
    Sf2PerkActorQueries actors[] = {{attrs, 3, 1, vars, 2}, {NULL, 0, 0, NULL, 0}};
    Sf2PerkQueries state = {{numbers, 2, 0, {0, 0, 0}, 0}, actors, 2, 1, 21};
    Sf2ItemText args[] = {T("z")};
    Sf2PerkStringQuery q = {1, T("PlayerAttribute"), T("A"), args, 1, T("Me")};
    char output[128]; size_t length = 0;
    assert(sf2_perk_queries_resolve(&state, &q, output, sizeof output, &length) == SF2_ANIM_OK);
    assert(!strcmp(output, "-1"));
    q.property = (Sf2ItemText)T("B");
    assert(sf2_perk_queries_resolve(&state, &q, output, sizeof output, &length) == SF2_ANIM_OK);
    assert(!strcmp(output, "-2147483648"));
    q.property = (Sf2ItemText)T("missing");
    assert(sf2_perk_queries_resolve(&state, &q, output, sizeof output, &length) == SF2_ANIM_OK);
    assert(!strcmp(output, "0"));
    q.value = (Sf2ItemText)T("Enemy");
    assert(sf2_perk_queries_resolve(&state, &q, output, sizeof output, &length) == SF2_ANIM_END);
    assert(!strcmp(output, "0"));
    q.name = (Sf2ItemText)T("Variable"); q.value = (Sf2ItemText)T("Me");
    assert(sf2_perk_queries_resolve(&state, &q, output, sizeof output, &length) == SF2_ANIM_OK);
    assert(!strcmp(output, "0.3333333"));
    args[0] = (Sf2ItemText)T("missing");
    assert(sf2_perk_queries_resolve(&state, &q, output, sizeof output, &length) == SF2_ANIM_OK);
    assert(!length && !output[0] && actors[0].variable_count == 2);
    q.argument_count = 0;
    assert(sf2_perk_queries_resolve(&state, &q, output, sizeof output, &length) == SF2_ANIM_RANGE);
    q.argument_count = 1; state.numbers.me = UINT32_MAX;
    assert(sf2_perk_queries_resolve(&state, &q, output, sizeof output, &length) == SF2_ANIM_RANGE);
    state.numbers.me = 0;
    const Sf2PerkNamedNumber duplicate[] = {{T("a"), 0}, {T("a"), 1}};
    actors[0].variables = duplicate;
    memset(output, 0xa5, sizeof output); length = 99;
    assert(sf2_perk_queries_resolve(&state, &q, output, sizeof output, &length) == SF2_ANIM_FORMAT);
    assert((unsigned char)output[0] == 0xa5 && length == 99);
    q.name = (Sf2ItemText)T("CurrentFight"); q.property = (Sf2ItemText)T("isRaid");
    assert(sf2_perk_queries_resolve(&state, &q, output, sizeof output, &length) == SF2_ANIM_OK);
    assert(!strcmp(output, "1"));
    state.fight_type = 20;
    assert(sf2_perk_queries_resolve(&state, &q, output, sizeof output, &length) == SF2_ANIM_OK);
    assert(!strcmp(output, "0"));
    state.fight_present = 0;
    assert(sf2_perk_queries_resolve(&state, &q, output, sizeof output, &length) == SF2_ANIM_END);
    assert(!strcmp(output, "0"));
    return 0;
}
