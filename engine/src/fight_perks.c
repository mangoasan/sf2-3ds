#include "sf2/fight_perks.h"
#include "sf2/perk_handlers.h"
#include <string.h>

#define WORKSPACE 3072u
#define RESULT 64u

/* The Condition tag LessEqual of 0x4a6f93d4: ?Compare[Value1,Value2,LessEqual]. */
static Sf2AnimResult enemy_health_at_most(float health, const char *limit, uint32_t *holds)
{
    char text[96];
    static const char head[] = "?Compare[?PlayerParameter[Enemy].Health,", tail[] = ",LessEqual]";
    const size_t digits = strlen(limit);
    memcpy(text, head, sizeof(head) - 1u);
    memcpy(text + sizeof(head) - 1u, limit, digits);
    memcpy(text + sizeof(head) - 1u + digits, tail, sizeof(tail));

    _Alignas(8) unsigned char scratch[WORKSPACE], numeric[2048];
    Sf2PerkActorNumbers actors[2] = {{0}};
    actors[0].parent = actors[1].parent = UINT32_MAX;
    actors[0].enemy = 1u;
    memcpy(&actors[1].health_bits, &health, 4u);
    Sf2PerkContext context = {0};
    context.queries.numbers = (Sf2PerkStringNumbers){.actors = actors, .actor_count = 2u, .me = 0u};
    context.hit.player = context.hit.enemy = UINT32_MAX;
    Sf2PerkHandlers handlers = {.base = &context, .numeric_scratch = numeric, .numeric_scratch_size = sizeof(numeric)};
    const Sf2PerkStringWorkspace workspace = {scratch, sizeof(scratch), RESULT, 8u};
    char answer[RESULT];
    size_t length = 0u;
    Sf2AnimResult rc = sf2_perk_string_eval((Sf2ItemText){text, strlen(text)}, sf2_perk_handlers_resolve, &handlers, &workspace,
                                            answer, sizeof(answer), &length);
    if (rc != SF2_ANIM_OK) return rc;
    double value = 0.0;
    rc = sf2_perk_numeric_text((Sf2ItemText){answer, length}, numeric, sizeof(numeric), &value);
    if (rc == SF2_ANIM_OK) *holds = value != 0.0;
    return rc;
}

Sf2AnimResult sf2_fight_perks_before_critical(uint32_t perks, const float *enemy_health, uint8_t *block)
{
    if (!block || !enemy_health) return SF2_ANIM_ARGUMENT;
    if (!(perks & SF2_FIGHT_PERK_BEGINNER) || !*block) return SF2_ANIM_OK;
    uint32_t holds = 0u;
    Sf2AnimResult rc = enemy_health_at_most(*enemy_health, "0.4", &holds);
    if (rc == SF2_ANIM_OK && holds) *block = 0u;
    return rc;
}
