/* Totals of a player from a text file: for each case "case NAMES LEVEL ITEMS RULES", the rows "NAME START GAIN ITEM..." and the
 * rules "NAME VALUE"; prints the totals of a case in one line. Run by tools/verify-fight-attributes.py with sanitizers. */
#include "sf2/fight_attributes.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define NAMES 32
#define ITEMS 8
#define RULES 8

int main(int argc, char **argv)
{
    FILE *f = argc == 2 ? fopen(argv[1], "r") : NULL;
    unsigned names, items, rules;
    int level, cases = 0;
    if (!f) return 2;
    while (fscanf(f, " case %u %d %u %u", &names, &level, &items, &rules) == 4) {
        static char text[NAMES][48], rule_text[RULES][48];
        Sf2PerkRatingIntAttr start[NAMES], gain[NAMES], worn[ITEMS][NAMES], totals[NAMES];
        Sf2FightAttributeList lists[ITEMS];
        Sf2FightAttributeRule rows[RULES];
        if (names > NAMES || items > ITEMS || rules > RULES) return 3;
        for (unsigned i = 0; i < names; ++i) {
            int a, b;
            if (fscanf(f, " %47s %d %d", text[i], &a, &b) != 3) return 4;
            const Sf2ItemText t = {text[i], strlen(text[i])};
            start[i] = (Sf2PerkRatingIntAttr){t, a};
            gain[i] = (Sf2PerkRatingIntAttr){t, b};
            totals[i] = (Sf2PerkRatingIntAttr){t, -77};
            for (unsigned k = 0; k < items; ++k) {
                if (fscanf(f, " %d", &a) != 1) return 4;
                worn[k][i] = (Sf2PerkRatingIntAttr){t, a};
            }
        }
        for (unsigned k = 0; k < items; ++k) lists[k] = (Sf2FightAttributeList){worn[k], names};
        for (unsigned k = 0; k < rules; ++k) {
            if (fscanf(f, " %47s %f", rule_text[k], &rows[k].value) != 2) return 4;
            rows[k].name = (Sf2ItemText){rule_text[k], strlen(rule_text[k])};
        }
        Sf2FightHitData data;
        memset(&data, 0, sizeof(data));
        data.fighters[0].attributes = totals;
        data.fighters[0].attribute_count = names;
        const Sf2FightPlayerNumbers numbers = {{start, names}, {gain, names}, level, lists, items, rows, rules};
        if (sf2_fight_player_attributes(&data, 0u, &numbers) != SF2_ANIM_OK) return 5;
        if (sf2_fight_player_attributes(&data, 2u, &numbers) != SF2_ANIM_ARGUMENT || sf2_fight_player_attributes(NULL, 0u, &numbers) != SF2_ANIM_ARGUMENT) return 6;
        for (unsigned i = 0; i < names; ++i) printf("%d%c", (int)totals[i].value, i + 1 < names ? ' ' : '\n');
        ++cases;
    }
    fclose(f);
    fprintf(stderr, "%d cases\n", cases);
    return 0;
}
