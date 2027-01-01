#ifndef SF2_RULE_DRAW_H
#define SF2_RULE_DRAW_H

#include <stdint.h>
#include <string.h>

enum { SF2_RULE_ROWS = 64 };                         /* of one RandomRule with NoDoubles: the longest of stages.xml has 12 */

/* 0x4a4bb59c: which of the count rules of a <RandomRule> is on in this round. The first draw takes the one step of *random that every RandomRule
 * takes; the later rounds go on from there by themselves. doubles 0: NoDoubles. */
static inline uint32_t sf2_rule_draw(uint32_t count, uint32_t round, int doubles, uint32_t *random)
{
    *random = *random * 1103515245u + 12345u;
    uint32_t own = *random, rows[SF2_RULE_ROWS], left = 0u, at = 0u;
    if (doubles || count > SF2_RULE_ROWS) {
        for (uint32_t k = 0u; k < round; ++k) own = own * 1103515245u + 12345u;
        return (own >> 16) % count;
    }
    for (uint32_t k = 0u; k <= round; ++k) {
        if (!left) while (left < count) { rows[left] = left; ++left; }      /* 0x4a4bb474: all of them again */
        if (k) own = own * 1103515245u + 12345u;
        const uint32_t n = (own >> 16) % left;
        at = rows[n];
        memmove(&rows[n], &rows[n + 1u], (left - n - 1u) * sizeof(rows[0]));
        --left;
    }
    return at;
}

#endif
