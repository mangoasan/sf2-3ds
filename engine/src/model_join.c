#include "sf2/model_join.h"

#include <string.h>

enum { HEAD = 120, NODE = 16, EDGE = 16, LINK = 2, CAPSULE = 8, TRIANGLE = 5 };         /* records in words of 4 bytes */
#define NONE 0xffffffffu

static int words_in(const uint32_t *record, uint32_t records, uint32_t stride, const uint8_t *at, uint32_t count, uint32_t limit)
{
    for (uint32_t i = 0; i < records; ++i, record += stride)
        for (uint32_t k = 0; k < count; ++k)
            if (record[at[k]] >= limit) return 0;
    return 1;
}

Sf2DataResult sf2_model_part_open(Sf2ModelPart *part, const void *payload, uint32_t bytes)
{
    static const uint8_t first[] = {0}, edge[] = {0, 2, 3, 12, 14}, capsule[] = {0, 2}, triangle[] = {0, 2, 3, 4};
    const uint32_t *head = (const uint32_t *)payload;
    if (!part || !payload) return SF2_DATA_ARGUMENT;
    memset(part, 0, sizeof(*part));
    if (bytes < 32u) return SF2_DATA_SIZE;
    for (unsigned i = 0; i < 7u; ++i) if (head[i] > bytes) return SF2_DATA_DAMAGED;
    Sf2ModelPart p;
    p.word_count = head[0]; p.node_count = head[1]; p.edge_count = head[2]; p.link_count = head[3];
    p.capsule_count = head[4]; p.triangle_count = head[5]; p.string_bytes = head[6];
    const uint64_t need = 32u + 4u * ((uint64_t)p.word_count * 2u + (uint64_t)p.node_count * NODE + (uint64_t)p.edge_count * EDGE + (uint64_t)p.link_count * LINK +
        (uint64_t)p.capsule_count * CAPSULE + (uint64_t)p.triangle_count * TRIANGLE) + p.string_bytes;
    if (need != bytes) return SF2_DATA_SIZE;
    p.words = head + 8;
    p.nodes = p.words + p.word_count * 2u;
    p.edges = p.nodes + p.node_count * NODE;
    p.links = p.edges + p.edge_count * EDGE;
    p.capsules = p.links + p.link_count * LINK;
    p.triangles = p.capsules + p.capsule_count * CAPSULE;
    p.strings = (const char *)(p.triangles + p.triangle_count * TRIANGLE);
    uint32_t end = 0u;                                          /* the words lie one after another: the result needs no more room for them */
    for (uint32_t i = 0; i < p.word_count; ++i) {
        if (p.words[i * 2u] != end || p.words[i * 2u + 1u] > p.string_bytes - end) return SF2_DATA_DAMAGED;
        end += p.words[i * 2u + 1u];
    }
    if (end != p.string_bytes) return SF2_DATA_DAMAGED;
    for (uint32_t i = 0; i < p.node_count; ++i) {
        const uint32_t *n = p.nodes + i * NODE;
        if (n[2] > 2u || n[3] > p.link_count || n[4] > p.link_count - n[3]) return SF2_DATA_DAMAGED;
    }
    if (!words_in(p.nodes, p.node_count, NODE, first, 1u, p.word_count) || !words_in(p.edges, p.edge_count, EDGE, edge, 5u, p.word_count) ||
        !words_in(p.links, p.link_count, LINK, first, 1u, p.word_count) || !words_in(p.capsules, p.capsule_count, CAPSULE, capsule, 2u, p.word_count) ||
        !words_in(p.triangles, p.triangle_count, TRIANGLE, triangle, 4u, p.word_count)) return SF2_DATA_DAMAGED;
    *part = p;
    return SF2_DATA_OK;
}

/* A name of the result: where it is in the strings, the first node and the first edge that have it, the next one of its bucket. */
typedef struct { uint32_t offset, length, node, edge, next; } Name;
enum { BUCKETS = 256, NAME = sizeof(Name) / 4u };

typedef struct {
    Name *names;
    uint32_t *buckets, *map;            /* map: word of this part -> name, or NONE */
    char *strings;
    uint32_t count, bytes;
} Names;

static uint32_t find(Names *t, const Sf2ModelPart *p, uint32_t word, int add)
{
    if (t->map[word] != NONE) return t->map[word];
    const char *s = p->strings + p->words[word * 2u];
    const uint32_t length = p->words[word * 2u + 1u];
    uint32_t h = length;
    for (uint32_t i = 0; i < length; ++i) h = h * 33u + (uint8_t)s[i];
    uint32_t *bucket = t->buckets + (h ^ h >> 8) % BUCKETS;
    uint32_t n = *bucket;
    while (n != NONE && (t->names[n].length != length || memcmp(t->strings + t->names[n].offset, s, length))) n = t->names[n].next;
    if (n == NONE) {
        if (!add) return NONE;
        n = t->count++;
        t->names[n] = (Name){t->bytes, length, NONE, NONE, *bucket};
        memcpy(t->strings + t->bytes, s, length);
        t->bytes += length;
        *bucket = n;
    }
    return t->map[word] = n;
}

static void name(Names *t, const Sf2ModelPart *p, uint32_t word, uint32_t *out)
{
    const Name *n = t->names + find(t, p, word, 1);
    out[0] = n->offset;
    out[1] = n->length;
}

static uint32_t node_of(Names *t, const Sf2ModelPart *p, uint32_t word)
{
    const uint32_t n = find(t, p, word, 0);
    return n == NONE ? NONE : t->names[n].node;
}

typedef struct { uint32_t words, most, nodes, edges, links, capsules, triangles, strings; } Sum;

static Sum sum(const Sf2ModelPart *parts, uint32_t count)
{
    Sum s = {0};
    for (uint32_t i = 0; i < count; ++i) {
        const Sf2ModelPart *p = parts + i;
        s.words += p->word_count; s.nodes += p->node_count; s.edges += p->edge_count; s.links += p->link_count;
        s.capsules += p->capsule_count; s.triangles += p->triangle_count; s.strings += p->string_bytes;
        if (p->word_count > s.most) s.most = p->word_count;
    }
    return s;
}

void sf2_model_join_size(const Sf2ModelPart *parts, uint32_t count, size_t *bytes, size_t *scratch)
{
    const Sum s = sum(parts, count);
    *bytes = HEAD + 4u * ((size_t)s.nodes * NODE + (size_t)s.edges * EDGE + (size_t)s.links * LINK + (size_t)s.capsules * CAPSULE + (size_t)s.triangles * TRIANGLE) + s.strings;
    *scratch = (size_t)s.words * NAME + BUCKETS + s.most;
}

Sf2DataResult sf2_model_join(const Sf2ModelPart *parts, uint32_t count, void *out, size_t bytes, uint32_t *scratch, size_t scratch_count, size_t *size)
{
    size_t need = 0, more = 0;
    if (!parts || !out || !scratch || !size) return SF2_DATA_ARGUMENT;
    *size = 0;
    sf2_model_join_size(parts, count, &need, &more);
    if (bytes < need || scratch_count < more) return SF2_DATA_SIZE;
    const Sum most = sum(parts, count);
    uint32_t *const head = (uint32_t *)out, *const nodes = head + HEAD / 4, *const edges = nodes + most.nodes * NODE, *const links = edges + most.edges * EDGE,
        *const capsules = links + most.links * LINK, *const triangles = capsules + most.capsules * CAPSULE;
    Names t = {(Name *)(void *)scratch, scratch + most.words * NAME, scratch + most.words * NAME + BUCKETS, (char *)(triangles + most.triangles * TRIANGLE), 0u, 0u};
    Sum n = {0};
    uint32_t skeleton = 0u, com_first = 0u, com_count = 0u, primary = NONE;
    for (uint32_t i = 0; i < BUCKETS; ++i) t.buckets[i] = NONE;
    for (uint32_t i = 0; i < count; ++i) {
        const Sf2ModelPart *p = parts + i;
        for (uint32_t k = 0; k < p->word_count; ++k) t.map[k] = NONE;
        /* all nodes of a file have their names before the first link is looked up */
        for (uint32_t k = 0; k < p->node_count; ++k) {
            uint32_t *r = nodes + (n.nodes + k) * NODE;
            memcpy(r, p->nodes + k * NODE, NODE * 4u);
            const uint32_t word = r[0], own = find(&t, p, word, 1);
            if (t.names[own].node != NONE) return SF2_DATA_DAMAGED;
            t.names[own].node = n.nodes + k;
            name(&t, p, word, r);
            if (r[1] == 6u && !memcmp(t.strings + r[0], "NPivot", 6u)) primary = n.nodes + k;
        }
        for (uint32_t k = 0; k < p->node_count; ++k) {
            uint32_t *r = nodes + (n.nodes + k) * NODE;
            const uint32_t *from = p->links + r[3] * LINK;
            r[3] = n.links;
            if (r[2] == 1u) {                                   /* CenterOfMass */
                if (!com_count) com_first = n.links;
                else if (com_first + com_count != n.links) return SF2_DATA_DAMAGED;
                com_count += r[4];
            }
            if (r[4] > most.links - n.links) return SF2_DATA_DAMAGED;
            for (uint32_t l = 0; l < r[4]; ++l, from += LINK, ++n.links) {
                links[n.links * LINK] = node_of(&t, p, from[0]);
                links[n.links * LINK + 1u] = from[1];
                if (links[n.links * LINK] == NONE) return SF2_DATA_DAMAGED;
            }
        }
        n.nodes += p->node_count;
        if (!skeleton) skeleton = n.nodes;
        for (uint32_t k = 0; k < p->edge_count; ++k, ++n.edges) {
            uint32_t *r = edges + n.edges * EDGE;
            memcpy(r, p->edges + k * EDGE, EDGE * 4u);
            const uint32_t own = find(&t, p, r[0], 1);
            if (t.names[own].edge == NONE) t.names[own].edge = n.edges;
            name(&t, p, r[0], r);
            r[2] = node_of(&t, p, r[2]);
            r[3] = node_of(&t, p, r[3]);
            for (uint32_t e = 2u; e < 4u; ++e) {                /* SF2_SCENE_OUTSIDE: the node of a parent */
                if (r[e] != NONE) continue;
                uint32_t text[2];
                name(&t, p, p->edges[k * EDGE + e], text);
                if (text[1] > 0x7fu || text[0] > 0xffffffu) return SF2_DATA_DAMAGED;
                r[e] = 0x80000000u | text[1] << 24 | text[0];
            }
            name(&t, p, r[12], r + 12);
            name(&t, p, r[14], r + 14);
        }
        for (uint32_t k = 0; k < p->capsule_count; ++k) {       /* one without its edge is left out, as in 0x4a48e0dc */
            uint32_t *r = capsules + n.capsules * CAPSULE;
            memcpy(r, p->capsules + k * CAPSULE, CAPSULE * 4u);
            const uint32_t own = find(&t, p, r[2], 0);
            if (own == NONE || t.names[own].edge == NONE) continue;
            name(&t, p, r[0], r);
            r[2] = t.names[own].edge;
            ++n.capsules;
        }
        for (uint32_t k = 0; k < p->triangle_count; ++k) {
            uint32_t *r = triangles + n.triangles * TRIANGLE;
            memcpy(r, p->triangles + k * TRIANGLE, TRIANGLE * 4u);
            for (unsigned e = 2; e < 5u; ++e) r[e] = node_of(&t, p, r[e]);
            if (r[2] == NONE || r[3] == NONE || r[4] == NONE) continue;
            name(&t, p, r[0], r);
            ++n.triangles;
        }
    }
    /* what was left out closes up */
    const uint32_t at_edges = HEAD + n.nodes * NODE * 4u, at_links = at_edges + n.edges * EDGE * 4u, at_capsules = at_links + n.links * LINK * 4u,
        at_triangles = at_capsules + n.capsules * CAPSULE * 4u, at_strings = at_triangles + n.triangles * TRIANGLE * 4u;
    uint8_t *const o = (uint8_t *)out;
    memmove(o + at_edges, edges, n.edges * EDGE * 4u);
    memmove(o + at_links, links, n.links * LINK * 4u);
    memmove(o + at_capsules, capsules, n.capsules * CAPSULE * 4u);
    memmove(o + at_triangles, triangles, n.triangles * TRIANGLE * 4u);
    memmove(o + at_strings, t.strings, t.bytes);
    memset(head, 0, HEAD);
    memcpy(head, "SFM1", 4u);
    const uint32_t counts[17] = {at_strings + t.bytes, n.nodes, n.edges, n.links, n.capsules, n.triangles, skeleton, primary, com_first, com_count,
                                 HEAD, at_edges, at_links, at_capsules, at_triangles, at_strings, t.bytes};
    memcpy(head + 1, counts, sizeof(counts));
    *size = at_strings + t.bytes;
    return SF2_DATA_OK;
}
