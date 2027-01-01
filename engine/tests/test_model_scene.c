#include "sf2/model_scene.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    int creates;
    int releases;
    int last_running;
    int fail_create;
    float last_scale;
    char last_path[64];
} TestAdapterState;

static int test_create_sprite(void *ctx, const char *path, float scale)
{
    TestAdapterState *s = (TestAdapterState *)ctx;
    s->creates += 1;
    s->last_scale = scale;
    strncpy(s->last_path, path, sizeof(s->last_path) - 1u);
    s->last_path[sizeof(s->last_path) - 1u] = '\0';
    return s->fail_create ? -1 : 0;
}

static void test_release_sprite(void *ctx, int is_running)
{
    TestAdapterState *s = (TestAdapterState *)ctx;
    s->releases += 1;
    s->last_running = is_running;
}

static uint32_t next_u32(uint32_t *state)
{
    uint32_t x = *state;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    *state = x;
    return x;
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    FILE *f = fopen(argv[1], "rb");
    assert(f != NULL);
    assert(fseek(f, 0, SEEK_END) == 0);
    long sz = ftell(f);
    assert(sz > 0);
    assert(fseek(f, 0, SEEK_SET) == 0);
    uint8_t *buf = (uint8_t *)malloc((size_t)sz + 1u);
    assert(buf != NULL);
    assert(fread(buf + 1u, 1u, (size_t)sz, f) == (size_t)sz);
    fclose(f);

    /* Argument checks */
    Sf2ModelScene asset;
    assert(sf2_model_scene_open(NULL, buf + 1u, (size_t)sz) == SF2_SCENE_ARGUMENT);
    assert(sf2_model_scene_open(&asset, NULL, (size_t)sz) == SF2_SCENE_ARGUMENT);
    assert(sf2_model_scene_open(&asset, buf + 1u, 0u) == SF2_SCENE_FORMAT);
    assert(sf2_model_scene_open(&asset, buf + 1u, (size_t)sz - 1u) == SF2_SCENE_FORMAT);

    /* Unaligned open */
    assert(sf2_model_scene_open(&asset, buf + 1u, (size_t)sz) == SF2_SCENE_OK);
    assert(asset.node_count > 67u);
    assert(asset.skeleton_node_count == 67u);
    assert(asset.capsule_count > 0u);
    assert(asset.triangle_count > 0u);
    assert(asset.primary_node < asset.node_count);

    Sf2SceneNode *nodes = (Sf2SceneNode *)calloc(asset.node_count, sizeof(*nodes));
    Sf2SceneEdge *edges = (Sf2SceneEdge *)calloc(asset.edge_count, sizeof(*edges));
    Sf2ModelCapsule *caps = (Sf2ModelCapsule *)calloc(asset.capsule_count, sizeof(*caps));
    Sf2ModelTriangle *tris = (Sf2ModelTriangle *)calloc(asset.triangle_count, sizeof(*tris));
    Sf2ScenePair *pairs = (Sf2ScenePair *)calloc(asset.node_count, sizeof(*pairs));
    Sf2ModelCapsuleVisual *cap_vis = (Sf2ModelCapsuleVisual *)calloc(asset.capsule_count, sizeof(*cap_vis));
    Sf2ModelVertex2D *tri_verts = (Sf2ModelVertex2D *)calloc((size_t)asset.triangle_count * 3u, sizeof(*tri_verts));
    assert(nodes && edges && caps && tris && pairs && cap_vis && tri_verts);

    Sf2ModelRuntime rt;
    TestAdapterState adapter_state;
    memset(&adapter_state, 0, sizeof(adapter_state));
    Sf2ModelSpriteAdapter adapter = {&adapter_state, test_create_sprite, test_release_sprite};

    /* Capacity and argument checks */
    assert(sf2_model_scene_build(NULL, &rt, nodes, asset.node_count, edges, asset.edge_count,
        caps, asset.capsule_count, tris, asset.triangle_count, pairs, asset.node_count, &adapter) == SF2_SCENE_ARGUMENT);
    assert(sf2_model_scene_build(&asset, &rt, nodes, asset.node_count - 1u, edges, asset.edge_count,
        caps, asset.capsule_count, tris, asset.triangle_count, pairs, asset.node_count, &adapter) == SF2_SCENE_CAPACITY);
    assert(sf2_model_scene_build(&asset, &rt, nodes, asset.node_count, edges, asset.edge_count,
        caps, asset.capsule_count - 1u, tris, asset.triangle_count, pairs, asset.node_count, &adapter) == SF2_SCENE_CAPACITY);
    assert(sf2_model_scene_build(&asset, &rt, nodes, asset.node_count, edges, asset.edge_count,
        caps, asset.capsule_count, tris, asset.triangle_count - 1u, pairs, asset.node_count, &adapter) == SF2_SCENE_CAPACITY);
    assert(sf2_model_scene_build(&asset, &rt, nodes, asset.node_count, edges, asset.edge_count,
        caps, asset.capsule_count, tris, asset.triangle_count, pairs, 0u, &adapter) == SF2_SCENE_CAPACITY);
    assert(adapter_state.creates == 0);

    /* Adapter failure rejects build cleanly */
    adapter_state.fail_create = 1;
    assert(sf2_model_scene_build(&asset, &rt, nodes, asset.node_count, edges, asset.edge_count,
        caps, asset.capsule_count, tris, asset.triangle_count, pairs, asset.node_count, &adapter) == SF2_SCENE_FORMAT);
    assert(adapter_state.creates == 1);
    adapter_state.fail_create = 0;

    /* Create -> shift -> physics -> COM -> macros -> visuals -> destroy -> recreate cycle */
    for (int cycle = 0; cycle < 3; ++cycle) {
        assert(sf2_model_scene_build(&asset, &rt, nodes, asset.node_count, edges, asset.edge_count,
            caps, asset.capsule_count, tris, asset.triangle_count, pairs, asset.node_count, &adapter) == SF2_SCENE_OK);
        assert(strcmp(adapter_state.last_path, "textures/misc/pixel.png") == 0);
        assert(adapter_state.last_scale == 10.0f);
        assert(rt.pixel_sprite_retained == 1u);

        Sf2Vec3 target = {200.0f, -150.0f, 0.0f};
        assert(sf2_model_scene_shift(&rt, target, SF2_MODEL_NODE_NONE) == SF2_SCENE_OK);
        assert(sf2_model_scene_shift(&rt, target, asset.node_count) == SF2_SCENE_RANGE);
        assert(sf2_model_scene_sync_previous(&rt) == SF2_SCENE_OK);

        Sf2ModelPhysics phys;
        memset(&phys, 0, sizeof(phys));
        phys.gravitation = 0.4f;
        phys.friction = 0.2f;
        phys.iterations = 2;
        phys.left_wall = -400.0f;
        phys.right_wall = 400.0f;
        phys.time_scale = 0u;
        assert(sf2_model_scene_physics_step(&rt, &phys) == SF2_SCENE_RANGE);
        phys.time_scale = 1u;
        assert(sf2_model_scene_physics_step(&rt, &phys) == SF2_SCENE_OK);
        assert(sf2_model_scene_update_com(&rt) == SF2_SCENE_OK);
        assert(sf2_model_scene_update_macros(&rt) == SF2_SCENE_OK);

        assert(sf2_model_scene_build_visuals(&rt, cap_vis, asset.capsule_count - 1u,
            tri_verts, (size_t)asset.triangle_count * 3u) == SF2_SCENE_CAPACITY);
        assert(sf2_model_scene_build_visuals(&rt, cap_vis, asset.capsule_count,
            tri_verts, (size_t)asset.triangle_count * 3u - 1u) == SF2_SCENE_CAPACITY);
        assert(sf2_model_scene_build_visuals(&rt, cap_vis, asset.capsule_count,
            tri_verts, (size_t)asset.triangle_count * 3u) == SF2_SCENE_OK);

        if (cycle == 1) {
            rt.pixel_sprite_running = 1u;
            assert(sf2_model_scene_destroy(&rt, &adapter) == SF2_SCENE_OK);
            assert(rt.pixel_sprite_retained == 1u);
            assert(adapter_state.last_running == 1);
            rt.pixel_sprite_running = 0u;
            assert(sf2_model_scene_destroy(&rt, &adapter) == SF2_SCENE_OK);
            assert(rt.pixel_sprite_retained == 0u);
        } else {
            assert(sf2_model_scene_destroy(&rt, &adapter) == SF2_SCENE_OK);
            assert(rt.pixel_sprite_retained == 0u);
        }
        assert(rt.node_count == 0u && rt.asset == NULL);
    }

    /* Deterministic corruption fuzzing on SFM1 open */
    uint8_t *mut = (uint8_t *)malloc((size_t)sz);
    assert(mut != NULL);
    uint32_t rng = 0x5f201938u;
    for (int i = 0; i < 4000; ++i) {
        memcpy(mut, buf + 1u, (size_t)sz);
        size_t pos = (size_t)(next_u32(&rng) % (uint32_t)sz);
        mut[pos] ^= (uint8_t)(1u + (next_u32(&rng) & 0xfeu));
        Sf2ModelScene tmp;
        Sf2SceneResult r = sf2_model_scene_open(&tmp, mut, (size_t)sz);
        if (r != SF2_SCENE_OK) {
            assert(tmp.data == NULL && tmp.node_count == 0u);
        }
    }
    free(mut);
    free(tri_verts);
    free(cap_vis);
    free(pairs);
    free(tris);
    free(caps);
    free(edges);
    free(nodes);
    free(buf);
    return 0;
}
