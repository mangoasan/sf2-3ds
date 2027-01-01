#include "sf2/fight_labels.h"
const char *sf2_fight_label_sprite(uint32_t label) {
    switch (label) {
    case 2: return "round.png";
    case 5: return "fight.png";
    case 6: return "perfect.png";
    case 7: return "great.png";
    case 9: return "timesup.png";
    default: return 0;
    }
}
void sf2_fight_label_place(float word_width, float number_width,
                          Sf2FightLabelPlacement *out) {
    if (!out) return;
    out->number_x = word_width * 0.5f + 22.0f;
    out->word_x = -(number_width * 0.5f) - 22.0f;
}
