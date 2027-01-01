#include "sf2/input_keys.h"
#include <assert.h>
#include <string.h>

int main(void) {
    uint32_t repeated[] = {3u, 3u}, one[] = {3u}, out = 77u;
    uint8_t scratch[4] = {0xa5u, 0xa5u, 0xa5u, 0xa5u};
    Sf2KeyInfo required = {{repeated, 2u}, {NULL, 0u}, {NULL, 0u}, 0u};
    Sf2KeyInfo available = {{one, 1u}, {NULL, 0u}, {NULL, 0u}, 0u};
    assert(sf2_keys_match(&required, &available, scratch, 4u, &out) == SF2_ANIM_OK && out == 0u);
    available.tap = required.tap;
    assert(sf2_keys_match(&required, &available, scratch, 1u, &out) == SF2_ANIM_RANGE && out == 0u);
    assert(scratch[0] == 0xa5u);
    assert(sf2_keys_match(&required, &available, NULL, 4u, &out) == SF2_ANIM_ARGUMENT);
    assert(sf2_keys_match(&required, &available, scratch, 4u, &out) == SF2_ANIM_OK && out == 1u);
    assert(scratch[2] == 0xa5u);
    assert(sf2_keys_finalize(&required) == SF2_ANIM_OK && required.disjoint == 1u);
    required.hold = required.tap;
    assert(sf2_keys_finalize(&required) == SF2_ANIM_OK && required.disjoint == 0u);
    /* Same storage in two lists: original hold then tap swaps twice. */
    assert(sf2_keys_mirror(&required, -1) == SF2_ANIM_OK && repeated[0] == 3u);
    required.hold.count = 0u;
    assert(sf2_keys_mirror(&required, -1) == SF2_ANIM_OK && repeated[0] == 7u);
    assert(sf2_keys_mirror(&required, -1) == SF2_ANIM_OK && repeated[0] == 3u);
    assert(sf2_keys_mirror(NULL, -1) == SF2_ANIM_ARGUMENT);
    Sf2ConditionKeys condition;
    memset(&condition, 0xa5, sizeof(condition));
    condition.negate = 0xffu;
    Sf2KeyContext context = {&available, 0, 0u, 0u, {0u, 0u}};
    assert(sf2_condition_keys_eval(&condition, &context, NULL, 0u, &out) == SF2_ANIM_OK && out == 0u);
    context.check_enabled = 1u;
    condition.direct = available;
    condition.mirrored = available;
    condition.negate = 0u;
    assert(sf2_condition_keys_eval(&condition, &context, scratch, 4u, &out) == SF2_ANIM_OK && out == 1u);
    condition.mirrored.release.count = 1u;
    out = 99u;
    assert(sf2_condition_keys_eval(&condition, &context, scratch, 4u, &out) == SF2_ANIM_ARGUMENT && out == 99u);
    context.direction = 1;
    assert(sf2_condition_keys_eval(&condition, &context, scratch, 4u, &out) == SF2_ANIM_OK && out == 1u);
    assert(sf2_keys_match(NULL, &available, scratch, 4u, &out) == SF2_ANIM_ARGUMENT);
    return 0;
}
