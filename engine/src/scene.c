#include "sf2/scene.h"
#include <string.h>

_Static_assert(sizeof(Sf2SceneNode) == 64, "native node layout");
_Static_assert(sizeof(Sf2SceneEdge) == 64, "native edge layout");
_Static_assert(sizeof(Sf2SceneLink) == 8, "native link layout");

static uint32_t u32(const uint8_t *p)
{
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 |
           (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static float f32(const uint8_t *p, uint32_t sign)
{
    uint32_t bits = u32(p) ^ sign;
    float value;
    memcpy(&value, &bits, 4);
    return value;
}

static int text_valid(const Sf2Scene *s, const uint8_t *p)
{
    uint32_t offset = u32(p), length = u32(p + 4);
    return offset <= s->strings_size && length <= s->strings_size - offset;
}

Sf2SceneResult sf2_scene_open(Sf2Scene *out, const void *data, size_t size)
{
    const uint8_t *p = data;
    uint64_t offset = 80;
    if (!out) return SF2_SCENE_ARGUMENT;
    memset(out, 0, sizeof(*out));
    if (!data) return SF2_SCENE_ARGUMENT;
    if (size < 80 || memcmp(p, "SFS1", 4) || u32(p + 4) != size)
        return SF2_SCENE_FORMAT;
    Sf2Scene value = {0};
    value.data = p;
    value.size = size;
    value.node_count = u32(p + 8);
    value.edge_count = u32(p + 12);
    value.link_count = u32(p + 16);
    value.nodes_offset = u32(p + 20);
    value.edges_offset = u32(p + 24);
    value.links_offset = u32(p + 28);
    value.strings_offset = u32(p + 32);
    value.strings_size = u32(p + 36);
    if (value.nodes_offset != offset) return SF2_SCENE_FORMAT;
    offset += (uint64_t)value.node_count * 64;
    if (value.edges_offset != offset) return SF2_SCENE_FORMAT;
    offset += (uint64_t)value.edge_count * 64;
    if (value.links_offset != offset) return SF2_SCENE_FORMAT;
    offset += (uint64_t)value.link_count * 8;
    if (value.strings_offset != offset) return SF2_SCENE_FORMAT;
    offset += value.strings_size;
    if (offset != size) return SF2_SCENE_FORMAT;
    for (uint32_t i = 0; i < value.node_count; ++i) {
        const uint8_t *node = p + value.nodes_offset + (size_t)i * 64;
        uint32_t first = u32(node + 12), count = u32(node + 16);
        if (!text_valid(&value, node) || u32(node + 8) > SF2_MACRO_NODE ||
            first > value.link_count || count > value.link_count - first)
            return SF2_SCENE_FORMAT;
        for (unsigned j = 0; j < 6; ++j)
            if (node[40 + j] > 1) return SF2_SCENE_FORMAT;
    }
    for (uint32_t i = 0; i < value.edge_count; ++i) {
        const uint8_t *edge = p + value.edges_offset + (size_t)i * 64;
        if (!text_valid(&value, edge) || !text_valid(&value, edge + 48) ||
            !text_valid(&value, edge + 56) || u32(edge + 8) >= value.node_count ||
            u32(edge + 12) >= value.node_count || u32(edge + 16) > 1 ||
            (u32(edge + 20) > 1 && u32(edge + 20) != SF2_SCENE_SUBTYPE_UNSET) || u32(edge + 28) > 3)
            return SF2_SCENE_FORMAT;
    }
    for (uint32_t i = 0; i < value.link_count; ++i)
        if (u32(p + value.links_offset + (size_t)i * 8) >= value.node_count)
            return SF2_SCENE_FORMAT;
    *out = value;
    return SF2_SCENE_OK;
}

static Sf2SceneText text_at(const uint8_t *p)
{
    Sf2SceneText result = {u32(p), u32(p + 4)};
    return result;
}

Sf2SceneResult sf2_scene_build(const Sf2Scene *scene,
                             Sf2SceneNode *nodes, size_t node_capacity,
                             Sf2SceneEdge *edges, size_t edge_capacity)
{
    if (!scene || !scene->data || (!nodes && scene->node_count) ||
        (!edges && scene->edge_count)) return SF2_SCENE_ARGUMENT;
    if (node_capacity < scene->node_count || edge_capacity < scene->edge_count)
        return SF2_SCENE_CAPACITY;
    for (uint32_t i = 0; i < scene->node_count; ++i) {
        const uint8_t *p = scene->data + scene->nodes_offset + (size_t)i * 64;
        Sf2SceneNode *node = nodes + i;
        uint32_t kind = u32(p + 8);
        memset(node, 0, sizeof(*node));
        node->name = text_at(p);
        node->position.x = f32(p + 20, kind == SF2_MACRO_NODE ? 0x80000000u : 0);
        node->position.y = f32(p + 24, 0x80000000u);
        node->position.z = f32(p + 28, 0);
        node->previous = node->position;
        node->mass = f32(p + 32, 0);
        node->attenuation = kind == SF2_MACRO_NODE ? 0 : f32(p + 36, 0);
        node->first_link = u32(p + 12);
        node->link_count = u32(p + 16);
        node->source_kind = kind;
        /* 4a48c188, 4a48c418, 4a48c3fc, then 4a49ca24/4a48bde8. */
        node->flags[0] = (uint8_t)(kind != SF2_MACRO_NODE);
        node->flags[1] = p[40]; /* Fixed */
        node->flags[2] = kind == SF2_MACRO_NODE ? 0 : p[45]; /* Cloth */
        node->flags[3] = (uint8_t)(node->flags[0] && node->flags[2]);
        node->flags[4] = node->flags[3];
        node->flags[5] = (uint8_t)(p[40] || !node->flags[0]);
        node->flags[6] = p[41]; /* Visible */
        if (kind != SF2_MACRO_NODE) {
            node->flags[8] = p[42]; /* Shock */
            node->flags[9] = p[43]; /* Collisible */
            node->flags[10] = p[44]; /* Weak; original key at 0x4a80c120 */
        }
    }
    for (uint32_t i = 0; i < scene->edge_count; ++i) {
        const uint8_t *p = scene->data + scene->edges_offset + (size_t)i * 64;
        Sf2SceneEdge *edge = edges + i;
        edge->name = text_at(p);
        edge->end1 = u32(p + 8);
        edge->end2 = u32(p + 12);
        edge->kind = u32(p + 16);
        edge->subtype = u32(p + 20);
        edge->collisible = u32(p + 24);
        edge->flags = u32(p + 28);
        edge->length = f32(p + 32, 0);
        edge->radius = f32(p + 36, 0);
        edge->margin1 = f32(p + 40, 0);
        edge->margin2 = f32(p + 44, 0);
        edge->body_part = text_at(p + 48);
        edge->defense = text_at(p + 56);
    }
    return SF2_SCENE_OK;
}

Sf2SceneResult sf2_scene_link(const Sf2Scene *scene, uint32_t index, Sf2SceneLink *out)
{
    if (!scene || !scene->data || !out) return SF2_SCENE_ARGUMENT;
    if (index >= scene->link_count) return SF2_SCENE_RANGE;
    const uint8_t *p = scene->data + scene->links_offset + (size_t)index * 8;
    out->node = u32(p);
    out->coefficient = f32(p + 4, 0);
    return SF2_SCENE_OK;
}

uint32_t sf2_scene_defined_flags(const Sf2SceneNode *node)
{
    if (!node) return 0;
    return node->source_kind == SF2_MACRO_NODE ? 0x8ffu : 0xfffu;
}

Sf2SceneResult sf2_scene_mirror_pairs(const Sf2Scene *scene, Sf2ScenePair *pairs,
                                     size_t capacity, uint32_t *count)
{
    if (!scene || !scene->data || !count || (!pairs && capacity)) return SF2_SCENE_ARGUMENT;
    uint32_t found = 0;
    for (unsigned pass = 0; pass < 2; ++pass) {
        found = 0;
        for (uint32_t i = 0; i < scene->node_count; ++i) {
            const uint8_t *row = scene->data + scene->nodes_offset + (size_t)i * 64;
            Sf2SceneText name = text_at(row);
            const uint8_t *a = scene->data + scene->strings_offset + name.offset;
            if (name.length < 2 || a[name.length - 2] != '_' || a[name.length - 1] != '1') continue;
            for (uint32_t j = 0; j < scene->node_count; ++j) {
                Sf2SceneText other = text_at(scene->data + scene->nodes_offset + (size_t)j * 64);
                const uint8_t *b = scene->data + scene->strings_offset + other.offset;
                if (other.length == name.length && b[other.length - 1] == '2' &&
                    !memcmp(a, b, name.length - 1)) {
                    if (pass) pairs[found] = (Sf2ScenePair){i, j};
                    ++found;
                    break;
                }
            }
        }
        *count = found;
        if (capacity < found) return SF2_SCENE_CAPACITY;
        if (!found) break;
    }
    return SF2_SCENE_OK;
}

Sf2SceneResult sf2_scene_text(const Sf2Scene *scene, Sf2SceneText text,
                            const char **out, size_t *length)
{
    if (!scene || !scene->data || !out || !length) return SF2_SCENE_ARGUMENT;
    if (text.offset > scene->strings_size || text.length > scene->strings_size - text.offset)
        return SF2_SCENE_RANGE;
    *out = (const char *)scene->data + scene->strings_offset + text.offset;
    *length = text.length;
    return SF2_SCENE_OK;
}
