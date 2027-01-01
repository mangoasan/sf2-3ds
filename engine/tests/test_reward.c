/* test_reward STAGES.sf2: every Reward of every Fight for some levels, one line each, for tools/verify-rewards.py. */
#include "sf2/reward.h"
#include <stdio.h>
#include <stdlib.h>

int main(int argc, char **argv) {
    static const uint32_t levels[] = {1, 2, 3, 4, 5, 6, 12, 52};
    if (argc != 2) return 2;
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 2;
    fseek(f, 0, SEEK_END);
    const size_t n = (size_t)ftell(f);
    rewind(f);
    uint8_t *d = malloc(n);
    const uint8_t *p;
    uint32_t bytes;
    Sf2Tree t;
    if (!d || fread(d, 1, n, f) != n || sf2_data_check(d, n, "TREE", SF2_TREE_VERSION, &p, &bytes) || sf2_tree_open(&t, p, bytes)) return 3;
    fclose(f);
    const uint32_t zones = sf2_tree_child(&t, 0, "Zones");
    for (uint32_t z = sf2_tree_child(&t, zones, "Zone"); z != SF2_TREE_NONE; z = sf2_tree_next(&t, z, "Zone"))
        for (uint32_t b = sf2_tree_child(&t, z, "Battle"); b != SF2_TREE_NONE; b = sf2_tree_next(&t, b, "Battle"))
            for (uint32_t i = sf2_tree_child(&t, b, "Fight"); i != SF2_TREE_NONE; i = sf2_tree_next(&t, i, "Fight")) {
                const uint32_t many = sf2_stage_rewards(&t, i);
                for (uint32_t r = 0; r < many; ++r) for (size_t l = 0; l < sizeof(levels) / sizeof(levels[0]); ++l) {
                    Sf2StageReward w, last;
                    if (!sf2_stage_reward(&t, i, r, levels[l], &w) || !sf2_stage_reward(&t, i, many + 5u, levels[l], &last)) return 4;
                    if (r + 1u == many && (last.money != w.money || last.bonus != w.bonus)) return 5;     /* past the end: the last one */
                    printf("%lld %lld %d %g\n", (long long)w.money, (long long)w.experience, w.bonus, (double)w.prize_base);
                }
            }
    free(d);
    return 0;
}
