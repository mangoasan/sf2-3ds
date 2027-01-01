#include "sf2/model_scene.h"
#include <math.h>
#include <string.h>

_Static_assert(sizeof(Sf2ModelCapsule) == 32, "portable capsule layout");
_Static_assert(sizeof(Sf2ModelTriangle) == 20, "portable triangle layout");
_Static_assert(sizeof(Sf2ModelCapsuleVisual) == 48, "portable capsule visual layout");
_Static_assert(sizeof(Sf2ModelVertex2D) == 8, "portable vertex2d layout");
_Static_assert(sizeof(Sf2ModelPhysics) == 32, "portable physics layout");
#if UINTPTR_MAX == UINT32_MAX
_Static_assert(sizeof(Sf2ModelRuntime) == 88, "ARM32 model runtime layout");
#endif

static uint32_t read_u32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static float read_f32(const uint8_t *p, uint32_t sign_xor)
{
    uint32_t bits = read_u32(p) ^ sign_xor;
    float value;
    memcpy(&value, &bits, sizeof(value));
    return value;
}

static float f32_from_bits(uint32_t bits)
{
    float value;
    memcpy(&value, &bits, sizeof(value));
    return value;
}

static uint32_t bits_from_f32(float value)
{
    uint32_t bits;
    memcpy(&bits, &value, sizeof(bits));
    return bits;
}

static int text_valid(const Sf2ModelScene *s, const uint8_t *p)
{
    uint32_t offset = read_u32(p);
    uint32_t length = read_u32(p + 4);
    return offset <= s->strings_size && length <= s->strings_size - offset;
}

static Sf2SceneText text_at(const uint8_t *p)
{
    Sf2SceneText t = {read_u32(p), read_u32(p + 4)};
    return t;
}

Sf2SceneResult sf2_model_scene_open(Sf2ModelScene *out, const void *data, size_t size)
{
    const uint8_t *p = (const uint8_t *)data;
    uint64_t offset = 120u;
    if (!out) return SF2_SCENE_ARGUMENT;
    memset(out, 0, sizeof(*out));
    if (!data) return SF2_SCENE_ARGUMENT;
    if (size < 120u || memcmp(p, "SFM1", 4) != 0 || read_u32(p + 4) != size)
        return SF2_SCENE_FORMAT;

    Sf2ModelScene v;
    memset(&v, 0, sizeof(v));
    v.data = p;
    v.size = size;
    v.node_count = read_u32(p + 8);
    v.edge_count = read_u32(p + 12);
    v.link_count = read_u32(p + 16);
    v.capsule_count = read_u32(p + 20);
    v.triangle_count = read_u32(p + 24);
    v.skeleton_node_count = read_u32(p + 28);
    v.primary_node = read_u32(p + 32);
    v.com_first_link = read_u32(p + 36);
    v.com_link_count = read_u32(p + 40);
    v.nodes_offset = read_u32(p + 44);
    v.edges_offset = read_u32(p + 48);
    v.links_offset = read_u32(p + 52);
    v.capsules_offset = read_u32(p + 56);
    v.triangles_offset = read_u32(p + 60);
    v.strings_offset = read_u32(p + 64);
    v.strings_size = read_u32(p + 68);

    if (v.skeleton_node_count > v.node_count) return SF2_SCENE_FORMAT;
    if (v.primary_node != SF2_MODEL_NODE_NONE && v.primary_node >= v.node_count)
        return SF2_SCENE_FORMAT;
    if (v.com_first_link > v.link_count || v.com_link_count > v.link_count - v.com_first_link)
        return SF2_SCENE_FORMAT;

    if (v.nodes_offset != offset) return SF2_SCENE_FORMAT;
    offset += (uint64_t)v.node_count * 64u;
    if (v.edges_offset != offset) return SF2_SCENE_FORMAT;
    offset += (uint64_t)v.edge_count * 64u;
    if (v.links_offset != offset) return SF2_SCENE_FORMAT;
    offset += (uint64_t)v.link_count * 8u;
    if (v.capsules_offset != offset) return SF2_SCENE_FORMAT;
    offset += (uint64_t)v.capsule_count * 32u;
    if (v.triangles_offset != offset) return SF2_SCENE_FORMAT;
    offset += (uint64_t)v.triangle_count * 20u;
    if (v.strings_offset != offset) return SF2_SCENE_FORMAT;
    offset += (uint64_t)v.strings_size;
    if (offset != size) return SF2_SCENE_FORMAT;

    for (uint32_t i = 0u; i < v.node_count; ++i) {
        const uint8_t *node = p + v.nodes_offset + (size_t)i * 64u;
        uint32_t first = read_u32(node + 12);
        uint32_t count = read_u32(node + 16);
        if (!text_valid(&v, node) || read_u32(node + 8) > SF2_MACRO_NODE ||
            first > v.link_count || count > v.link_count - first)
            return SF2_SCENE_FORMAT;
        for (unsigned j = 0u; j < 6u; ++j)
            if (node[40u + j] > 1u) return SF2_SCENE_FORMAT;
    }
#define HAS_END(e) ((e) < v.node_count || (((e) & SF2_SCENE_OUTSIDE) && ((e) & 0xffffffu) <= v.strings_size && ((e) >> 24 & 0x7fu) <= v.strings_size - ((e) & 0xffffffu)))
    for (uint32_t i = 0u; i < v.edge_count; ++i) {
        const uint8_t *edge = p + v.edges_offset + (size_t)i * 64u;
        uint32_t subtype = read_u32(edge + 20);
        if (!text_valid(&v, edge) || !text_valid(&v, edge + 48) ||
            !text_valid(&v, edge + 56) || !HAS_END(read_u32(edge + 8)) ||
            !HAS_END(read_u32(edge + 12)) || read_u32(edge + 16) > 1u ||
            (subtype > 1u && subtype != SF2_SCENE_SUBTYPE_UNSET) ||
            read_u32(edge + 28) > 3u)
            return SF2_SCENE_FORMAT;
    }
    for (uint32_t i = 0u; i < v.link_count; ++i) {
        if (read_u32(p + v.links_offset + (size_t)i * 8u) >= v.node_count)
            return SF2_SCENE_FORMAT;
    }
    for (uint32_t i = 0u; i < v.capsule_count; ++i) {
        const uint8_t *cap = p + v.capsules_offset + (size_t)i * 32u;
        if (!text_valid(&v, cap) || read_u32(cap + 8) >= v.edge_count)
            return SF2_SCENE_FORMAT;
    }
    for (uint32_t i = 0u; i < v.triangle_count; ++i) {
        const uint8_t *tri = p + v.triangles_offset + (size_t)i * 20u;
        if (!text_valid(&v, tri) || read_u32(tri + 8) >= v.node_count ||
            read_u32(tri + 12) >= v.node_count || read_u32(tri + 16) >= v.node_count)
            return SF2_SCENE_FORMAT;
    }

    *out = v;
    return SF2_SCENE_OK;
}

static Sf2SceneResult compute_mirror_pairs(
    const Sf2ModelScene *asset,
    Sf2ScenePair *pairs,
    size_t capacity,
    uint32_t *out_count)
{
    uint32_t found = 0u;
    const uint8_t *strings = asset->data + asset->strings_offset;
    for (uint32_t i = 0u; i < asset->node_count; ++i) {
        const uint8_t *np = asset->data + asset->nodes_offset + (size_t)i * 64u;
        uint32_t off = read_u32(np), len = read_u32(np + 4);
        const char *name = (const char *)(strings + off);
        if (len < 2u || name[len - 2u] != '_' || name[len - 1u] != '1') continue;
        for (uint32_t j = 0u; j < asset->node_count; ++j) {
            const uint8_t *op = asset->data + asset->nodes_offset + (size_t)j * 64u;
            uint32_t ooff = read_u32(op), olen = read_u32(op + 4);
            const char *other = (const char *)(strings + ooff);
            if (olen == len && other[olen - 2u] == '_' && other[olen - 1u] == '2' &&
                memcmp(name, other, (size_t)(len - 2u)) == 0) {
                if (found >= capacity) return SF2_SCENE_CAPACITY;
                pairs[found].first = i;
                pairs[found].second = j;
                ++found;
                break;
            }
        }
    }
    *out_count = found;
    return SF2_SCENE_OK;
}

Sf2SceneResult sf2_model_scene_build(
    const Sf2ModelScene *asset,
    Sf2ModelRuntime *runtime,
    Sf2SceneNode *nodes, size_t node_capacity,
    Sf2SceneEdge *edges, size_t edge_capacity,
    Sf2ModelCapsule *capsules, size_t capsule_capacity,
    Sf2ModelTriangle *triangles, size_t triangle_capacity,
    Sf2ScenePair *mirror_pairs, size_t mirror_pair_capacity,
    const Sf2ModelSpriteAdapter *adapter)
{
    if (!asset || !asset->data || !runtime) return SF2_SCENE_ARGUMENT;
    if ((!nodes && asset->node_count) || (!edges && asset->edge_count) ||
        (!capsules && asset->capsule_count) || (!triangles && asset->triangle_count))
        return SF2_SCENE_ARGUMENT;
    if (node_capacity < asset->node_count || edge_capacity < asset->edge_count ||
        capsule_capacity < asset->capsule_count || triangle_capacity < asset->triangle_count)
        return SF2_SCENE_CAPACITY;

    /* Validate mirror pair capacity before mutating any output. */
    uint32_t pair_needed = 0u;
    const uint8_t *strings = asset->data + asset->strings_offset;
    for (uint32_t i = 0u; i < asset->node_count; ++i) {
        const uint8_t *np = asset->data + asset->nodes_offset + (size_t)i * 64u;
        uint32_t off = read_u32(np), len = read_u32(np + 4);
        const char *name = (const char *)(strings + off);
        if (len < 2u || name[len - 2u] != '_' || name[len - 1u] != '1') continue;
        for (uint32_t j = 0u; j < asset->node_count; ++j) {
            const uint8_t *op = asset->data + asset->nodes_offset + (size_t)j * 64u;
            uint32_t ooff = read_u32(op), olen = read_u32(op + 4);
            const char *other = (const char *)(strings + ooff);
            if (olen == len && other[olen - 2u] == '_' && other[olen - 1u] == '2' &&
                memcmp(name, other, (size_t)(len - 2u)) == 0) {
                ++pair_needed;
                break;
            }
        }
    }
    if (pair_needed > 0u && !mirror_pairs) return SF2_SCENE_ARGUMENT;
    if (mirror_pair_capacity < pair_needed) return SF2_SCENE_CAPACITY;

    /* FUN_4a49ecd0: explicit graphics boundary for textures/misc/pixel.png, scale 10.0f. */
    if (adapter && adapter->create_pixel_sprite) {
        if (adapter->create_pixel_sprite(adapter->context, "textures/misc/pixel.png", 10.0f) != 0)
            return SF2_SCENE_FORMAT;
    }

    for (uint32_t i = 0u; i < asset->node_count; ++i) {
        const uint8_t *p = asset->data + asset->nodes_offset + (size_t)i * 64u;
        Sf2SceneNode *node = nodes + i;
        uint32_t kind = read_u32(p + 8);
        memset(node, 0, sizeof(*node));
        node->name = text_at(p);
        node->position.x = read_f32(p + 20, kind == SF2_MACRO_NODE ? 0x80000000u : 0u);
        node->position.y = read_f32(p + 24, 0x80000000u);
        node->position.z = read_f32(p + 28, 0u);
        node->previous = node->position;
        node->mass = read_f32(p + 32, 0u);
        node->attenuation = kind == SF2_MACRO_NODE ? 0.0f : read_f32(p + 36, 0u);
        node->first_link = read_u32(p + 12);
        node->link_count = read_u32(p + 16);
        node->source_kind = kind;
        node->flags[0] = (uint8_t)(kind != SF2_MACRO_NODE);
        node->flags[1] = p[40];
        node->flags[2] = kind == SF2_MACRO_NODE ? 0u : p[45];
        node->flags[3] = (uint8_t)(node->flags[0] && node->flags[2]);
        node->flags[4] = node->flags[3];
        node->flags[5] = (uint8_t)(p[40] || !node->flags[0]);
        node->flags[6] = p[41];
        if (kind != SF2_MACRO_NODE) {
            node->flags[8] = p[42];
            node->flags[9] = p[43];
            node->flags[10] = p[44];
        }
    }

    for (uint32_t i = 0u; i < asset->edge_count; ++i) {
        const uint8_t *p = asset->data + asset->edges_offset + (size_t)i * 64u;
        Sf2SceneEdge *edge = edges + i;
        edge->name = text_at(p);
        edge->end1 = read_u32(p + 8);
        edge->end2 = read_u32(p + 12);
        edge->kind = read_u32(p + 16);
        edge->subtype = read_u32(p + 20);
        edge->collisible = read_u32(p + 24);
        edge->flags = read_u32(p + 28);
        edge->length = read_f32(p + 32, 0u);
        edge->radius = read_f32(p + 36, 0u);
        edge->margin1 = read_f32(p + 40, 0u);
        edge->margin2 = read_f32(p + 44, 0u);
        edge->body_part = text_at(p + 48);
        edge->defense = text_at(p + 56);
    }

    for (uint32_t i = 0u; i < asset->capsule_count; ++i) {
        const uint8_t *p = asset->data + asset->capsules_offset + (size_t)i * 32u;
        Sf2ModelCapsule *cap = capsules + i;
        cap->name = text_at(p);
        cap->edge = read_u32(p + 8);
        cap->radius1 = read_f32(p + 12, 0u);
        cap->radius2 = read_f32(p + 16, 0u);
        cap->margin1 = read_f32(p + 20, 0u);
        cap->margin2 = read_f32(p + 24, 0u);
        cap->diameter = cap->radius1 + cap->radius1;
    }

    for (uint32_t i = 0u; i < asset->triangle_count; ++i) {
        const uint8_t *p = asset->data + asset->triangles_offset + (size_t)i * 20u;
        Sf2ModelTriangle *tri = triangles + i;
        tri->name = text_at(p);
        tri->node1 = read_u32(p + 8);
        tri->node2 = read_u32(p + 12);
        tri->node3 = read_u32(p + 16);
    }

    uint32_t pair_count = 0u;
    if (pair_needed > 0u) {
        Sf2SceneResult pr = compute_mirror_pairs(asset, mirror_pairs, mirror_pair_capacity, &pair_count);
        if (pr != SF2_SCENE_OK) return pr;
    }

    /* FUN_4a49c6ac: total mass over COM nodes (+0x28) if non-empty, else all nodes (+0x1c). */
    float total_mass = 0.0f;
    if (asset->com_link_count != 0u) {
        for (uint32_t i = 0u; i < asset->com_link_count; ++i) {
            uint32_t idx = read_u32(asset->data + asset->links_offset + (size_t)(asset->com_first_link + i) * 8u);
            total_mass = total_mass + nodes[idx].mass;
        }
    } else {
        for (uint32_t i = 0u; i < asset->node_count; ++i) {
            total_mass = total_mass + nodes[i].mass;
        }
    }

    memset(runtime, 0, sizeof(*runtime));
    runtime->asset = asset;
    runtime->nodes = nodes;
    runtime->edges = edges;
    runtime->capsules = capsules;
    runtime->triangles = triangles;
    runtime->mirror_pairs = mirror_pairs;
    runtime->node_count = asset->node_count;
    runtime->edge_count = asset->edge_count;
    runtime->capsule_count = asset->capsule_count;
    runtime->triangle_count = asset->triangle_count;
    runtime->mirror_pair_count = pair_count;
    runtime->skeleton_node_count = asset->skeleton_node_count;
    runtime->primary_node = asset->primary_node;
    runtime->total_mass = total_mass;
    runtime->pixel_sprite_scale = 10.0f;
    runtime->pixel_sprite_retained = 1u;
    runtime->pixel_sprite_running = 0u;
    return SF2_SCENE_OK;
}

Sf2SceneResult sf2_model_scene_destroy(
    Sf2ModelRuntime *runtime,
    const Sf2ModelSpriteAdapter *adapter)
{
    if (!runtime) return SF2_SCENE_ARGUMENT;
    /* FUN_4a49f134: release pixel.png sprite only if not running. */
    if (runtime->pixel_sprite_retained) {
        if (adapter && adapter->release_pixel_sprite) {
            adapter->release_pixel_sprite(adapter->context, (int)runtime->pixel_sprite_running);
        }
        if (!runtime->pixel_sprite_running) {
            runtime->pixel_sprite_retained = 0u;
        }
    }
    runtime->asset = NULL;
    runtime->nodes = NULL;
    runtime->edges = NULL;
    runtime->capsules = NULL;
    runtime->triangles = NULL;
    runtime->mirror_pairs = NULL;
    runtime->node_count = 0u;
    runtime->edge_count = 0u;
    runtime->capsule_count = 0u;
    runtime->triangle_count = 0u;
    runtime->mirror_pair_count = 0u;
    runtime->skeleton_node_count = 0u;
    runtime->primary_node = SF2_MODEL_NODE_NONE;
    runtime->total_mass = 0.0f;
    runtime->com_position.x = 0.0f;
    runtime->com_position.y = 0.0f;
    runtime->com_position.z = 0.0f;
    runtime->com_previous = runtime->com_position;
    runtime->shock_mode = 0u;
    return SF2_SCENE_OK;
}

Sf2SceneResult sf2_model_scene_shift(
    Sf2ModelRuntime *runtime,
    Sf2Vec3 target,
    uint32_t reference_node)
{
    if (!runtime || (!runtime->nodes && runtime->node_count)) return SF2_SCENE_ARGUMENT;
    uint32_t ref = (reference_node == SF2_MODEL_NODE_NONE) ? runtime->primary_node : reference_node;
    if (ref == SF2_MODEL_NODE_NONE) return SF2_SCENE_OK;
    if (ref >= runtime->node_count) return SF2_SCENE_RANGE;
    if (runtime->node_count == 0u) return SF2_SCENE_OK;

    Sf2Vec3 ref_pos = runtime->nodes[ref].position;
    Sf2Vec3 ref_prev = runtime->nodes[ref].previous;
    Sf2Vec3 dpos = {target.x - ref_pos.x, target.y - ref_pos.y, target.z - ref_pos.z};
    Sf2Vec3 dprev = {target.x - ref_prev.x, target.y - ref_prev.y, target.z - ref_prev.z};
    for (uint32_t i = 0u; i < runtime->node_count; ++i) {
        runtime->nodes[i].position.x = runtime->nodes[i].position.x + dpos.x;
        runtime->nodes[i].position.y = runtime->nodes[i].position.y + dpos.y;
        runtime->nodes[i].position.z = runtime->nodes[i].position.z + dpos.z;
        runtime->nodes[i].previous.x = runtime->nodes[i].previous.x + dprev.x;
        runtime->nodes[i].previous.y = runtime->nodes[i].previous.y + dprev.y;
        runtime->nodes[i].previous.z = runtime->nodes[i].previous.z + dprev.z;
    }
    return SF2_SCENE_OK;
}

Sf2SceneResult sf2_model_scene_translate(Sf2ModelRuntime *runtime, Sf2Vec3 by)
{
    if (!runtime || (!runtime->nodes && runtime->node_count)) return SF2_SCENE_ARGUMENT;
    for (uint32_t i = 0u; i < runtime->node_count; ++i) {
        Sf2SceneNode *n = &runtime->nodes[i];
        n->position = (Sf2Vec3){n->position.x + by.x, n->position.y + by.y, n->position.z + by.z};
        n->previous = (Sf2Vec3){n->previous.x + by.x, n->previous.y + by.y, n->previous.z + by.z};
    }
    return sf2_model_scene_update_com(runtime);
}

Sf2SceneResult sf2_model_scene_reload(Sf2ModelRuntime *runtime)
{
    if (!runtime || !runtime->asset || !runtime->asset->data || runtime->asset->node_count != runtime->node_count ||
        (!runtime->nodes && runtime->node_count))
        return SF2_SCENE_ARGUMENT;
    runtime->shock_mode = 0u;
    for (uint32_t i = 0u; i < runtime->node_count; ++i) {
        const uint8_t *p = runtime->asset->data + runtime->asset->nodes_offset + (size_t)i * 64u;
        Sf2SceneNode *node = &runtime->nodes[i];
        node->position.x = read_f32(p + 20, 0u);
        node->position.y = read_f32(p + 24, 0x80000000u);
        node->position.z = read_f32(p + 28, 0u);
        node->previous = node->position;
        if (read_u32(p + 8) == SF2_NODE) {                  /* 0x4a48c418, 0x4a48c460 */
            node->flags[2] = p[45];
            node->flags[3] = node->flags[4] = (uint8_t)(p[45] ? node->flags[0] : 0u);
            node->attenuation = read_f32(p + 36, 0u);
        }
        node->mass = read_f32(p + 32, 0u);
        node->flags[1] = p[40];                             /* 0x4a48c3fc */
        node->flags[5] = (uint8_t)(p[40] || !node->flags[0]);
        node->flags[6] = p[41];
    }
    return SF2_SCENE_OK;
}

Sf2SceneResult sf2_model_scene_sync_previous(Sf2ModelRuntime *runtime)
{
    if (!runtime || (!runtime->nodes && runtime->node_count)) return SF2_SCENE_ARGUMENT;
    for (uint32_t i = 0u; i < runtime->node_count; ++i) {
        runtime->nodes[i].previous = runtime->nodes[i].position;
    }
    return SF2_SCENE_OK;
}

/* FUN_4a48c510: Verlet node integration. */
static void integrate_node(Sf2SceneNode *node, float gravity_y)
{
    Sf2Vec3 cur = node->position;
    Sf2Vec3 prev = node->previous;
    float vx = cur.x - prev.x;
    float vy = cur.y - prev.y;
    float vz = cur.z - prev.z;
    if (node->flags[3] != 0u) {
        float scale = 1.0f - node->attenuation;
        vx = vx * scale;
        vy = vy * scale;
        vz = vz * scale;
    }
    vx = vx + cur.x;
    vy = vy + cur.y;
    vz = vz + cur.z;
    vy = vy + gravity_y;
    node->previous = cur;
    node->position.x = vx;
    node->position.y = vy;
    node->position.z = vz;
}

/* FUN_4a49f578: Floor friction + left/right wall clamp. */
static void apply_floor_and_walls(const Sf2ModelPhysics *physics, Sf2SceneNode *node)
{
    uint32_t py_bits = bits_from_f32(node->position.y);
    int32_t py_signed;
    memcpy(&py_signed, &py_bits, sizeof(py_signed));
    if (py_signed >= 0 && node->flags[9] != 0u) {
        if (physics->left_wall == physics->right_wall) {
            return;
        }
        float pz = node->position.z;
        float prev_z = node->previous.z;
        float dz = pz - prev_z;
        float px = node->position.x;
        float prev_x = node->previous.x;
        float py = node->position.y;
        node->position.y = 0.0f;
        node->position.x = prev_x;
        float dx = px - prev_x;
        float fy = py * physics->friction;
        float d2 = dz * dz + dx * dx;
        float f2 = fy * fy;
        node->position.z = prev_z;
        if (d2 > f2) {
            float d = sqrtf(d2);
            float k = 1.0f - (fy / d);
            node->position.x = prev_x + dx * k;
            node->position.z = prev_z + dz * k;
        }
    }
    if (physics->left_wall != physics->right_wall) {
        if (physics->left_wall > node->position.x) {
            node->position.x = physics->left_wall;
        } else if (physics->right_wall < node->position.x) {
            node->position.x = physics->right_wall;
        }
    }
}

/* FUN_4a48aaf8: Edge length constraint relaxation. */
static void relax_edge(Sf2SceneNode *nodes, const Sf2SceneEdge *edge)
{
    Sf2SceneNode *n1 = nodes + edge->end1;
    Sf2SceneNode *n2 = nodes + edge->end2;
    float m1 = n1->mass;
    float m2 = n2->mass;
    float p1x = n1->position.x, p1y = n1->position.y, p1z = n1->position.z;
    float p2x = n2->position.x, p2y = n2->position.y, p2z = n2->position.z;
    /* FUN_4a21cb0c exact operand order: dy*dy + dx*dx + dz*dz */
    float dy = p2y - p1y;
    float dx = p2x - p1x;
    float dz = p2z - p1z;
    float dist = sqrtf((dy * dy + dx * dx) + dz * dz);
    float sum_m = m1 + m2;
    float ratio = edge->length / dist;
    float s = (1.0f - ratio) / sum_m;
    float w2 = m2 * s;
    float w1 = m1 * s;
    float cx = w2 * p2x + p1x * w1;
    float cy = w2 * p2y + p1y * w1;
    float cz = w2 * p2z + p1z * w1;
    if (n1->flags[7] != 0u) {
        n1->position.x = cx + ratio * p1x;
        n1->position.y = cy + ratio * p1y;
        n1->position.z = cz + ratio * p1z;
    }
    if (n2->flags[7] != 0u) {
        float q2x = n2->position.x;
        float q2y = n2->position.y;
        float q2z = n2->position.z;
        n2->position.x = cx + ratio * q2x;
        n2->position.y = cy + ratio * q2y;
        n2->position.z = cz + ratio * q2z;
    }
}

/* A line of 32 bytes asked for before it is needed. No effect on what is calculated. */
#define AHEAD(address) __builtin_prefetch((const void *)(address))

/* The Old 3DS has 16 KB of data cache and no second level, a node and an edge take 64 bytes each: the passes of the
 * solver go over a small copy of what they read. The arithmetic and its order are those of relax_edge. */
#define SOLVE_NODES 1024u                                      /* the armour of act 6 has 827 nodes and 1959 edges */
#define SOLVE_EDGES 2560u

typedef union { float f; int32_t i; } Sf2Word;
typedef struct { Sf2Word x, y; float z, mass; } Sf2SolveNode;                       /* 16 bytes: two in a line of the cache */
typedef struct { uint16_t one, two; float length; } Sf2SolveEdge;                   /* the place of the node in bytes and its flags */
#define SOLVE_AIRY 1u                                                               /* the floor does not hold it */
#define SOLVE_ACTIVE 2u
_Static_assert(sizeof(Sf2SolveNode) == 16u && SOLVE_NODES * 16u <= 65536u, "the place of a node and four flags fit into 16 bits");

/* The order of floats as that of signed integers. */
static inline int32_t ordered(int32_t bits) { return bits ^ (int32_t)((uint32_t)(bits >> 31) >> 1); }
/* Above the floor and between the walls: nothing to do. */
static inline int is_held(const Sf2SolveNode *n, uint32_t flags, int32_t left, uint32_t width)
{
    return ((n->y.i | (int32_t)(flags << 31)) >= 0) | ((uint32_t)ordered(n->x.i) - (uint32_t)left > width);
}

static __attribute__((noinline)) void touch(const Sf2ModelPhysics *physics, Sf2SceneNode *node, Sf2SolveNode *n)
{
    node->position.x = n->x.f;
    node->position.y = n->y.f;
    node->position.z = n->z;
    apply_floor_and_walls(physics, node);
    n->x.f = node->position.x;
    n->y.f = node->position.y;
    n->z = node->position.z;
}

static void solve_plain(Sf2ModelRuntime *runtime, const Sf2ModelPhysics *physics)
{
    for (int32_t iter = 0; iter < physics->iterations; ++iter) {
        for (uint32_t i = 0u; i < runtime->edge_count; ++i) {
            const Sf2SceneEdge *e = runtime->edges + i;
            if (runtime->shock_mode != 0u && (e->flags & 2u) != 0u) continue;
            Sf2SceneNode *n1 = runtime->nodes + e->end1;
            Sf2SceneNode *n2 = runtime->nodes + e->end2;
            int a1 = (n1->flags[7] != 0u);
            int a2 = (n2->flags[7] != 0u);
            if (!a1 && !a2) continue;
            if (a1) apply_floor_and_walls(physics, n1);
            if (a2) apply_floor_and_walls(physics, n2);
            relax_edge(runtime->nodes, e);
        }
    }
}

/* Iterative floor/wall + edge constraint passes; flags[7] of the nodes are ready. */
static void solve_edges(Sf2ModelRuntime *runtime, const Sf2ModelPhysics *physics)
{
    if (physics->iterations <= 0) return;
    /* Equal walls: neither the floor nor the walls hold a node. */
    const int free_way = physics->left_wall == physics->right_wall;
    const int32_t left = free_way ? INT32_MIN : ordered((int32_t)bits_from_f32(physics->left_wall));
    const int32_t right = free_way ? INT32_MAX : ordered((int32_t)bits_from_f32(physics->right_wall));
    const uint32_t width = (uint32_t)right - (uint32_t)left;
    if (runtime->node_count >= SOLVE_NODES || runtime->edge_count > SOLVE_EDGES || left > right) {
        solve_plain(runtime, physics);
        return;
    }
    /* Not on the stack: 44 KB. One thread calculates the fight and the dressing dummy. */
    static Sf2SolveNode nodes[SOLVE_NODES + 1u];                /* and the node of the parent behind those of a child */
    static Sf2SolveEdge edges[SOLVE_EDGES + 2u];
    static uint16_t place[SOLVE_NODES + 1u], source[SOLVE_NODES + 1u];
    uint32_t node_count = 0u, edge_count = 0u;
    memset(place, 0, (runtime->node_count + 1u) * sizeof(place[0]));
    for (uint32_t i = 0u; i < runtime->edge_count; ++i) {
        const Sf2SceneEdge *e = runtime->edges + i;
        AHEAD(&e[2].end1);
        AHEAD(&e[2].length);
        if (runtime->shock_mode != 0u && (e->flags & 2u) != 0u) continue;
        const uint32_t ends[2] = {e->end1, e->end2};
        const uint32_t active[2] = {runtime->nodes[ends[0]].flags[7], runtime->nodes[ends[1]].flags[7]};
        if (!active[0] && !active[1]) continue;
        if (ends[0] == ends[1]) {
            solve_plain(runtime, physics);
            return;
        }
        uint16_t at[2];
        for (uint32_t k = 0u; k < 2u; ++k) {
            if (!place[ends[k]]) {
                const Sf2SceneNode *n = runtime->nodes + ends[k];
                Sf2SolveNode *to = nodes + node_count;
                to->x.f = n->position.x;
                to->y.f = n->position.y;
                to->z = n->position.z;
                to->mass = n->mass;
                source[node_count++] = (uint16_t)ends[k];
                place[ends[k]] = (uint16_t)node_count;
            }
            at[k] = (uint16_t)((place[ends[k]] - 1u) * sizeof(Sf2SolveNode) | (active[k] ? SOLVE_ACTIVE : 0u) |
                               (free_way || runtime->nodes[ends[k]].flags[9] == 0u ? SOLVE_AIRY : 0u));
        }
        edges[edge_count++] = (Sf2SolveEdge){at[0], at[1], e->length};
    }
    const Sf2SolveEdge *const last = edges + edge_count;
    for (int32_t iter = 0; iter < physics->iterations; ++iter) {
        for (const Sf2SolveEdge *e = edges; e != last; ++e) {
            const uint32_t one = e->one, two = e->two;
            AHEAD(e + 6);
            AHEAD((const uint8_t *)nodes + (e[2].one & ~15u));      /* two past the end: still inside of the room */
            AHEAD((const uint8_t *)nodes + (e[2].two & ~15u));
            Sf2SolveNode *n1 = (Sf2SolveNode *)(void *)((uint8_t *)nodes + (one & ~15u));
            Sf2SolveNode *n2 = (Sf2SolveNode *)(void *)((uint8_t *)nodes + (two & ~15u));
            if ((one & SOLVE_ACTIVE) && is_held(n1, one, left, width)) touch(physics, runtime->nodes + source[one >> 4], n1);
            if ((two & SOLVE_ACTIVE) && is_held(n2, two, left, width)) touch(physics, runtime->nodes + source[two >> 4], n2);
            const float p1x = n1->x.f, p1y = n1->y.f, p1z = n1->z, m1 = n1->mass;
            const float p2x = n2->x.f, p2y = n2->y.f, p2z = n2->z, m2 = n2->mass;
            const float dy = p2y - p1y;
            const float dx = p2x - p1x;
            const float dz = p2z - p1z;
            const float dist = sqrtf((dy * dy + dx * dx) + dz * dz);
            const float sum_m = m1 + m2;
            const float ratio = e->length / dist;
            const float s = (1.0f - ratio) / sum_m;
            const float w2 = m2 * s;
            const float w1 = m1 * s;
            const float cx = w2 * p2x + p1x * w1;
            const float cy = w2 * p2y + p1y * w1;
            const float cz = w2 * p2z + p1z * w1;
            if (one & SOLVE_ACTIVE) {
                n1->x.f = cx + ratio * p1x;
                n1->y.f = cy + ratio * p1y;
                n1->z = cz + ratio * p1z;
            }
            if (two & SOLVE_ACTIVE) {
                n2->x.f = cx + ratio * p2x;
                n2->y.f = cy + ratio * p2y;
                n2->z = cz + ratio * p2z;
            }
        }
    }
    for (uint32_t i = 0u; i < node_count; ++i) {
        Sf2SceneNode *n = runtime->nodes + source[i];
        if (n->flags[7] == 0u) continue;
        n->position.x = nodes[i].x.f;
        n->position.y = nodes[i].y.f;
        n->position.z = nodes[i].z;
    }
}

/* The active flag (+0x3f / flags[7]) of a node. */
static uint8_t solve_active(const Sf2ModelRuntime *runtime, const Sf2ModelPhysics *physics, const Sf2SceneNode *n)
{
    if (n->flags[0] == 0u || n->flags[5] != 0u) return 0u;
    if (physics->ragdoll_active != 0u || n->flags[3] != 0u) return 1u;
    return runtime->shock_mode != 0u ? n->flags[8] : 0u;
}

/* FUN_4a49f6b0. */
static void solve(Sf2ModelRuntime *runtime, const Sf2ModelPhysics *physics)
{
    for (uint32_t i = 0u; i < runtime->node_count; ++i) {
        Sf2SceneNode *n = runtime->nodes + i;
        n->flags[7] = solve_active(runtime, physics, n);
    }
    solve_edges(runtime, physics);
}

Sf2SceneResult sf2_model_scene_physics_step(
    Sf2ModelRuntime *runtime,
    Sf2ModelPhysics *physics)
{
    if (!runtime || !physics || (!runtime->nodes && runtime->node_count) ||
        (!runtime->edges && runtime->edge_count))
        return SF2_SCENE_ARGUMENT;
    if (physics->time_scale == 0u) return SF2_SCENE_RANGE;

    /* 1. FUN_4a49f410: gravity Verlet integration. The flags that solve sets in a pass of its own
     * do not depend on it: one pass over the nodes does both. */
    uint32_t ts2 = physics->time_scale * physics->time_scale;
    float gravity_y = physics->gravitation / (float)ts2;
    for (uint32_t i = 0u; i < runtime->node_count; ++i) {
        Sf2SceneNode *n = runtime->nodes + i;
        AHEAD(&n[2].position);
        AHEAD(&n[2].flags);
        n->flags[7] = solve_active(runtime, physics, n);
        if (n->flags[5] != 0u) continue;
        if (physics->ragdoll_active == 0u && n->flags[3] == 0u) {
            if (runtime->shock_mode == 0u || n->flags[8] == 0u) continue;
        }
        integrate_node(n, gravity_y);
    }

    /* 2. and 3. */
    solve_edges(runtime, physics);

    /* 4. FUN_4a49f8e8: increment physics_frames when ragdoll_active != 0. */
    if (physics->ragdoll_active != 0u) {
        physics->physics_frames += 1u;
    }
    return SF2_SCENE_OK;
}

static int scene_ready(const Sf2ModelRuntime *runtime)
{
    return runtime && (runtime->nodes || !runtime->node_count) && (runtime->edges || !runtime->edge_count);
}

Sf2SceneResult sf2_model_scene_solve(Sf2ModelRuntime *runtime, const Sf2ModelPhysics *physics)
{
    if (!scene_ready(runtime) || !physics) return SF2_SCENE_ARGUMENT;
    solve(runtime, physics);
    return SF2_SCENE_OK;
}

Sf2SceneResult sf2_model_scene_loosen(Sf2ModelRuntime *runtime)
{
    if (!scene_ready(runtime)) return SF2_SCENE_ARGUMENT;
    for (uint32_t i = 0u; i < runtime->node_count; ++i) {
        Sf2SceneNode *n = runtime->nodes + i;
        if (n->flags[0] != 0u) n->flags[3] = n->flags[4];
    }
    return SF2_SCENE_OK;
}

Sf2SceneResult sf2_model_scene_drop_weak(Sf2ModelRuntime *runtime)
{
    if (!scene_ready(runtime)) return SF2_SCENE_ARGUMENT;
    for (uint32_t i = 0u; i < runtime->node_count; ++i) {
        Sf2SceneNode *n = runtime->nodes + i;
        if (n->flags[10] == 0u) continue;
        n->flags[1] = 0u;
        n->flags[5] = n->flags[0] ^ 1u;
    }
    return SF2_SCENE_OK;
}

static float plane_distance(Sf2Vec3 a, Sf2Vec3 b)
{
    float dy = b.y - a.y, dx = b.x - a.x;
    float square = dy * dy;
    square = square + dx * dx;
    return sqrtf(square);
}

static void push_node(Sf2SceneNode *node, Sf2Vec3 impulse, float share)
{
    if (node->flags[5] != 0u) return;
    share = share / node->mass;
    node->position.x = impulse.x * share + node->position.x;
    node->position.y = impulse.y * share + node->position.y;
    node->position.z = impulse.z * share + node->position.z;
}

Sf2SceneResult sf2_model_scene_push(Sf2ModelRuntime *runtime, uint32_t edge, Sf2Vec3 point, Sf2Vec3 impulse)
{
    if (!scene_ready(runtime)) return SF2_SCENE_ARGUMENT;
    if (!edge) return SF2_SCENE_OK;                         /* 4a4a0be8 */
    if (edge > runtime->edge_count) return SF2_SCENE_RANGE;
    const Sf2SceneEdge *e = runtime->edges + (edge - 1u);
    for (uint32_t i = 0u; i < runtime->node_count; ++i) {
        Sf2SceneNode *n = runtime->nodes + i;
        n->previous.x = (n->previous.x + n->position.x) * 0.5f;
        n->previous.y = (n->previous.y + n->position.y) * 0.5f;
        n->previous.z = (n->previous.z + n->position.z) * 0.5f;
    }
    Sf2SceneNode *one = runtime->nodes + e->end1, *two = runtime->nodes + e->end2;
    if (one->flags[1] != 0u && two->flags[1] != 0u) return SF2_SCENE_OK;
    const float length = plane_distance(one->position, two->position);
    const float at = plane_distance(one->position, point);
    const float share = length < at ? 1.0f : at / length;
    push_node(one, impulse, 1.0f - share);
    push_node(two, impulse, share);
    return SF2_SCENE_OK;
}

Sf2SceneResult sf2_model_scene_update_com(Sf2ModelRuntime *runtime)
{
    if (!runtime || !runtime->asset || !runtime->asset->data ||
        (!runtime->nodes && runtime->node_count))
        return SF2_SCENE_ARGUMENT;

    const Sf2ModelScene *asset = runtime->asset;
    Sf2Vec3 old_pos = runtime->com_position;
    Sf2Vec3 acc = {0.0f, 0.0f, 0.0f};
    if (asset->com_link_count != 0u) {
        for (uint32_t i = 0u; i < asset->com_link_count; ++i) {
            uint32_t idx = read_u32(asset->data + asset->links_offset + (size_t)(asset->com_first_link + i) * 8u);
            const Sf2SceneNode *n = runtime->nodes + idx;
            float sx = n->position.x * n->mass;
            float sy = n->position.y * n->mass;
            float sz = n->position.z * n->mass;
            acc.x = acc.x + sx;
            acc.y = acc.y + sy;
            acc.z = acc.z + sz;
        }
    } else {
        for (uint32_t i = 0u; i < runtime->node_count; ++i) {
            const Sf2SceneNode *n = runtime->nodes + i;
            float sx = n->position.x * n->mass;
            float sy = n->position.y * n->mass;
            float sz = n->position.z * n->mass;
            acc.x = acc.x + sx;
            acc.y = acc.y + sy;
            acc.z = acc.z + sz;
        }
    }
    float inv_mass = 1.0f / runtime->total_mass;
    acc.x = acc.x * inv_mass;
    acc.y = acc.y * inv_mass;
    acc.z = acc.z * inv_mass;
    runtime->com_position = acc;
    runtime->com_previous = old_pos;
    return SF2_SCENE_OK;
}

Sf2SceneResult sf2_model_scene_update_macros(Sf2ModelRuntime *runtime)
{
    if (!runtime || !runtime->asset || !runtime->asset->data ||
        (!runtime->nodes && runtime->node_count))
        return SF2_SCENE_ARGUMENT;

    const Sf2ModelScene *asset = runtime->asset;
#if __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
    const int whole = ((uintptr_t)(asset->data + asset->links_offset) & 3u) == 0u;
#else
    const int whole = 0;
#endif
    for (uint32_t i = 0u; i < runtime->node_count; ++i) {
        Sf2SceneNode *m = runtime->nodes + i;
        AHEAD(&m[1].position);
        AHEAD(&m[1].source_kind);
        if (m->source_kind != SF2_MACRO_NODE) continue;
        if (m->flags[11] != 0u) {
            m->flags[11] = 0u;
            continue;
        }
        /* The sums live in registers; the node itself is written before a link that reads it. */
        Sf2Vec3 at = {0.0f, 0.0f, 0.0f}, was = {0.0f, 0.0f, 0.0f};
        const uint8_t *lp = asset->data + asset->links_offset + (size_t)m->first_link * 8u;
        for (const uint8_t *const end = lp + (size_t)m->link_count * 8u; lp != end; lp += 8u) {
            uint32_t child_idx;
            float coeff;
            AHEAD(lp + 32);
            if (whole) {
                memcpy(&child_idx, __builtin_assume_aligned(lp, 4), 4u);
                memcpy(&coeff, (const uint8_t *)__builtin_assume_aligned(lp, 4) + 4, 4u);
            } else {
                child_idx = read_u32(lp);
                coeff = read_f32(lp + 4, 0u);
            }
            const Sf2SceneNode *c = runtime->nodes + child_idx;
            if (c == m) {
                m->position = at;
                m->previous = was;
            }
            const Sf2Vec3 p = c->position, q = c->previous;
            at.x = at.x + p.x * coeff;
            at.y = at.y + p.y * coeff;
            at.z = at.z + p.z * coeff;
            was.x = was.x + q.x * coeff;
            was.y = was.y + q.y * coeff;
            was.z = was.z + q.z * coeff;
        }
        m->position = at;
        m->previous = was;
    }
    return SF2_SCENE_OK;
}

/* FUN_4a21bdc4 with reference vector (1.0f, 0.0f) at 0x4a8f96ec and
 * sign-bit flip in FUN_4a15c780. */
static float capsule_angle_deg(float dx, float dy)
{
    /* a = (1.0f, 0.0f), b = (dx, dy) */
    float dot = (dy * 0.0f) + (1.0f * dx);
    float cross = (1.0f * dy) - (0.0f * dx);
    float norm = sqrtf(dot * dot + cross * cross);
    float inv = 1.0f / norm;
    float ny = cross * inv;
    float nx = dot * inv;
    float deg_factor = f32_from_bits(0x42652ee1u); /* 57.29578f */
    float deg = atan2f(ny, nx) * deg_factor;
    return f32_from_bits(bits_from_f32(deg) ^ 0x80000000u);
}

static Sf2SceneResult visuals_ready(const Sf2ModelRuntime *runtime, const Sf2ModelCapsuleVisual *capsules_out, size_t capsule_capacity,
                                    const Sf2ModelVertex2D *tri_verts_out, size_t tri_vert_capacity)
{
    if (!runtime || (!runtime->nodes && runtime->node_count) ||
        (!runtime->edges && runtime->edge_count) ||
        (!runtime->capsules && runtime->capsule_count) ||
        (!runtime->triangles && runtime->triangle_count))
        return SF2_SCENE_ARGUMENT;
    if (runtime->capsule_count > 0u && !capsules_out) return SF2_SCENE_ARGUMENT;
    if (runtime->triangle_count > 0u && !tri_verts_out) return SF2_SCENE_ARGUMENT;
    if (capsule_capacity < runtime->capsule_count) return SF2_SCENE_CAPACITY;
    if ((uint64_t)runtime->triangle_count * 3u > (uint64_t)tri_vert_capacity)
        return SF2_SCENE_CAPACITY;
    return SF2_SCENE_OK;
}

Sf2SceneResult sf2_model_scene_build_outline(
    const Sf2ModelRuntime *runtime,
    Sf2ModelCapsuleVisual *capsules_out, size_t capsule_capacity,
    Sf2ModelVertex2D *tri_verts_out, size_t tri_vert_capacity)
{
    const Sf2SceneResult rc = visuals_ready(runtime, capsules_out, capsule_capacity, tri_verts_out, tri_vert_capacity);
    if (rc != SF2_SCENE_OK) return rc;

    /* FUN_4a48b04c */
    for (uint32_t i = 0u; i < runtime->capsule_count; ++i) {
        const Sf2ModelCapsule *cap = runtime->capsules + i;
        const Sf2SceneEdge *edge = runtime->edges + cap->edge;
        const Sf2Vec3 a = runtime->nodes[edge->end1].position;
        const Sf2Vec3 b = runtime->nodes[edge->end2].position;
        const float t1 = cap->margin1;
        const float t2 = 1.0f - cap->margin2;
        const float dx = b.x - a.x, dy = b.y - a.y, dz = b.z - a.z;
        Sf2ModelCapsuleVisual *out = capsules_out + i;
        out->p1.x = a.x + dx * t1;
        out->p1.y = a.y + dy * t1;
        out->p1.z = a.z + dz * t1;
        out->p2.x = a.x + dx * t2;
        out->p2.y = a.y + dy * t2;
        out->p2.z = a.z + dz * t2;
        out->diameter = cap->diameter;
    }

    /* FUN_4a4a8ee4: packed 2D triangle vertices */
    for (uint32_t i = 0u; i < runtime->triangle_count; ++i) {
        const Sf2ModelTriangle *tri = runtime->triangles + i;
        AHEAD(tri + 3);
        AHEAD(&runtime->nodes[tri[i + 1u < runtime->triangle_count].node1].position);
        AHEAD(&runtime->nodes[tri[i + 1u < runtime->triangle_count].node2].position);
        AHEAD(&runtime->nodes[tri[i + 1u < runtime->triangle_count].node3].position);
        const Sf2SceneNode *n1 = runtime->nodes + tri->node1, *n2 = runtime->nodes + tri->node2, *n3 = runtime->nodes + tri->node3;
        Sf2ModelVertex2D *v = tri_verts_out + (size_t)i * 3u;
        v[0].x = n1->position.x; v[0].y = n1->position.y;
        v[1].x = n2->position.x; v[1].y = n2->position.y;
        v[2].x = n3->position.x; v[2].y = n3->position.y;
    }
    return SF2_SCENE_OK;
}

Sf2SceneResult sf2_model_scene_build_visuals(
    const Sf2ModelRuntime *runtime,
    Sf2ModelCapsuleVisual *capsules_out, size_t capsule_capacity,
    Sf2ModelVertex2D *tri_verts_out, size_t tri_vert_capacity)
{
    const Sf2SceneResult rc = sf2_model_scene_build_outline(runtime, capsules_out, capsule_capacity, tri_verts_out, tri_vert_capacity);
    if (rc != SF2_SCENE_OK) return rc;

    /* FUN_4a15c780 */
    for (uint32_t i = 0u; i < runtime->capsule_count; ++i) {
        Sf2ModelCapsuleVisual *out = capsules_out + i;
        const Sf2Vec3 p1 = out->p1, p2 = out->p2;
        out->midpoint.x = p1.x + (p2.x - p1.x) * 0.5f;
        out->midpoint.y = p1.y + (p2.y - p1.y) * 0.5f;
        out->midpoint.z = p1.z + (p2.z - p1.z) * 0.5f;
        const float dy = p2.y - p1.y;
        const float dx = p2.x - p1.x;
        out->length = sqrtf(dy * dy + dx * dx);
        out->angle_deg = capsule_angle_deg(dx, dy);
    }
    return SF2_SCENE_OK;
}

Sf2SceneResult sf2_model_scene_text(
    const Sf2ModelScene *asset,
    Sf2SceneText text,
    const char **out,
    size_t *length)
{
    if (!asset || !asset->data || !out || !length) return SF2_SCENE_ARGUMENT;
    if (text.offset > asset->strings_size || text.length > asset->strings_size - text.offset)
        return SF2_SCENE_RANGE;
    *out = (const char *)(asset->data + asset->strings_offset + text.offset);
    *length = text.length;
    return SF2_SCENE_OK;
}
