#include "sf2/data_tree.h"

#include <stdlib.h>
#include <string.h>

_Static_assert(sizeof(Sf2DataHeader) == SF2_DATA_HEADER, "file header");
_Static_assert(sizeof(Sf2TreeNode) == 20, "tree node");

uint32_t sf2_data_crc32(uint32_t crc, const void *data, size_t size) {
    static const uint32_t table[16] = {
        0x00000000u, 0x1db71064u, 0x3b6e20c8u, 0x26d930acu, 0x76dc4190u, 0x6b6b51f4u, 0x4db26158u, 0x5005713cu,
        0xedb88320u, 0xf00f9344u, 0xd6d6a3e8u, 0xcb61b38cu, 0x9b64c2b0u, 0x86d3d2d4u, 0xa00ae278u, 0xbdbdf21cu};
    const uint8_t *p = data;
    crc = ~crc;
    while (size--) {
        crc ^= *p++;
        crc = (crc >> 4) ^ table[crc & 15u];
        crc = (crc >> 4) ^ table[crc & 15u];
    }
    return ~crc;
}

Sf2DataResult sf2_data_check(const void *data, size_t size, const char type[4], uint32_t version,
                             const uint8_t **payload, uint32_t *bytes) {
    Sf2DataHeader h;
    if (!data || !type || !payload || !bytes) return SF2_DATA_ARGUMENT;
    if (size < sizeof(h)) return SF2_DATA_SIZE;
    memcpy(&h, data, sizeof(h));
    if (memcmp(h.magic, "SF2D", 4)) return SF2_DATA_FOREIGN;
    if (memcmp(h.type, type, 4)) return SF2_DATA_TYPE;
    if (h.version != version) return SF2_DATA_VERSION;
    if (h.bytes != size - sizeof(h)) return SF2_DATA_SIZE;
    const uint8_t *body = (const uint8_t *)data + sizeof(h);
    if (sf2_data_crc32(0, body, h.bytes) != h.crc32) return SF2_DATA_DAMAGED;
    *payload = body;
    *bytes = h.bytes;
    return SF2_DATA_OK;
}

Sf2DataResult sf2_tree_open(Sf2Tree *tree, const void *payload, uint32_t bytes) {
    uint32_t head[3];
    if (!tree || !payload || ((uintptr_t)payload & 3u)) return SF2_DATA_ARGUMENT;
    if (bytes < sizeof(head)) return SF2_DATA_SIZE;
    memcpy(head, payload, sizeof(head));
    const uint64_t need = sizeof(head) + ((uint64_t)head[0] + 1u) * sizeof(Sf2TreeNode) + (uint64_t)head[1] * sizeof(Sf2TreeAttribute) + head[2];
    if (!head[0] || !head[2] || need != bytes) return SF2_DATA_SIZE;
    Sf2Tree t;
    const uint8_t *at = (const uint8_t *)payload + sizeof(head);
    t.count = head[0];
    t.attribute_count = head[1];
    t.string_bytes = head[2];
    t.nodes = (const Sf2TreeNode *)(const void *)at;
    at += ((size_t)t.count + 1u) * sizeof(Sf2TreeNode);
    t.attributes = (const Sf2TreeAttribute *)(const void *)at;
    at += (size_t)t.attribute_count * sizeof(Sf2TreeAttribute);
    t.strings = (const char *)at;
    if (t.strings[t.string_bytes - 1u]) return SF2_DATA_DAMAGED;
    if (t.nodes[0].end != t.count || t.nodes[0].attribute || t.nodes[t.count].attribute != t.attribute_count) return SF2_DATA_DAMAGED;
    for (uint32_t i = 0; i < t.count; ++i) {
        const Sf2TreeNode *n = &t.nodes[i];
        if (n->tag >= t.string_bytes || n->text >= t.string_bytes || n->attribute > t.nodes[i + 1u].attribute || n->end <= i || n->end > t.count)
            return SF2_DATA_DAMAGED;
        if (i ? n->parent >= i || n->end > t.nodes[n->parent].end : n->parent != SF2_TREE_NONE) return SF2_DATA_DAMAGED;
    }
    for (uint32_t i = 0; i < t.attribute_count; ++i)
        if (t.attributes[i].name >= t.string_bytes || t.attributes[i].value >= t.string_bytes) return SF2_DATA_DAMAGED;
    *tree = t;
    return SF2_DATA_OK;
}

const char *sf2_tree_tag(const Sf2Tree *t, uint32_t n) { return n < t->count ? t->strings + t->nodes[n].tag : ""; }
const char *sf2_tree_text(const Sf2Tree *t, uint32_t n) { return n < t->count ? t->strings + t->nodes[n].text : ""; }

uint32_t sf2_tree_parent(const Sf2Tree *t, uint32_t n) { return n < t->count ? t->nodes[n].parent : SF2_TREE_NONE; }

static uint32_t fitting(const Sf2Tree *t, uint32_t n, uint32_t end, const char *tag) {
    while (n < end) {
        if (!tag || !strcmp(sf2_tree_tag(t, n), tag)) return n;
        n = t->nodes[n].end;
    }
    return SF2_TREE_NONE;
}

uint32_t sf2_tree_child(const Sf2Tree *t, uint32_t n, const char *tag) {
    return n < t->count ? fitting(t, n + 1u, t->nodes[n].end, tag) : SF2_TREE_NONE;
}

uint32_t sf2_tree_next(const Sf2Tree *t, uint32_t n, const char *tag) {
    if (n >= t->count || !n) return SF2_TREE_NONE;
    return fitting(t, t->nodes[n].end, t->nodes[t->nodes[n].parent].end, tag);
}

const char *sf2_tree_attribute(const Sf2Tree *t, uint32_t n, const char *name) {
    if (n >= t->count) return NULL;
    for (uint32_t i = t->nodes[n].attribute; i < t->nodes[n + 1u].attribute; ++i)
        if (!strcmp(t->strings + t->attributes[i].name, name)) return t->strings + t->attributes[i].value;
    return NULL;
}

const char *sf2_tree_attribute_or(const Sf2Tree *t, uint32_t n, const char *name, const char *otherwise) {
    const char *v = sf2_tree_attribute(t, n, name);
    return v ? v : otherwise;
}

int32_t sf2_tree_integer(const Sf2Tree *t, uint32_t n, const char *name, int32_t otherwise) {
    const char *v = sf2_tree_attribute(t, n, name);
    return v && *v ? (int32_t)strtol(v, NULL, 10) : otherwise;
}

int64_t sf2_tree_long(const Sf2Tree *t, uint32_t n, const char *name, int64_t otherwise) {
    const char *v = sf2_tree_attribute(t, n, name);
    return v && *v ? (int64_t)strtoll(v, NULL, 10) : otherwise;
}

uint32_t sf2_tree_find(const Sf2Tree *t, uint32_t n, const char *tag, const char *name, const char *value) {
    for (uint32_t c = sf2_tree_child(t, n, tag); c != SF2_TREE_NONE; c = fitting(t, t->nodes[c].end, t->nodes[n].end, tag)) {
        const char *v = sf2_tree_attribute(t, c, name);
        if (v && !strcmp(v, value)) return c;
    }
    return SF2_TREE_NONE;
}

Sf2DataResult sf2_words_open(Sf2Words *words, const void *payload, uint32_t bytes) {
    uint32_t head[2];
    if (!words || !payload || ((uintptr_t)payload & 3u)) return SF2_DATA_ARGUMENT;
    if (bytes < sizeof(head)) return SF2_DATA_SIZE;
    memcpy(head, payload, sizeof(head));
    if (!head[1] || sizeof(head) + (uint64_t)head[0] * 8u + head[1] != bytes) return SF2_DATA_SIZE;
    const Sf2Words w = {(const uint32_t *)payload + 2, (const char *)((const uint32_t *)payload + 2 + 2u * head[0]), head[0]};
    if (w.strings[head[1] - 1u]) return SF2_DATA_DAMAGED;
    for (uint32_t i = 0; i < w.count; ++i) {
        if (w.pairs[2u * i] >= head[1] || w.pairs[2u * i + 1u] >= head[1]) return SF2_DATA_DAMAGED;
        if (i && strcmp(w.strings + w.pairs[2u * i - 2u], w.strings + w.pairs[2u * i]) >= 0) return SF2_DATA_DAMAGED;
    }
    *words = w;
    return SF2_DATA_OK;
}

const char *sf2_words_find(const Sf2Words *w, const char *key) {
    uint32_t low = 0, high = w->count;
    while (low < high) {
        const uint32_t middle = (low + high) / 2u;
        const int order = strcmp(w->strings + w->pairs[2u * middle], key);
        if (!order) return w->strings + w->pairs[2u * middle + 1u];
        if (order < 0) low = middle + 1u;
        else high = middle;
    }
    return NULL;
}
