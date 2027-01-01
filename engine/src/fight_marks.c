#include "sf2/fight_marks.h"

_Static_assert(sizeof(Sf2FightMark) == 16, "mark layout");
_Static_assert(sizeof(Sf2FightMarks) == 132, "marks layout");

int sf2_fight_marks_init(Sf2FightMarks *marks, uint32_t side, int32_t rounds, float width) {
    if (!marks || rounds > SF2_FIGHT_MARKS_MAX) return 1;
    const float sign = side ? 1.0f : -1.0f;
    float x = side ? 77.0f : -77.0f;
    marks->count = 0u;
    for (int32_t i = 0; i < rounds; ++i) {
        Sf2FightMark *m = &marks->marks[marks->count++];
        m->x = x;
        m->y = -116.0f;
        m->scale_x = side ? -1.0f : 1.0f;
        m->done = 0u;
        x += (width - 1.0f) * sign;
    }
    return 0;
}

void sf2_fight_marks_update(Sf2FightMarks *marks, int32_t wins) {
    if (!marks) return;
    const int32_t count = (int32_t)marks->count < wins ? (int32_t)marks->count : wins;
    for (int32_t i = 0; i < count; ++i) marks->marks[i].done = 1u;
}
