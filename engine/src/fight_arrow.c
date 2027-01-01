#include "sf2/fight_arrow.h"
#include "sf2/sine.h"

_Static_assert(sizeof(Sf2FightArrow) == 16, "arrow layout");

void sf2_fight_arrow_step(Sf2FightArrow *a, const Sf2FightCamera *c, const Sf2FightScene *s, float pivot_x, int32_t flashing) {
    if (!a || !c || !s || flashing <= 0) return;
    if (flashing < a->frame) a->frame = 0;
    const double light = sf2_sine_double(3.14159265358979311600 / (double)flashing * (double)a->frame) * 127.5 + 127.5;
    a->alpha = light > 0.0 ? (uint32_t)light & 0xffu : 0u;
    a->x = c->x - (s->width * 0.5f - pivot_x) * c->scale;
    a->y = 0.0f - (s->lift + s->lift) * c->scale - 10.0f;
    ++a->frame;
}
