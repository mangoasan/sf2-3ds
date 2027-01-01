#ifndef SF2_PERK_EXPRESSION_H
#define SF2_PERK_EXPRESSION_H

#include "sf2/perk.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Parameter expansion stage 4a6e0a30, not numerical evaluation. Whitespace is
 * removed first (including inside quotes), then original lexical tokens are
 * visited once. For each underscore token replace the FIRST occurrence in the
 * changing string. Inserted values are not recursively parsed. Query names
 * and properties (?Name[arguments].Property) and quoted literals are skipped;
 * arguments are visited. The supported source grammar is ASCII identifiers,
 * decimal numbers, operators, grouping, quoted literals and nested queries.
 * Escaped quotes/backslashes and non-ASCII expressions return UNSUPPORTED.
 * Parameters may contain arbitrary non-NUL bytes. Tokens/values are never
 * trimmed. Unknown parameters lose their initial underscore.
 * Caller supplies disjoint scratch >= input.length+1 + output capacity;
 * scratch is disposable on every return. Output and *length change only on
 * success. capacity includes the terminal NUL; *length excludes it. No heap.
 * capacity must fit normalized input and every intermediate replacement,
 * even if a later replacement would shorten the final result.
 */
Sf2AnimResult sf2_perk_expand_expression(Sf2ItemText input,
    const Sf2PerkParameter *parameters, uint32_t parameter_count,
    char *output, size_t capacity, size_t *length,
    char *scratch, size_t scratch_size);

#ifdef __cplusplus
}
#endif
#endif
