#include "sf2/fight_perks.h"
#include <assert.h>
#include <stdio.h>
int main(void) {
    uint32_t seed = 1u;
    for (int i = 0; i < 4000; ++i) {                /* every health is accepted; opened at 40% and less */
        seed = seed * 1103515245u + 12345u;
        const float health = (float)(seed >> 8) / 16777216.0f;
        uint8_t block = 1u;
        assert(sf2_fight_perks_before_critical(SF2_FIGHT_PERK_BEGINNER, &health, &block) == SF2_ANIM_OK);
        assert(health < 0.0001f || block == (health > 0.4000005f) || (health > 0.39999f && health < 0.40001f));
    }
    float health = 0.1f;
    uint8_t block = 0u;
    assert(sf2_fight_perks_before_critical(SF2_FIGHT_PERK_BEGINNER, &health, &block) == SF2_ANIM_OK && !block);
    block = 1u;
    assert(sf2_fight_perks_before_critical(0u, &health, &block) == SF2_ANIM_OK && block);
    health = 0.4f;
    assert(sf2_fight_perks_before_critical(SF2_FIGHT_PERK_BEGINNER, &health, &block) == SF2_ANIM_OK && !block);
    assert(sf2_fight_perks_before_critical(1u, &health, 0) == SF2_ANIM_ARGUMENT);
    puts("test_fight_perks: PASS");
}
