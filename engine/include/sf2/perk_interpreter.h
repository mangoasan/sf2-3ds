#ifndef SF2_PERK_INTERPRETER_H
#define SF2_PERK_INTERPRETER_H

#include "sf2/item.h"
#include "sf2/perk_numeric.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    uint32_t kind; /* 1 query, 2 interpreter variable (including leading _) */
    Sf2ItemText name, property;
    const Sf2ItemText *arguments;
    uint32_t argument_count;
    Sf2ItemText value; /* rounded argument expression; empty for variables */
} Sf2PerkStringQuery;

/* Synchronous resolver. END preserves query.value. OK returns bytes in buffer
 * with *length excluding the terminator. Arguments/value are borrowed until
 * return. A variable's name includes its leading '_'. No recursive expansion
 * of resolver output. Root is also delivered, just as 4a20e508 does.
 * Resolver effects cannot be rolled back if a subsequent evaluation fails. */
typedef Sf2AnimResult (*Sf2PerkStringResolver)(void *context,
    const Sf2PerkStringQuery *query, char *buffer, size_t capacity, size_t *length);

/* 4a209544: _$ names go exclusively to the external provider. An unbound
 * provider/miss preserves that token's retained bytes, without ordinary lookup.
 * All callbacks/contexts are borrowed and may be rebound between runs. The
 * program retains no binding or ownership of a provider. Do not unbind/free a
 * provider during an active call. Query callback remains a separate channel. */
typedef struct {
    Sf2PerkStringResolver query, ordinary, external;
    void *query_context, *ordinary_context, *external_context;
} Sf2PerkStringBindings;
Sf2AnimResult sf2_perk_string_bound_resolve(void *context, const Sf2PerkStringQuery *query,
    char *buffer, size_t capacity, size_t *length);

typedef struct {
    void *scratch;
    size_t scratch_size;
    size_t query_capacity; /* maximum single resolver result, including NUL */
    uint32_t max_depth; /* 1..64, includes synthetic Root */
} Sf2PerkStringWorkspace;

/* ASCII string interpreter 4a20c18c/4a20e7dc, including runtime RPN parsing,
 * default-6 decimal boundaries, comma splitting, and first-occurrence token
 * replacement. Not Set expansion. Unsupported arithmetic stays text, as in
 * the original; division/modulo by zero returns RANGE. Input/output/scratch
 * are disjoint; scratch is disposable. Output/length change only on success.
 * C locale, IEEE round-to-nearest, no fast-math/FMA; libc strtod/snprintf and
 * libm are required. Their internal allocation is owned by libc. */
Sf2AnimResult sf2_perk_string_eval(Sf2ItemText input,
    Sf2PerkStringResolver resolver, void *context,
    const Sf2PerkStringWorkspace *workspace,
    char *output, size_t capacity, size_t *length);

/* Persistent tree. Compile copies source into workspace storage; each _token
 * has its own query_capacity-byte retained value. Keep that storage alive,
 * fixed in address and disjoint from run scratch/input/output. Do not edit or
 * copy the handle: aliases would share mutable node state. Compile failure
 * leaves the handle unchanged, but compile storage is disposable on failure.
 * Recompiling requires separate/new storage if the old tree is still live. */
typedef struct {
    void *root;
    size_t query_capacity;
    uint32_t max_depth;
} Sf2PerkStringProgram;

Sf2AnimResult sf2_perk_string_compile(Sf2PerkStringProgram *program, Sf2ItemText input,
    const Sf2PerkStringWorkspace *storage);
/* Constructor state without parsing: its empty query name differs from the
 * synthetic Root produced by compile(""). Conditions use this for absent
 * Min/Max attributes, where their parser skips 4a20c18c entirely. */
Sf2AnimResult sf2_perk_string_init(Sf2PerkStringProgram *program,
    const Sf2PerkStringWorkspace *storage);
/* Reuses tree; variable END retains its last bytes, including after a miss.
 * Variable query.value exposes those bytes. Queries/ordinary tokens are
 * recomputed each run. Resolver and variable updates survive later errors;
 * output/length remain atomic. No reentry/concurrent use of the same tree.
 * Run workspace query_capacity/max_depth must match the compile settings. */
Sf2AnimResult sf2_perk_string_run(Sf2PerkStringProgram *program,
    Sf2PerkStringResolver resolver, void *context, const Sf2PerkStringWorkspace *workspace,
    char *output, size_t capacity, size_t *length);
/* Invalidates handle only: caller owns/reclaims storage, no hidden heap or
 * actor/query context ownership. Not the full C++ Perk/Trigger destructor. */
void sf2_perk_string_release(Sf2PerkStringProgram *program);

/* C-locale defaultfloat precision 6 (precision=-1) or fixed 0..16. The value
 * is passed by pointer to avoid a float ABI change. Atomic on buffer failure. */
Sf2AnimResult sf2_perk_format_number(const double *value, int32_t precision,
    char *output, size_t capacity, size_t *length);

/* Direct numeric text parser shared by Abs/Compare. No comma string splitting
 * or default-6 formatting. FORMAT means nonnumeric; output stays unchanged.
 * Scratch is caller-owned and disjoint from text/output/outer interpreter. */
Sf2AnimResult sf2_perk_numeric_text(Sf2ItemText text, void *scratch, size_t size, double *value);

/* Concrete bridge for the already recovered Aspect / PlayerParameter paths.
 * Fields remain explicit decoded snapshots, not a complete actor runtime. */
typedef struct {
    const Sf2PerkActorNumbers *actors;
    uint32_t actor_count, me;
    uint32_t aspect_settings[3];
    uint32_t aspect_defined;
} Sf2PerkStringNumbers;

Sf2AnimResult sf2_perk_string_numbers(void *context,
    const Sf2PerkStringQuery *query, char *output, size_t capacity, size_t *length);

#ifdef __cplusplus
}
#endif
#endif
