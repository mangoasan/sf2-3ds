/* test_perk_tree PROGRESS.sf2 USER.sf2 SEED: a player who rises level by level and takes an open option by chance; every step is printed for
 * tools/verify-perk-tree.py. What is not open must be refused and change nothing. */
#include "sf2/perk_tree.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static Sf2Tree load(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) exit(2);
    uint8_t *d = malloc(1u << 20);
    const size_t n = d ? fread(d, 1, 1u << 20, f) : 0;
    fclose(f);
    const uint8_t *p;
    uint32_t bytes;
    Sf2Tree t;
    if (sf2_data_check(d, n, "TREE", SF2_TREE_VERSION, &p, &bytes) || sf2_tree_open(&t, p, bytes)) exit(2);
    return t;
}

int main(int argc, char **argv) {
    static Sf2Account a, before;
    static Sf2PerkRow rows[64];
    if (argc != 4) return 2;
    const Sf2Tree t = load(argv[1]), user = load(argv[2]);
    uint32_t seed = (uint32_t)atoi(argv[3]);
    if (!sf2_account_new(&a, &user, 1u)) return 3;
    for (a.level = 1; a.level <= 52; ++a.level) {
        if (a.level % 5u == 3u) continue;                   /* a level without a visit: two rows wait in the next one */
        for (uint32_t waiting; (waiting = sf2_perk_waiting(&t, &a)) != 0;) {
            const uint32_t n = sf2_perk_rows(&t, &a, rows, 64u);
            uint32_t open[SF2_PERK_OPTIONS], count = 0, row = 0;
            for (uint32_t i = 0; i < n; ++i) for (uint32_t o = 0; o < rows[i].count; ++o) {
                if (rows[i].options[o].state == SF2_PERK_OPEN) {
                    if (count && row != i) return 4;        /* one row at a time */
                    row = i;
                    open[count++] = o;
                } else {
                    before = a;
                    if (sf2_perk_learn(&t, &a, rows[i].level, rows[i].options[o].name) || memcmp(&before, &a, sizeof(a))) return 5;
                }
            }
            if (!count) return 6;
            seed = seed * 1103515245u + 12345u;
            const uint32_t pick = open[(seed >> 16) % count];
            const char *name = rows[row].options[pick].name, *text = sf2_perk_description(&t, name, rows[row].options[pick].step);
            printf("%u %u %u %s %u %s |", a.level, waiting, rows[row].level, name, rows[row].options[pick].step, text ? text : "-");
            for (uint32_t i = 0; i < count; ++i) printf(" %s", rows[row].options[open[i]].name);
            printf("\n");
            if (!sf2_perk_learn(&t, &a, rows[row].level, name) || sf2_perk_step(&a, name) != rows[row].options[pick].step) return 7;
        }
    }
    return a.lost ? 8 : 0;
}
