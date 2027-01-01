#include "sf2/fight_marks.h"
#include <assert.h>
#include <stdio.h>
int main(void) {
    Sf2FightMarks left, right;
    assert(sf2_fight_marks_init(0, 0u, 2, 33.0f) && sf2_fight_marks_init(&left, 0u, SF2_FIGHT_MARKS_MAX + 1, 33.0f));
    assert(!sf2_fight_marks_init(&left, 0u, 2, 33.0f) && !sf2_fight_marks_init(&right, 1u, SF2_FIGHT_MARKS_MAX, 33.0f));
    assert(left.count == 2u && left.marks[0].x == -77.0f && left.marks[1].x == -109.0f && left.marks[1].y == -116.0f);
    assert(right.marks[7].x == 77.0f + 7.0f * 32.0f && right.marks[0].scale_x == -1.0f);
    sf2_fight_marks_update(&left, 1);
    assert(left.marks[0].done == 1u && left.marks[1].done == 0u);
    sf2_fight_marks_update(&left, 9);
    sf2_fight_marks_update(&right, -3);
    sf2_fight_marks_update(0, 1);
    assert(left.marks[1].done == 1u && right.marks[0].done == 0u);
    assert(!sf2_fight_marks_init(&left, 0u, -1, 33.0f) && left.count == 0u);
    puts("test_fight_marks: PASS");
}
