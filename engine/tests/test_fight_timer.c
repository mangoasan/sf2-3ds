#include "sf2/fight_timer.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
int main(void) {
    static const Sf2FontGlyph font[] = {{'0', 46, 1, 41, 56, 2, 34, 36, 0}, {'1', 128, 58, 33, 54, 4, 35, 36, 0}, {'9', 88, 1, 41, 55, 2, 34, 36, 0}};
    Sf2FontLine line;
    assert(!sf2_font_line(font, 3u, 134, "99", &line));
    assert(line.count == 2u && line.width == 77.0f && line.height == 134.0f);
    assert(line.sprites[0].x == 22.5f && line.sprites[0].y == 72.5f && line.sprites[1].x == 58.5f);
    assert(!sf2_font_line(font, 3u, 134, "1", &line) && line.sprites[0].x < 20.5f);
    assert(!sf2_font_line(font, 3u, 134, "x", &line) && line.count == 0u && line.width == 0.0f);
    assert(sf2_font_line(font, 3u, 134, "", &line) && sf2_font_line(0, 3u, 134, "1", &line) && sf2_font_line(font, 3u, 134, "1\n", &line));
    assert(sf2_font_line(font, 3u, 134, "0000000000000", &line) && !sf2_font_line(font, 3u, 134, "000000000000", &line));
    assert(!sf2_font_line(font, 3u, 134, "1000", &line) && line.width == 159.0f && line.sprites[1].x == 68.5f);
    char text[12];
    assert(sf2_fight_timer_text(99, text) == 2u && !strcmp(text, "99"));
    assert(sf2_fight_timer_text(-7, text) == 1u && !strcmp(text, "0"));
    assert(sf2_fight_timer_text(2147483647, text) == 10u && !strcmp(text, "2147483647"));
    assert(!sf2_fight_timer_text(1, 0));
    Sf2FightTimerPlace place;
    sf2_fight_timer_place(134, &place);
    sf2_fight_timer_place(134, 0);
    assert(place.x == -3.0f && place.y == -60.0f && place.scale > 1.119f && place.scale < 1.12f && place.red == 255u);
    puts("test_fight_timer: PASS");
}
