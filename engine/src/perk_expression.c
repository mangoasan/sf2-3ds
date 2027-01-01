#include "sf2/perk_expression.h"
#include <string.h>

static int space(unsigned char c)
{
    return c == ' ' || (c >= '\t' && c <= '\r');
}

static int delimiter(char c)
{
    return strchr("+-*/%<>=!&|^,()[]?:", c) != NULL;
}

Sf2AnimResult sf2_perk_expand_expression(Sf2ItemText input,
    const Sf2PerkParameter *parameters, uint32_t count,
    char *output, size_t capacity, size_t *length,
    char *scratch, size_t scratch_size)
{
    if ((!input.data && input.length) || !output || !length || !scratch ||
        (!parameters && count)) return SF2_ANIM_ARGUMENT;
    /* Validate every parameter even if the expression never uses it. */
    Sf2ItemText checked;
    Sf2AnimResult status = sf2_perk_rating_parameter(&checked,
        (Sf2ItemText){"x", 1}, parameters, count);
    if (status != SF2_ANIM_OK) return status;
    for (uint32_t p = 0; p < count; ++p) {
        if ((parameters[p].name.length && memchr(parameters[p].name.data, 0, parameters[p].name.length)) ||
            (parameters[p].value.length && memchr(parameters[p].value.data, 0, parameters[p].value.length)))
            return SF2_ANIM_UNSUPPORTED;
    }
    if (!capacity || input.length == SIZE_MAX || input.length + 1 > scratch_size ||
        capacity > scratch_size - (input.length + 1)) return SF2_ANIM_RANGE;
    char *normalized = scratch;
    char *result = scratch + input.length + 1;
    size_t n = 0;
    for (size_t i = 0; i < input.length; ++i) {
        unsigned char c = (unsigned char)input.data[i];
        if (!c || c >= 128 || c == '\\') return SF2_ANIM_UNSUPPORTED;
        if (!space(c)) normalized[n++] = (char)c;
    }
    normalized[n] = 0;
    if (n >= capacity) return SF2_ANIM_RANGE;
    memcpy(result, normalized, n + 1);
    size_t used = n;
    for (size_t i = 0; i < n;) {
        if (normalized[i] == '\'' || normalized[i] == '"') {
            char quote = normalized[i++];
            while (i < n && normalized[i] != quote) ++i;
            if (i == n) return SF2_ANIM_UNSUPPORTED;
            ++i;
            continue;
        }
        if (normalized[i] == '?') {
            ++i;
            while (i < n && !delimiter(normalized[i])) ++i;
            continue;
        }
        if (normalized[i] == ']') {
            ++i;
            if (i < n && normalized[i] == '.') {
                ++i;
                while (i < n && !delimiter(normalized[i])) ++i;
            }
            continue;
        }
        if (delimiter(normalized[i])) { ++i; continue; }
        size_t begin = i;
        while (i < n && !delimiter(normalized[i])) ++i;
        if (normalized[begin] != '_') continue;
        size_t token_length = i - begin;
        Sf2ItemText replacement;
        status = sf2_perk_rating_parameter(&replacement,
            (Sf2ItemText){normalized + begin, token_length}, parameters, count);
        if (status != SF2_ANIM_OK) return status;
        size_t position = 0;
        while (position <= used && (token_length > used - position ||
               memcmp(result + position, normalized + begin, token_length))) ++position;
        if (position > used) return SF2_ANIM_UNSUPPORTED;
        size_t remainder = used - token_length;
        if (replacement.length >= capacity || remainder >= capacity - replacement.length)
            return SF2_ANIM_RANGE;
        memmove(result + position + replacement.length, result + position + token_length,
            used - position - token_length + 1);
        if (replacement.length) memcpy(result + position, replacement.data, replacement.length);
        used = remainder + replacement.length;
    }
    memcpy(output, result, used + 1);
    *length = used;
    return SF2_ANIM_OK;
}
