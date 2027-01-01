#include "sf2/fight_labels.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
int main(void) {
    assert(!sf2_fight_label_sprite(0));
    assert(!sf2_fight_label_sprite(UINT32_MAX));
    assert(!strcmp(sf2_fight_label_sprite(2), "round.png"));
    Sf2FightLabelPlacement p;
    sf2_fight_label_place(367, 88, &p);
    assert(p.word_x==-66 && p.number_x==205.5f);
    sf2_fight_label_place(0, 0, 0);
    for (unsigned i=0;i<10000;i++) {
        sf2_fight_label_place((float)i, (float)(i%999), &p);
        assert(isfinite(p.word_x) && isfinite(p.number_x));
        assert(p.word_x<=-22 && p.number_x>=22);
    }
    puts("test_fight_labels: PASS");
}
