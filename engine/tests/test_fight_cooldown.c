#include "sf2/fight_cooldown.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void) {
    Sf2PerkCooldownIndicator values[5]={{0}};
    Sf2FightCooldownHud hud={{&values[0],&values[1],&values[2],&values[3],&values[4]}};
    Sf2FightCooldownMessage message={16,0x3f7d70a4u,1,0}; /* 0.99 */
    values[3].current_bits=0x42c80000u; /* 100; Magic target 97, rate 3 */
    assert(!sf2_fight_cooldown_notify(&hud,&message));
    assert(values[3].rate_bits==0x40400000u && values[3].target_bits==0x42c20000u);
    /* Rate uses the unclamped percentage (200), not clamped target (100). */
    message=(Sf2FightCooldownMessage){13,0x40000000u,2,0xffffffffu};
    values[0].current_bits=0x42480000u; /* 50 */
    assert(!sf2_fight_cooldown_notify(&hud,&message));
    assert(values[0].rate_bits==0x42960000u && values[0].target_bits==0x42c80000u);
    /* Saturating VCVT then wrapping abs(INT_MIN), followed by float conversion. */
    message=(Sf2FightCooldownMessage){13,0,0,0};
    values[0].current_bits=0xff800000u;
    assert(!sf2_fight_cooldown_notify(&hud,&message));
    assert(values[0].rate_bits==0xcf000000u);
    /* A negative duration must not even consume the current NaN field. */
    message=(Sf2FightCooldownMessage){17,0x80000000u,0x80000000u,0};
    values[4]=(Sf2PerkCooldownIndicator){0x7f800001u,0x12345678u,0};
    assert(!sf2_fight_cooldown_notify(&hud,&message));
    assert(values[4].current_bits==0x7f800001u && values[4].rate_bits==0x12345678u);
    assert(values[4].target_bits==0x80000000u);
    Sf2PerkCooldownIndicator saved[5];
    memcpy(saved,values,sizeof saved);
    message.button=12;
    assert(!sf2_fight_cooldown_notify(NULL,&message));
    message.button=0xffffffffu;
    assert(!sf2_fight_cooldown_notify(&hud,&message));
    assert(!memcmp(saved,values,sizeof saved));
    assert(sf2_fight_cooldown_notify(&hud,NULL)==SF2_ANIM_ARGUMENT);
    message.button=16;
    assert(sf2_fight_cooldown_notify(NULL,&message)==SF2_ANIM_ARGUMENT);
    hud.indicators[3]=NULL;
    assert(sf2_fight_cooldown_notify(&hud,&message)==SF2_ANIM_ARGUMENT);
    assert(!memcmp(saved,values,sizeof saved));
    puts("Fight cooldown ASan/UBSan PASS");
    return 0;
}
