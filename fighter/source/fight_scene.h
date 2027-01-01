#pragma once
#include "battle_data.h"
#include "hud_texture.h"
#include "sf2/fight_arrow.h"
#include "sf2/scene_effects.h"
#include <algorithm>
#include <array>
#include <cstring>
#include <vector>

/* The location of the battle and the camera over it. The state is sf2_fight_camera_*,
 * checked against 0x4a3f0938; the pictures come from the nodes of the original loader. The beams of
 * light, the birds and the leaves are sf2_scene_picture_*, sf2_scene_sequence_* and sf2_scene_particles_*, checked against 0x4a42c83c. */
class FightScene {
    static constexpr unsigned kTextures = 24, kMovers = 32, kEmitters = 8, kSequences = 16; /* at most, of any location (castle_and_bridge and the place of the Wasp: 10 sprite animations) */
    HudTexture textures[kTextures], leaf, pointer;
    Sf2ScenePicture movers[kMovers]{};
    Sf2SceneParticleRules rules[kEmitters]{};
    Sf2SceneParticles emitters[kEmitters]{};
    Sf2SceneSequence sequences[kSequences]{};
    int8_t sequence_of[kMovers]{};                      /* -1: a picture of its own */
    std::vector<Sf2SceneParticle> leaves;               /* of all emitters, taken with the location */
    uint32_t room[kEmitters]{};
    uint64_t random = 0;

public:
    const SceneSpec *spec = nullptr;
    Sf2FightScene scene{};
    uint32_t outside = 0;                               /* bytes of its pictures without room in VRAM */

    /* From the space of a layer (or of the models) to the screen. */
    struct View {
        float x, y, scale;
        const SceneSpec *spec;
        float px(float at) const { return x + at * scale; }
        float py(float at) const { return y - at * scale; }
        /* Model coordinates: X from the left end of the location, Y down from the floor line. */
        float model_x(float at) const { return px(at - spec->width * 0.5f); }
        float model_y(float at) const { return py(spec->floor - spec->height * 0.5f - at); }
    };

    /* pictures false: only the measures, for a fighter that stands on another screen. */
    bool load(const SceneSpec &chosen, bool pictures = true) {
        spec = &chosen;
        const uint32_t before = HudTexture::slow;
        if (spec->texture_count > kTextures || spec->mover_count > kMovers || spec->emitter_count > kEmitters || spec->sequence_count > kSequences) return false;
        /* Pictures that are only drawn at less than 3/4 of their size (240 / 512 of it here, the far layer
         * never scales) leave out their first level: the second one is nearer to the pixels of the screen. */
        /* The largest first: VRAM is two banks of 3 MB, and small pictures in both leave no room for one of 1.4 MB. */
        std::array<uint8_t, kTextures> order{};
        for (unsigned i = 0; i < spec->texture_count; ++i) order[i] = static_cast<uint8_t>(i);
        std::stable_sort(order.begin(), order.begin() + spec->texture_count, [&](uint8_t a, uint8_t b) { return spec->textures[a].bytes > spec->textures[b].bytes; });
        for (unsigned n = 0; pictures && n < spec->texture_count; ++n) {
            const unsigned i = order[n];
            bool small = true;
            for (uint32_t k = 0; k < spec->picture_count; ++k)
                if (const ScenePicture &p = spec->pictures[k]; p.texture == static_cast<int32_t>(i)) small = small && p.scale_y * 240.0f / spec->height < 0.75f;
            if (!textures[i].load(spec->textures[i], true, small ? 1 : 0)) return false;
        }
        outside = HudTexture::slow - before;
        uint32_t all = 0;
        for (uint32_t i = 0; i < spec->emitter_count; ++i) {
            static_assert(sizeof(rules[0]) == sizeof(SceneEmitter::words), "words of a particle file");
            std::memcpy(&rules[i], spec->emitters[i].words, sizeof(rules[i]));
            /* Born at a steady rate, so no more than this many live at once. */
            const float most = rules[i].rate * (rules[i].life[0] + rules[i].life[1]) + 6.0f;
            room[i] = most < static_cast<float>(rules[i].capacity) ? static_cast<uint32_t>(most) : rules[i].capacity;
            all += room[i];
        }
        leaves.assign(all, Sf2SceneParticle{});
        if (pictures && ((spec->emitter_count && !leaf.load(*spec->emitter_texture)) || !g_assets || !pointer.load(g_assets->arrow_texture))) return false;
        sf2_fight_scene_init(&scene, spec->width, spec->height, spec->floor, 400.0f, 240.0f);
        return true;
    }
    void destroy() { for (auto &t : textures) t.destroy(); leaf.destroy(); pointer.destroy(); }

    /* The location is built again for every fight. seed: of rand, the original takes the clock. */
    void restart(uint64_t seed) {
        random = seed;
        for (uint32_t i = 0; i < spec->mover_count; ++i) {
            const SceneMover &m = spec->movers[i];
            Sf2ScenePicture &p = movers[i];
            p = Sf2ScenePicture{};
            Sf2SceneTrack *const tracks[4] = {&p.across, &p.up, &p.turn, &p.opacity};
            for (unsigned k = 0; k < 4; ++k) *tracks[k] = {spec->points + m.tracks[k].first, m.tracks[k].count, m.tracks[k].at, m.tracks[k].time};
            p.speed_x = m.speed[0]; p.speed_y = m.speed[1];
            p.base_x = p.x = m.base[0]; p.base_y = p.y = m.base[1];
            p.bounds_x = m.bounds[0]; p.bounds_y = m.bounds[1];
            p.alpha = 255u;
        }
        for (auto &one : sequence_of) one = -1;
        for (uint32_t i = 0; i < spec->sequence_count; ++i) {
            const SceneSequence &q = spec->sequences[i];
            sequence_of[q.mover] = static_cast<int8_t>(i);
            sf2_scene_sequence_init(&sequences[i], q.count, q.speed, q.offset, q.pause);
            sequences[i].place = movers[q.mover];
        }
        Sf2SceneParticle *at = leaves.data();
        for (uint32_t i = 0; i < spec->emitter_count; at += room[i++]) sf2_scene_particles_init(&emitters[i], &rules[i], at, room[i]);
        /* The first update of a particle file is worth 151 (it begins grown), 180 ms of an Old 3DS: it is done here, while the fight is loaded, and
         * the first frame of the fight finds it done. */
        for (uint32_t i = 0; i < spec->emitter_count; ++i) sf2_scene_particles_update(&emitters[i], 1.0f, &random);
        grown = true;
    }
    bool grown = false;

    /* 4a3f0cc8, in every frame of the fight. factor: 0x4a8f414c, 1 at full speed. */
    void update(uint32_t factor) {
        const float frames = 1.0f / static_cast<float>(factor ? factor : 1u);
        for (uint32_t i = 0; i < spec->emitter_count && !grown; ++i) sf2_scene_particles_update(&emitters[i], frames, &random);
        grown = false;
        for (uint32_t i = 0; i < spec->mover_count; ++i)
            if (sequence_of[i] < 0) sf2_scene_picture_update(&movers[i], frames);
        for (uint32_t i = 0; i < spec->sequence_count; ++i) sf2_scene_sequence_update(&sequences[i], frames);
    }
    uint32_t living() const {
        uint32_t n = 0;
        for (uint32_t i = 0; i < spec->emitter_count; ++i) n += emitters[i].count;
        return n;
    }

    /* depth: shift of this eye for the farthest layer, in pixels. */
    View view(const Sf2FightCamera &camera, const SceneLayer &layer, float depth) const {
        Sf2FightLayerPlace place;
        sf2_fight_camera_layer(&camera, &scene, layer.factor, layer.scales, &place);
        return {200.0f + camera.shake_x + place.x * scene.unit + depth * (1.0f - layer.factor),
                120.0f - camera.shake_y - place.y * scene.unit, place.scale * scene.unit, spec};
    }

    /* The top of the opaque ground (the coloured rectangle of the last layer under the whole location): nothing behind it is seen. */
    float ground(const View &v, const SceneLayer &layer) const {
        for (uint32_t i = layer.first; i < layer.first + layer.count; ++i)
            if (const ScenePicture &p = spec->pictures[i]; p.texture < 0 && p.y < 0.0f && p.scale_x >= spec->width)     /* not a wall or the ceiling */
                return v.py(p.y + p.scale_y * 0.5f) + 1.0f;
        return 240.0f;
    }

    /* first: the first layer. Its pictures that hide everything are written without blending. */
    void draw(const View &v, const SceneLayer &layer, float bottom, float ground, bool first) const {
        const uint32_t opaque = first ? std::min(spec->opaque, layer.count) : 0u;
        if (opaque) {
            blend(GPU_ONE, GPU_ZERO);
            pictures(v, layer.first, layer.first + opaque, bottom, ground);
            blend(GPU_SRC_ALPHA, GPU_ONE_MINUS_SRC_ALPHA);
        }
        pictures(v, layer.first + opaque, layer.first + layer.count, bottom, ground);
    }

    /* The particles of a layer stand over its pictures and under the fighters. Nothing below bottom is seen. */
    void draw_leaves(const View &v, const SceneLayer &layer, float bottom) const {
        for (uint32_t e = layer.emitter; e < layer.emitter + layer.emitters; ++e) {
            const Sf2SceneParticles &all = emitters[e];
            const SceneEmitterLook &look = spec->looks[e];
            const float *const c = rules[e].start_colour, *const d = rules[e].end_colour;
            /* Multiplied by their colour only when they have one: the usual tint of citro2d leaves it out. */
            const bool coloured = look.blend || c[0] + c[1] + c[2] < 3.0f || d[0] + d[1] + d[2] < 3.0f;
            /* 1 added, 2 added but not over itself, 3 DST_ALPHA / ONE_MINUS_SRC_ALPHA of the original: a screen without alpha has 1 there */
            if (look.blend) blend(look.blend == 1u || look.blend == 3u ? GPU_ONE : GPU_ONE_MINUS_SRC_COLOR, look.blend == 3u ? GPU_ONE_MINUS_SRC_ALPHA : GPU_ONE);
            if (coloured) C2D_SetTintMode(C2D_TintMult);
            for (uint32_t i = 0; i < all.count; ++i) {
                const Sf2SceneParticle &p = all.particles[i];
                const float size = p.size * v.scale;
                const float x = v.px(spec->emitters[e].x + p.x + p.shift_x), y = v.py(spec->emitters[e].y + p.y + p.shift_y);
                if (x + size < 0.0f || x - size > 400.0f || y + size < 0.0f || y - size > bottom) continue;
                C2D_ImageTint tint;
                for (auto &corner : tint.corners) corner = {C2D_Color32(p.shown[0], p.shown[1], p.shown[2], p.shown[3]), coloured ? 1.0f : 0.0f};
                leaf.draw_turned(look.x, look.y, look.width, look.height, false, x, y, size, size, -p.angle,
                                 (p.shown[0] & p.shown[1] & p.shown[2] & p.shown[3]) == 255u ? nullptr : &tint);
            }
            if (coloured) C2D_SetTintMode(C2D_TintSolid);
            if (look.blend) blend(GPU_SRC_ALPHA, GPU_ONE_MINUS_SRC_ALPHA);
        }
    }

    /* The arrow under the player stands over everything in the location and does not change its size. */
    void draw_arrow(const Sf2FightArrow &arrow, const Sf2FightCamera &camera) const {
        if (!arrow.alpha || !arrow.frame || !g_assets) return;
        const HudPart &ap = g_assets->arrow_part;
        const float x = 200.0f + camera.shake_x + arrow.x * scene.unit, y = 120.0f - camera.shake_y - arrow.y * scene.unit;
        C2D_ImageTint tint;
        C2D_AlphaImageTint(&tint, static_cast<float>(arrow.alpha) / 255.0f);
        pointer.draw_turned(ap.x, ap.y, ap.width, ap.height, false, x, y, ap.width * scene.unit,
                            ap.height * scene.unit, 0.0f, &tint);
    }

private:
    static void blend(GPU_BLENDFACTOR from, GPU_BLENDFACTOR to) {
        C2D_Flush();
        C3D_AlphaBlend(GPU_BLEND_ADD, GPU_BLEND_ADD, from, to, from, to);
    }

    /* Which picture of a row its clock shows. 4a18a7a0 turns that clock round for ever (one more frame than the row, then Pause; q.at and q.rest are
     * those of the ARM code), but as read it never begins the CCAnimate 4a01bc90 again: q.shown stays at the last picture after the first
     * row. In the game the user has seen the fires of burning_town burn on (23 December 2026), and a Pause between rows says the same, so the
     * picture follows the clock. In the Pause the last one stays. */
    static uint32_t turn(const Sf2SceneSequence &q) {
        if (q.count < 2u || q.rest > 0.0f) return q.shown;
        const auto at = static_cast<uint32_t>(std::max(q.at, 0.0f) * static_cast<float>(q.count) / std::max(q.length - 1.0f, 1.0f));
        return std::min(at, q.count - 1u);
    }

    /* The picture of a row that is on now. A frame kept by the box of its pixels (left, top inside its source picture: bridge_reflection
     * of ZONE_3) stands where it stands in the whole one; a whole frame has left = top = 0 and its own size, so nothing moves. */
    void bird(const View &v, const ScenePicture &p, const Sf2SceneSequence &q, float ground) const {
        const HudPart &part = spec->parts[p.texture][p.part + turn(q)];
        const float sx = p.scale_x * v.scale, sy = p.scale_y * v.scale, w = part.width * sx, h = part.height * sy;
        const float x = v.px(q.place.x) + (part.left + part.width * 0.5f - part.source_width * 0.5f) * sx;
        const float y = v.py(q.place.y) + (part.top + part.height * 0.5f - part.source_height * 0.5f) * sy;
        if (!q.place.alpha || x + w * 0.5f < 0.0f || x - w * 0.5f > 400.0f || y + h * 0.5f < 0.0f) return;
        textures[p.texture].draw_pixels(part, x, y, w, h, ground);
    }

    /* A moving picture, strip by strip without the empty columns: the same pixels as the whole one. */
    void beam(const View &v, const ScenePicture &p, float ground) const {
        const Sf2ScenePicture &m = movers[p.mover];
        const SceneMover &mover = spec->movers[p.mover];
        const HudPart &part = spec->parts[p.texture][p.part];
        if (!m.alpha) return;
        const float sx = p.scale_x * v.scale, sy = p.scale_y * v.scale;
        const HudTexture &texture = textures[p.texture];
        const float left = v.px(m.x) - part.width * sx * 0.5f, top = v.py(m.y) - part.height * sy * 0.5f;
        C2D_ImageTint tint;
        for (auto &corner : tint.corners) corner = {C2D_Color32(p.red, p.green, p.blue, static_cast<u8>(m.alpha)), 0.0f};
        for (uint32_t i = mover.strip; i < mover.strip + mover.strips; ++i) {
            const SceneStrip &s = spec->strips[i];
            const float x = left + s.left * sx, y = top + s.y * sy, w = (s.right - s.left) * sx, h = s.height * sy;
            if (s.right <= s.left || x + w < 0.0f || x > 400.0f || y + h < 0.0f || y >= ground) continue;
            texture.draw_corner(part.x + s.left, part.y + s.y, s.right - s.left, s.height, x, y, sx, sy, &tint);
        }
    }

    void pictures(const View &v, uint32_t from, uint32_t to, float bottom, float ground) const {
        for (uint32_t i = from; i < to; ++i) {
            const ScenePicture &p = spec->pictures[i];
            if (p.mover >= 0) {
                if (const int at = sequence_of[p.mover]; at >= 0) bird(v, p, sequences[at], ground);
                else beam(v, p, ground);
                continue;
            }
            if (p.texture < 0) {
                const float w = p.scale_x * v.scale, h = p.scale_y * v.scale;
                C2D_DrawRectSolid(v.px(p.x) - w * 0.5f, v.py(p.y) - h * 0.5f, 0.0f, w, h, C2D_Color32(p.red, p.green, p.blue, 255));
                continue;
            }
            const HudPart &part = spec->parts[p.texture][p.part];
            const float w = part.width * p.scale_x * v.scale, x = v.px(p.x);
            if (x + w * 0.5f < 0.0f || x - w * 0.5f > 400.0f) continue;
            textures[p.texture].draw_pixels(part, x, v.py(p.y), w, part.height * p.scale_y * v.scale, bottom);
        }
    }
};
