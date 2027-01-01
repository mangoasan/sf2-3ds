#include "sf2/fight_results.h"
#include <assert.h>
#include <stdio.h>
int main(void) {
    static const Sf2FightPrizeFactors factors = {5.0f, 2.0f, 1.0f, 3.0f, 0.0f};
    static const Sf2FontGlyph glyphs[] = {{'A', 0, 0, 20, 30, 1, 2, 22, 0}, {' ', 0, 0, 3, 1, 0, 0, 16, 0}, {0xd7, 0, 0, 28, 27, 0, 0, 30, 0}, {'2', 0, 0, 20, 30, 0, 0, 24, 0}};
    static const Sf2FightNameFont font = {107, 1.0f, 0.85f, -5.0f};
    Sf2FightScore score = {1, 0, 6, 0};
    Sf2FightPrize prize = {{0}};
    Sf2FightResults results;
    Sf2FightResultRow row;
    Sf2FightResultLabel label;
    Sf2FightNamePlace place;
    sf2_fight_score_hit(&score, 1u, 1u, 1u);
    sf2_fight_score_hit(&score, 0u, 0u, 1u);
    sf2_fight_score_hit(0, 1u, 0u, 1u);
    assert(score.shock == 1 && score.first == 1);
    assert(sf2_fight_prize_base(0.0f, 70, 0.002f) == 1 && sf2_fight_prize_base(2.0f, 70, 0.002f) == 2);
    sf2_fight_prize_add(&prize, &factors, &score, 70, 1);
    sf2_fight_prize_add(0, &factors, &score, 70, 1);
    assert(prize.gold[SF2_RESULT_TOTAL] == 86 && prize.gold[SF2_RESULT_COMBO] == 6);
    sf2_fight_results_init(&results, &prize);
    sf2_fight_results_update(&results);
    sf2_fight_results_row(&results, 0u, &row);
    assert(!row.label_visible && !row.number_visible);
    while (!results.finished) sf2_fight_results_update(&results);
    assert(results.frame == SF2_RESULTS_BUTTON_FRAME && sf2_fight_results_shade(&results) == 250u && !sf2_fight_results_shade(0));
    sf2_fight_results_update(&results);
    sf2_fight_results_row(&results, SF2_RESULT_TOTAL, &row);
    sf2_fight_results_row(&results, SF2_RESULT_ROWS, &row);
    assert(row.number == 86 && row.y == -226.0f && row.label_x == -315.0f);
    assert(!sf2_fight_result_label(glyphs, 4u, 90, "AAAAAAAAAAAAAA", 2, &label) && label.count == 17u && label.width == 14.0f * 22.0f + 70.0f);
    assert(!sf2_fight_result_label(glyphs, 4u, 90, "AA", -1, &label) && label.count == 2u);
    assert(sf2_fight_result_label(glyphs, 4u, 90, "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", -1, &label) == 1);
    assert(!sf2_fight_result_label(glyphs, 4u, 90, "", -1, &label) && !label.count);
    sf2_fight_result_text(&font, 1u, 85.0f, 315.0f, 0.0f, 34.0f, &place);
    assert(place.x < 302.0f && sf2_fight_result_coin(&font, 85.0f, 34.0f) < 283.0f);
    puts("test_fight_results: PASS");
}
