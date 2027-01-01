#include "sf2/perk_interpreter.h"
#include <assert.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

static Sf2AnimResult invalid_resolver(void *context, const Sf2PerkStringQuery *query,
    char *out, size_t capacity, size_t *length)
{
    (void)context; (void)query; (void)out;
    *length = capacity;
    return SF2_ANIM_OK;
}

int main(void)
{
    unsigned char *scratch = malloc(256 * 1024 + 1);
    assert(scratch);
    /* Deliberately unaligned scratch: arena must align its typed nodes. */
    Sf2PerkStringWorkspace w = {scratch + 1, 256 * 1024, 512, 16};
    const char *inputs[] = {"?F[1/3]*3", "max(1+2,3/2)", " -2", "\"a b\"", "1,,2", "_A+_B", "1/0"};
    const char *expected[] = {"0.999999", "max(1+2,3/2)", "(-2)", "\"ab\"", "1,2", "+", "0"};
    char output[1024]; size_t length;
    for (size_t i = 0; i < sizeof inputs / sizeof inputs[0]; ++i) {
        assert(sf2_perk_string_eval((Sf2ItemText){inputs[i], strlen(inputs[i])}, NULL, NULL,
            &w, output, sizeof output, &length) == SF2_ANIM_OK);
        assert(length == strlen(expected[i]) && !strcmp(output, expected[i]));
    }
    const char *bad[] = {"?F[1", "?F]1[", "?F", "?F[?G[1]]", "3%0", "\\x", "\xc3\xa9"};
    for (size_t i = 0; i < sizeof bad / sizeof bad[0]; ++i) {
        memset(output, 0xa5, sizeof output); length = 99;
        w.max_depth = 2;
        assert(sf2_perk_string_eval((Sf2ItemText){bad[i], strlen(bad[i])}, NULL, NULL,
            &w, output, sizeof output, &length) != SF2_ANIM_OK);
        assert((unsigned char)output[0] == 0xa5 && length == 99);
    }
    w.max_depth = 16;
    for (size_t capacity = 0; capacity < 9; ++capacity) {
        memset(output, 0xa5, sizeof output); length = 99;
        assert(sf2_perk_string_eval((Sf2ItemText){"?F[1/3]*3", 9}, NULL, NULL,
            &w, output, capacity, &length) == SF2_ANIM_RANGE);
        assert((unsigned char)output[0] == 0xa5 && length == 99);
    }
    memset(output, 0xa5, sizeof output); length = 99;
    assert(sf2_perk_string_eval((Sf2ItemText){"1", 1}, invalid_resolver, NULL,
        &w, output, sizeof output, &length) == SF2_ANIM_RANGE);
    assert((unsigned char)output[0] == 0xa5 && length == 99);
    w.scratch_size = 8;
    assert(sf2_perk_string_eval((Sf2ItemText){"123", 3}, NULL, NULL,
        &w, output, sizeof output, &length) == SF2_ANIM_RANGE);
    assert((unsigned char)output[0] == 0xa5 && length == 99);
    w.scratch_size = 256 * 1024;
    double value = 1.0 / 3.0;
    assert(sf2_perk_format_number(&value, 16, output, sizeof output, &length) == SF2_ANIM_OK);
    assert(!strcmp(output, "0.3333333333333333"));
    value = -0.0;
    assert(sf2_perk_format_number(&value, -1, output, sizeof output, &length) == SF2_ANIM_OK);
    assert(!strcmp(output, "-0"));
    /* Deterministic malformed text checks pointer/bounds behavior under both
     * sanitizers. No original compatibility is claimed for these inputs. */
    uint32_t state = 1938;
    static const char alphabet[] = "?[]_+*/%(),.01239sinmaxABC";
    for (uint32_t test = 0; test < 3000; ++test) {
        char input[64];
        size_t n = test % sizeof input;
        for (size_t i = 0; i < n; ++i) {
            state = state * 1664525U + 1013904223U;
            input[i] = alphabet[state % (sizeof alphabet - 1)];
        }
        memset(output, 0xa5, sizeof output); length = 99;
        Sf2AnimResult status = sf2_perk_string_eval((Sf2ItemText){input, n}, NULL, NULL,
            &w, output, sizeof output, &length);
        if (status) assert((unsigned char)output[0] == 0xa5 && length == 99);
        else assert(length < sizeof output && output[length] == 0);
    }
    free(scratch);
    return 0;
}
