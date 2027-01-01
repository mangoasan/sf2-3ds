#include "sf2/perk_interpreter.h"
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct Node Node;
struct Node {
    uint32_t kind;
    Sf2ItemText source, name, property, body, value;
    Node *children, *next;
    char *variable_storage; /* persistent only; never points into run scratch */
};

typedef struct {
    unsigned char *bytes;
    size_t size, used, query_capacity;
    uint32_t max_depth;
    Sf2PerkStringResolver resolver;
    void *context;
} Arena;

static void *take(Arena *a, size_t count)
{
    size_t alignment = _Alignof(Node) > _Alignof(double) ? _Alignof(Node) : _Alignof(double);
    size_t pad = (alignment - ((uintptr_t)a->bytes + a->used) % alignment) % alignment;
    if (pad > a->size - a->used || count > a->size - a->used - pad) return NULL;
    void *result = a->bytes + a->used + pad;
    a->used += pad + count;
    return result;
}

static Sf2AnimResult copy(Arena *a, Sf2ItemText input, Sf2ItemText *out)
{
    if (input.length == SIZE_MAX) return SF2_ANIM_RANGE;
    char *p = take(a, input.length + 1);
    if (!p) return SF2_ANIM_RANGE;
    if (input.length) memcpy(p, input.data, input.length);
    p[input.length] = 0;
    *out = (Sf2ItemText){p, input.length};
    return SF2_ANIM_OK;
}

static int equal(Sf2ItemText a, const char *b)
{
    size_t n = strlen(b);
    return a.length == n && (!n || !memcmp(a.data, b, n));
}

Sf2AnimResult sf2_perk_string_bound_resolve(void *context,const Sf2PerkStringQuery *q,
    char *buffer,size_t capacity,size_t *length)
{
    if (!context || !q || !buffer || !length || (!q->name.data && q->name.length))
        return SF2_ANIM_ARGUMENT;
    const Sf2PerkStringBindings *b=context;
    Sf2PerkStringResolver callback;
    void *target;
    if (q->kind == 2) {
        int external=q->name.length > 1 && q->name.data[1] == '$';
        callback=external ? b->external : b->ordinary;
        target=external ? b->external_context : b->ordinary_context;
    } else {
        callback=b->query; target=b->query_context;
    }
    return callback ? callback(target,q,buffer,capacity,length) : SF2_ANIM_END;
}

Sf2AnimResult sf2_perk_format_number(const double *value, int32_t precision,
    char *output, size_t capacity, size_t *length)
{
    if (!value || !output || !length) return SF2_ANIM_ARGUMENT;
    if (precision < -1 || precision > 16) return SF2_ANIM_UNSUPPORTED;
    /* Largest finite binary64 in fixed-16 is 327 bytes including sign/NUL. */
    char text[352];
    int n = precision < 0 ? snprintf(text, sizeof text, "%.6g", *value) :
        snprintf(text, sizeof text, "%.*f", (int)precision, *value);
    if (n < 0 || (size_t)n >= sizeof text || (size_t)n >= capacity) return SF2_ANIM_RANGE;
    memcpy(output, text, (size_t)n + 1);
    *length = (size_t)n;
    return SF2_ANIM_OK;
}

/* Delimiters of 4a20fb90 plus comma. In particular % < > ! : and square
 * brackets are NOT delimiters. Quotes have no special lexical state here. */
static int delimiter(char c)
{
    return strchr("+-*= ^()|/&#?,", c) != NULL;
}

static Sf2AnimResult parse(Arena *a, Node *node, uint32_t depth)
{
    if (depth > a->max_depth) return SF2_ANIM_RANGE;
    size_t n = node->body.length;
    const char *s = node->body.data;
    Node **tail = &node->children;
    for (size_t i = 0; i < n;) {
        size_t begin = i;
        uint32_t kind = s[i] == '?' ? 1U : s[i] == '_' ? 2U : delimiter(s[i]) ? 3U : 0U;
        if (kind == 1) {
            uint32_t brackets = 0, seen = 0;
            ++i;
            for (; i < n; ++i) {
                if (s[i] == '[') { ++brackets; seen = 1; }
                else if (s[i] == ']') {
                    if (!brackets) return SF2_ANIM_FORMAT;
                    --brackets;
                } else if (seen && !brackets && delimiter(s[i])) break;
            }
            if (!seen || brackets) return SF2_ANIM_FORMAT;
        } else if (kind == 3) {
            do { ++i; } while (i < n && delimiter(s[i]) && s[i] != '?');
        } else {
            do { ++i; } while (i < n && !delimiter(s[i]));
        }
        Node *child = take(a, sizeof *child);
        if (!child) return SF2_ANIM_RANGE;
        memset(child, 0, sizeof *child);
        child->kind = kind;
        child->source = (Sf2ItemText){s + begin, i - begin};
        *tail = child;
        tail = &child->next;
        if (kind == 1) {
            size_t open = begin + 1, close = i, dot = i;
            while (open < i && s[open] != '[') ++open;
            while (close > open && s[close - 1] != ']') --close;
            if (open == i || close <= open) return SF2_ANIM_FORMAT;
            for (size_t p = close; p < i; ++p) if (s[p] == '.') dot = p;
            child->name = (Sf2ItemText){s + begin + 1, open - begin - 1};
            child->body = (Sf2ItemText){s + open + 1, close - open - 2};
            child->property = dot == i ? (Sf2ItemText){"", 0} :
                (Sf2ItemText){s + dot + 1, i - dot - 1};
            Sf2AnimResult status = parse(a, child, depth + 1);
            if (status) return status;
        }
    }
    return SF2_ANIM_OK;
}

static uint32_t op(char c)
{
    switch (c) {
    case '+': return SF2_NUM_ADD; case '-': return SF2_NUM_SUB;
    case '*': return SF2_NUM_MUL; case '/': return SF2_NUM_DIV;
    case '%': return SF2_NUM_MOD; case '^': return SF2_NUM_POW;
    case '|': return SF2_NUM_OR; default: return 0;
    }
}

static uint32_t precedence(uint32_t operation)
{
    if (operation >= SF2_NUM_SIN) return 4;
    if (operation >= SF2_NUM_POW) return 3;
    if (operation >= SF2_NUM_MUL) return 2;
    return 1;
}

/* Runtime compiler, preserving the original non-flushing comma and unary
 * zero insertion. FORMAT means textual fallback, never unknown-name -> zero. */
static Sf2AnimResult numeric(Arena *a, Sf2ItemText text, double *out)
{
    size_t mark = a->used;
    if (text.length > UINT32_MAX / 2U || text.length > (SIZE_MAX - 1) / 2)
        return SF2_ANIM_RANGE;
    size_t limit = text.length * 2 + 1;
    if (limit > SIZE_MAX / sizeof(Sf2NumericInstruction)) return SF2_ANIM_RANGE;
    char *s = take(a, limit);
    Sf2NumericInstruction *code = take(a, limit * sizeof *code);
    uint32_t *operators = take(a, limit * sizeof *operators);
    double *stack = take(a, limit * sizeof *stack);
    if (!s || !code || !operators || !stack) { a->used = mark; return SF2_ANIM_RANGE; }
    size_t n = 0;
    for (size_t i = 0; i < text.length; ++i) {
        char c = text.data[i];
        if ((c == '-' || c == '+') && (!i || text.data[i - 1] == '(')) s[n++] = '0';
        s[n++] = c;
    }
    s[n] = 0;
    uint32_t count = 0;
    size_t top = 0;
    int operand = 1;
    Sf2AnimResult status = SF2_ANIM_FORMAT;
    for (size_t i = 0; i < n;) {
        char c = s[i];
        if (c >= '0' && c <= '9') {
            if (!operand) goto done;
            char *end;
            size_t last = i;
            while (last < n && s[last] >= '0' && s[last] <= '9') ++last;
            if (last < n && s[last] == '.') {
                ++last;
                while (last < n && s[last] >= '0' && s[last] <= '9') ++last;
            }
            char saved = s[last]; s[last] = 0;
            double value = strtod(s + i, &end);
            s[last] = saved;
            if (end != s + last) goto done;
            code[count++] = (Sf2NumericInstruction){SF2_NUM_LITERAL, 0, value};
            i = last; operand = 0;
        } else if (c == '(') {
            if (!operand) goto done;
            operators[top++] = 0; ++i;
        } else if (c == ')') {
            if (operand) goto done;
            while (top && operators[top - 1])
                code[count++] = (Sf2NumericInstruction){operators[--top], 0, 0};
            if (!top) goto done;
            --top;
            if (top && operators[top - 1] >= SF2_NUM_SIN)
                code[count++] = (Sf2NumericInstruction){operators[--top], 0, 0};
            ++i; operand = 0;
        } else if (c == ',') {
            /* The enclosing string layer normally splits these first. */
            if (operand) goto done;
            size_t p = top;
            while (p && operators[p - 1]) --p;
            if (!p) goto done;
            ++i; operand = 1;
        } else if (i + 4 <= n && (!memcmp(s + i, "sin(", 4) || !memcmp(s + i, "max(", 4))) {
            if (!operand) goto done;
            operators[top++] = c == 's' ? SF2_NUM_SIN : SF2_NUM_MAX;
            i += 3;
        } else {
            uint32_t operation = op(c);
            if (!operation || operand) goto done;
            while (top && operators[top - 1] &&
                (precedence(operators[top - 1]) > precedence(operation) ||
                 (precedence(operators[top - 1]) == precedence(operation) && operation != SF2_NUM_POW)))
                code[count++] = (Sf2NumericInstruction){operators[--top], 0, 0};
            operators[top++] = operation; ++i; operand = 1;
        }
    }
    if (operand) goto done;
    while (top) {
        if (!operators[top - 1]) goto done;
        code[count++] = (Sf2NumericInstruction){operators[--top], 0, 0};
    }
    status = sf2_perk_numeric_eval(out, code, count, NULL, 0, stack, limit);
done:
    a->used = mark;
    return status;
}

Sf2AnimResult sf2_perk_numeric_text(Sf2ItemText text, void *scratch, size_t size, double *value)
{
    if ((!text.data && text.length) || !scratch || !value) return SF2_ANIM_ARGUMENT;
    if (text.length && memchr(text.data, 0, text.length)) return SF2_ANIM_UNSUPPORTED;
    Arena a = {scratch, size, 0, 0, 0, NULL, NULL};
    double v;
    Sf2AnimResult r = numeric(&a, text, &v);
    if (!r) *value = v;
    return r;
}

static Sf2AnimResult number_text(Arena *a, Sf2ItemText input, int wrap, Sf2ItemText *out)
{
    double value;
    Sf2AnimResult status = numeric(a, input, &value);
    if (status == SF2_ANIM_FORMAT || status == SF2_ANIM_UNSUPPORTED) { *out = input; return SF2_ANIM_OK; }
    if (status) return status;
    char text[64]; size_t n;
    status = sf2_perk_format_number(&value, -1, text + 1, sizeof text - 2, &n);
    if (status) return status;
    if (wrap && value < 0.0) {
        text[0] = '('; text[n + 1] = ')'; text[n + 2] = 0;
        return copy(a, (Sf2ItemText){text, n + 2}, out);
    }
    return copy(a, (Sf2ItemText){text + 1, n}, out);
}

static Sf2AnimResult replace(Arena *a, Sf2ItemText input, Sf2ItemText from,
    Sf2ItemText to, Sf2ItemText *out)
{
    size_t pos = 0;
    while (pos <= input.length && (from.length > input.length - pos ||
           memcmp(input.data + pos, from.data, from.length))) ++pos;
    if (pos > input.length) return SF2_ANIM_FORMAT;
    size_t remainder = input.length - from.length;
    if (to.length >= SIZE_MAX - remainder) return SF2_ANIM_RANGE;
    size_t n = remainder + to.length;
    char *p = take(a, n + 1);
    if (!p) return SF2_ANIM_RANGE;
    if (pos) memcpy(p, input.data, pos);
    if (to.length) memcpy(p + pos, to.data, to.length);
    size_t rest = input.length - pos - from.length;
    if (rest) memcpy(p + pos + to.length, input.data + pos + from.length, rest);
    p[n] = 0;
    *out = (Sf2ItemText){p, n};
    return SF2_ANIM_OK;
}

static Sf2AnimResult rounded(Arena *a, Sf2ItemText input, Sf2ItemText *out,
    Sf2ItemText **arguments, uint32_t *argument_count)
{
    size_t parts = 1;
    for (size_t i = 0; i < input.length; ++i) if (input.data[i] == ',') ++parts;
    if (parts > UINT32_MAX || parts > SIZE_MAX / sizeof(Sf2ItemText)) return SF2_ANIM_RANGE;
    Sf2ItemText *args = take(a, parts * sizeof *args);
    Sf2ItemText *values = take(a, parts * sizeof *values);
    if (!args || !values) return SF2_ANIM_RANGE;
    uint32_t count = 0;
    size_t length = 0;
    int single_textual = 0;
    for (size_t i = 0; i < input.length;) {
        if (input.data[i] == ',') { ++i; continue; }
        size_t begin = i;
        while (i < input.length && input.data[i] != ',') ++i;
        Sf2ItemText part = {input.data + begin, i - begin};
        Sf2AnimResult status = number_text(a, part, 0, args + count);
        if (status) return status;
        status = number_text(a, part, 1, values + count);
        if (status) return status;
        single_textual = values[count].data == part.data;
        if (values[count].length > SIZE_MAX - length - (count != 0)) return SF2_ANIM_RANGE;
        length += values[count].length + (count != 0);
        ++count;
    }
    if (length == SIZE_MAX) return SF2_ANIM_RANGE;
    char *p = take(a, length + 1);
    if (!p) return SF2_ANIM_RANGE;
    size_t used = 0;
    for (uint32_t i = 0; i < count; ++i) {
        if (i) p[used++] = ',';
        if (values[i].length) memcpy(p + used, values[i].data, values[i].length);
        used += values[i].length;
    }
    p[used] = 0;
    *out = (Sf2ItemText){p, used};
    /* With fewer than two nonempty comma fields 4a20aa8c tries the whole
     * input, preserving its commas on textual fallback (A, / ,A / ,,,).
     * Numeric singletons such as ,1, still evaluate to 1. */
    if (!count || (count == 1 && single_textual)) *out = input;
    *arguments = args; *argument_count = count;
    /* 4a20b05c leaves its final delimiter run as an argument. Its separate
     * 4a20aa8c result split discards empty comma fields. */
    size_t trailing = input.length;
    while (trailing && input.data[trailing - 1] == ',') --trailing;
    if (trailing < input.length) {
        args[count] = (Sf2ItemText){input.data + trailing, input.length - trailing};
        *argument_count = count + 1;
    }
    return SF2_ANIM_OK;
}

static Sf2AnimResult resolve(Arena *a, const Sf2PerkStringQuery *query, Sf2ItemText *value)
{
    *value = query->value;
    if (!a->resolver) return SF2_ANIM_OK;
    size_t mark = a->used;
    char *buffer = take(a, a->query_capacity);
    if (!buffer) return SF2_ANIM_RANGE;
    size_t n = 0;
    Sf2AnimResult status = a->resolver(a->context, query, buffer, a->query_capacity, &n);
    if (status == SF2_ANIM_END) { a->used = mark; return SF2_ANIM_OK; }
    if (status) return status;
    if (n >= a->query_capacity || memchr(buffer, 0, n)) return SF2_ANIM_RANGE;
    buffer[n] = 0;
    a->used = (size_t)((unsigned char *)buffer - a->bytes) + n + 1;
    *value = (Sf2ItemText){buffer, n};
    return SF2_ANIM_OK;
}

static Sf2AnimResult evaluate(Arena *a, Node *node)
{
    Sf2ItemText text = node->body;
    for (Node *p = node->children; p; p = p->next) {
        Sf2AnimResult status;
        if (p->kind == 1) {
            status = evaluate(a, p);
            if (status) return status;
        } else if (p->kind == 2) {
            Sf2ItemText previous = p->variable_storage ? p->value : (Sf2ItemText){"", 0};
            Sf2PerkStringQuery query = {2, p->source, {"", 0}, NULL, 0, previous};
            Sf2ItemText value;
            status = resolve(a, &query, &value);
            if (status) return status;
            if (p->variable_storage) {
                if (value.length >= a->query_capacity) return SF2_ANIM_RANGE;
                if (value.length) memmove(p->variable_storage, value.data, value.length);
                p->variable_storage[value.length] = 0;
                p->value = (Sf2ItemText){p->variable_storage, value.length};
            } else p->value = value;
        } else p->value = p->source;
        status = replace(a, text, p->source, p->value, &text);
        if (status) return status;
    }
    Sf2ItemText *args; uint32_t count;
    Sf2AnimResult status = rounded(a, text, &node->value, &args, &count);
    if (status) return status;
    Sf2PerkStringQuery query = {1, node->name, node->property, args, count, node->value};
    return resolve(a, &query, &node->value);
}

static Sf2AnimResult build(Arena *a, Sf2ItemText input, Node *root)
{
    char *normalized = take(a, input.length + 1);
    if (!normalized) return SF2_ANIM_RANGE;
    size_t n = 0;
    for (size_t i = 0; i < input.length; ++i) {
        unsigned char c = (unsigned char)input.data[i];
        if (!c || c >= 128 || c == '\\') return SF2_ANIM_UNSUPPORTED;
        if (c != ' ' && !(c >= '\t' && c <= '\r')) normalized[n++] = (char)c;
    }
    normalized[n] = 0;
    memset(root, 0, sizeof *root);
    root->kind = 1; root->name = (Sf2ItemText){"Root", 4};
    root->property = (Sf2ItemText){"", 0}; root->body = (Sf2ItemText){normalized, n};
    return parse(a, root, 1);
}

static Sf2AnimResult run(Arena *a, Node *root, char *output, size_t capacity, size_t *length)
{
    Sf2AnimResult status = evaluate(a, root);
    if (status) return status;
    Sf2ItemText result, *args; uint32_t count;
    status = rounded(a, root->value, &result, &args, &count);
    if (status) return status;
    if (result.length >= capacity) return SF2_ANIM_RANGE;
    if (result.length) memcpy(output, result.data, result.length);
    output[result.length] = 0; *length = result.length;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_string_eval(Sf2ItemText input,
    Sf2PerkStringResolver resolver, void *context,
    const Sf2PerkStringWorkspace *w, char *output, size_t capacity, size_t *length)
{
    if ((!input.data && input.length) || !w || !w->scratch || !output || !length)
        return SF2_ANIM_ARGUMENT;
    if (!w->max_depth || w->max_depth > 64 || !w->query_capacity || input.length == SIZE_MAX)
        return SF2_ANIM_RANGE;
    Arena a = {w->scratch, w->scratch_size, 0, w->query_capacity, w->max_depth, resolver, context};
    Node root;
    Sf2AnimResult status = build(&a, input, &root);
    if (status) return status;
    return run(&a, &root, output, capacity, length);
}

static Sf2AnimResult retain(Arena *a, Node *node)
{
    for (Node *p = node->children; p; p = p->next) {
        if (p->kind == 2) {
            p->variable_storage = take(a, a->query_capacity);
            if (!p->variable_storage) return SF2_ANIM_RANGE;
            p->variable_storage[0] = 0;
            p->value = (Sf2ItemText){p->variable_storage, 0};
        }
        Sf2AnimResult status = retain(a, p);
        if (status) return status;
    }
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_string_compile(Sf2PerkStringProgram *program, Sf2ItemText input,
    const Sf2PerkStringWorkspace *w)
{
    if (!program || (!input.data && input.length) || !w || !w->scratch) return SF2_ANIM_ARGUMENT;
    if (!w->max_depth || w->max_depth > 64 || !w->query_capacity || input.length == SIZE_MAX)
        return SF2_ANIM_RANGE;
    Arena a = {w->scratch, w->scratch_size, 0, w->query_capacity, w->max_depth, NULL, NULL};
    Node *root = take(&a, sizeof *root);
    if (!root) return SF2_ANIM_RANGE;
    Sf2AnimResult status = build(&a, input, root);
    if (status) return status;
    status = retain(&a, root);
    if (status) return status;
    *program = (Sf2PerkStringProgram){root, w->query_capacity, w->max_depth};
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_perk_string_init(Sf2PerkStringProgram *program,
    const Sf2PerkStringWorkspace *storage)
{
    Sf2AnimResult status = sf2_perk_string_compile(program,(Sf2ItemText){"",0},storage);
    if (status == SF2_ANIM_OK) ((Node *)program->root)->name = (Sf2ItemText){"",0};
    return status;
}

Sf2AnimResult sf2_perk_string_run(Sf2PerkStringProgram *program,
    Sf2PerkStringResolver resolver, void *context, const Sf2PerkStringWorkspace *w,
    char *output, size_t capacity, size_t *length)
{
    if (!program || !program->root || !w || !w->scratch || !output || !length) return SF2_ANIM_ARGUMENT;
    if (w->query_capacity != program->query_capacity || w->max_depth != program->max_depth)
        return SF2_ANIM_RANGE;
    Arena a = {w->scratch, w->scratch_size, 0, w->query_capacity, w->max_depth, resolver, context};
    return run(&a, program->root, output, capacity, length);
}

void sf2_perk_string_release(Sf2PerkStringProgram *program)
{
    if (program) memset(program, 0, sizeof *program);
}

Sf2AnimResult sf2_perk_string_numbers(void *context,
    const Sf2PerkStringQuery *query, char *output, size_t capacity, size_t *length)
{
    if (!context || !query || !output || !length) return SF2_ANIM_ARGUMENT;
    if (query->kind != 1) return SF2_ANIM_END;
    const Sf2PerkStringNumbers *s = context;
    double value;
    int32_t precision;
    if (equal(query->name, "Aspect")) {
        if (!s->aspect_defined || !query->argument_count) return SF2_ANIM_END;
        /* Arguments are NUL-terminated by rounded(), except fallback spans.
         * Bound the temporary so strtod never reads past a borrowed span. */
        Sf2ItemText arg = query->arguments[0];
        if (arg.length >= 352) return SF2_ANIM_RANGE;
        char text[352];
        if (arg.length) memcpy(text, arg.data, arg.length);
        text[arg.length] = 0;
        float x = (float)strtod(text, NULL);
        uint32_t input, bits;
        memcpy(&input, &x, 4);
        Sf2AnimResult status = sf2_perk_aspect_number(&bits, &input, s->aspect_settings);
        if (status) return status;
        memcpy(&x, &bits, 4); value = (double)x; precision = 7;
    } else if (equal(query->name, "PlayerParameter")) {
        static const char *const names[] = {"Health", "Pain", "Shock", "Disarm", "StyleGain", "Combo",
            "MagicBullet", "MagicCharge", "DamageConverter", "DefaultPerksAspect", "isPlayer", "RaidChargeBullet"};
        uint32_t property = 0;
        for (uint32_t i = 0; i < sizeof names / sizeof names[0]; ++i)
            if (equal(query->property, names[i])) property = i + 1;
        Sf2PerkQueryNumber number;
        Sf2AnimResult status = sf2_perk_player_number(&number, s->actors, s->actor_count, s->me,
            (uint32_t)equal(query->value, "Enemy"), property);
        if (status) return status;
        if (number.kind == 2) {
            float x; memcpy(&x, &number.bits, 4); value = (double)x;
            precision = (int32_t)number.precision;
        } else {
            int32_t signed_bits; memcpy(&signed_bits, &number.bits, 4);
            value = number.kind == 1 ? (double)signed_bits : (double)number.bits;
            precision = 0;
        }
    } else return SF2_ANIM_END;
    return sf2_perk_format_number(&value, precision, output, capacity, length);
}
