#pragma once
#include "fight_view.h"

/* Other clothes on a fighter who goes on with what he does: his own model (ModelScene) with the armour and the helm of the moment takes the
 * places of the nodes both models have, and moves its own cloth by the physics of the original (0x4a49f8e8, 0x4a49d624). This is of the
 * port: in the original every change of a thing in the shop makes the fighter anew. */
class FighterSkin {
    std::vector<uint8_t> file;
    Sf2ModelScene asset{};
    Sf2ModelRuntime runtime{};
    std::vector<Sf2SceneNode> nodes;
    std::vector<Sf2SceneEdge> edges;
    std::vector<Sf2ModelCapsule> capsules;
    std::vector<Sf2ModelTriangle> triangles;
    std::vector<Sf2ScenePair> pairs;
    std::vector<uint32_t> from;                             /* the node of the fighter with the same name + 1, 0: none */
    Sf2ModelPhysics physics{};

    void follow(const Sf2ModelRuntime &other) {
        for (uint32_t i = 0; i < runtime.node_count; ++i)
            if (from[i]) { nodes[i].position = other.nodes[from[i] - 1u].position; nodes[i].previous = other.nodes[from[i] - 1u].previous; }
    }

public:
    Visuals visuals;
    bool on = false;
    const Sf2ModelRuntime &shape() const { return runtime; }

    void take_off() {
        on = false;
        *this = FighterSkin{};
    }
    /* names: skeleton, weapon, armour, helm. */
    bool put_on(const char *const names[4], const Sf2FightFighter &fighter) {
        take_off();
        if (!join_models(names, file) || sf2_model_scene_open(&asset, file.data(), file.size()) != SF2_SCENE_OK) return false;
        nodes.resize(asset.node_count);
        edges.resize(asset.edge_count);
        capsules.resize(asset.capsule_count);
        triangles.resize(asset.triangle_count);
        pairs.resize(asset.node_count);
        if (sf2_model_scene_build(&asset, &runtime, nodes.data(), nodes.size(), edges.data(), edges.size(), capsules.data(), capsules.size(), triangles.data(), triangles.size(),
                                  pairs.data(), pairs.size(), nullptr) != SF2_SCENE_OK) return false;
        const Sf2ModelRuntime &other = fighter.runtime;
        from.assign(asset.node_count, 0u);
        for (uint32_t i = 0; i < asset.node_count; ++i) {
            const char *mine = nullptr, *his = nullptr;
            size_t length = 0, his_length = 0;
            if (sf2_model_scene_text(&asset, nodes[i].name, &mine, &length) != SF2_SCENE_OK) return false;
            /* The skeleton comes first in every model: the same number, then the rest. */
            for (uint32_t k = 0; k < other.node_count && !from[i]; ++k) {
                const uint32_t n = (i + k) % other.node_count;
                if (sf2_model_scene_text(other.asset, other.nodes[n].name, &his, &his_length) == SF2_SCENE_OK && length == his_length && !std::memcmp(mine, his, length)) from[i] = n + 1u;
            }
        }
        /* The cloth that only this thing has starts where the body is and hangs down before it is seen. */
        physics = fighter.model.physics;
        const uint32_t middle = runtime.primary_node;
        if (middle >= runtime.node_count || other.primary_node >= other.node_count) return false;
        if (sf2_model_scene_shift(&runtime, other.nodes[other.primary_node].position, SF2_MODEL_NODE_NONE) != SF2_SCENE_OK) return false;
        visuals.capsules.resize(runtime.capsule_count);
        visuals.triangles.resize(static_cast<size_t>(runtime.triangle_count) * 3u);
        on = true;
        for (unsigned i = 0; i < 40u && on; ++i) step(other);
        return on;
    }
    /* Shift cloth along with a re-anchored standing fighter so it does not snap. */
    void shift(float dx) {
        if (!on) return;
        (void)sf2_model_scene_translate(&runtime, {dx, 0.0f, 0.0f});
        (void)sf2_model_scene_sync_previous(&runtime);
    }
    /* After a frame of the fighter. */
    void step(const Sf2ModelRuntime &other) {
        if (!on) return;
        follow(other);
        if (sf2_model_scene_physics_step(&runtime, &physics) != SF2_SCENE_OK) { on = false; return; }
        follow(other);
        on = sf2_model_scene_update_com(&runtime) == SF2_SCENE_OK && sf2_model_scene_update_macros(&runtime) == SF2_SCENE_OK &&
            sf2_model_scene_build_visuals(&runtime, visuals.capsules.data(), visuals.capsules.size(), visuals.triangles.data(), visuals.triangles.size()) == SF2_SCENE_OK;
    }
};
