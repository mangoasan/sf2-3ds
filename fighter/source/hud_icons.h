#pragma once
#include <cstring>
#include "hud_texture.h"
#include "sf2/fight_triggers.h"
#include "ui.h"

/* Icons of the perks that act on a fighter (docs/FIGHT_TRIGGERS.md): 0x4a3f6758 puts the first one at -292 or 292, 200 under the top; the
 * others stand 60 nearer to the middle (0x4a3f76e4) and slide there by 10 a frame (0x4a3f738c). The pictures of 95 x 95 have the scale 0.58
 * (0x4a3f5e90). They come in 60 frames, go in 30 and grow to 1.75 in 15 frames and back in 30 at every pulse (0x4a3f63e4).
 * ShowExpiration: expiration.png, a black square, covers with half of the opacity the part of the time that is over, clockwise from the top
 * (0x4a3f738c, 0x4a19489c, 0x4a194920). */
class HudIcons {
    static constexpr unsigned kMost = 8;
    static constexpr float kFirst = 292.0f, kDown = -200.0f, kStep = 60.0f, kSlide = 10.0f, kScale = 0.58f;
    struct Shown { const char *perk = nullptr, *image = nullptr; float place = 0.0f; unsigned age = 0, pulse = 0; uint32_t pulses = 0; bool seen = false; };
    ui::Atlas pictures;
    Shown shown[2][kMost]{};
    Sf2FightIcon icons[2][kMost]{};
    unsigned count[2] = {0, 0};

    Shown *find(unsigned side, const Sf2FightIcon &icon) {
        Shown *free = nullptr;
        for (Shown &s : shown[side]) {
            if (s.perk && !std::strcmp(s.perk, icon.perk) && !std::strcmp(s.image, icon.image)) return &s;
            if (!s.perk && !free) free = &s;
        }
        return free;
    }
    /* Of expiration.png only the black square is there, without its 2 pixels of shadow. part: 0 to 1. */
    static void expired(const ui::View &v, float x, float y, float size, float part, float alpha) {
        if (part <= 0.0f || alpha <= 0.0f) return;
        const float half = 43.0f * size * v.unit, cx = v.x + x * v.unit, cy = v.y - y * v.unit, end = std::min(1.0f, part) * 2.0f * float(M_PI);
        const u32 black = C2D_Color32(0, 0, 0, static_cast<u8>(127.0f * std::min(1.0f, alpha)));
        const auto edge = [&](float angle, float out[2]) {
            const float s = std::sin(angle), c = std::cos(angle), k = half / std::max(std::fabs(s), std::fabs(c));
            out[0] = cx + s * k;
            out[1] = cy - c * k;
        };
        float from[2], to[2];
        edge(0.0f, from);
        for (float corner = 0.25f * float(M_PI), at = 0.0f; at < end; corner += 0.5f * float(M_PI)) {
            at = std::min(corner, end);
            edge(at, to);
            C2D_DrawTriangle(cx, cy, black, from[0], from[1], black, to[0], to[1], black, 0.0f);
            from[0] = to[0];
            from[1] = to[1];
        }
    }
    static float grown(unsigned frames) {                   /* since the pulse began */
        if (frames >= 45u) return 1.0f;
        return frames < 15u ? 1.0f + 0.75f * static_cast<float>(frames) / 15.0f : 1.75f - 0.75f * static_cast<float>(frames - 15u) / 30.0f;
    }

public:
    bool load() { return pictures.load("romfs:/ui/fight_perks.sf2", true); }
    void destroy() { pictures.destroy(); reset(); }
    void reset() {
        for (auto &side : shown) for (Shown &s : side) s = Shown{};
        count[0] = count[1] = 0;
    }

    /* Once after every frame of the fight. */
    void update(const Sf2FightSession &session) {
        for (unsigned side = 0; side < 2; ++side) {
            count[side] = sf2_fight_session_icons(&session, side, icons[side], kMost);
            for (Shown &s : shown[side]) s.seen = false;
            for (unsigned i = 0; i < count[side]; ++i) {
                Shown *s = find(side, icons[side][i]);
                if (!s) continue;
                const float to = kStep * static_cast<float>(i);
                if (!s->perk) { *s = Shown{}; s->perk = icons[side][i].perk; s->image = icons[side][i].image; s->place = to; }
                s->seen = true;
                s->place += std::clamp(to - s->place, -kSlide, kSlide);
                ++s->age;
                ++s->pulse;
                if (s->pulses != icons[side][i].pulses) { s->pulses = icons[side][i].pulses; s->pulse = 0; }
            }
            for (Shown &s : shown[side]) if (!s.seen) s = Shown{};
        }
    }
    void draw() const {
        const ui::View top = {200.0f, 0.0f, kHudUnit};
        for (unsigned side = 0; side < 2; ++side)
            for (unsigned i = 0; i < count[side]; ++i) {
                const Sf2FightIcon &icon = icons[side][i];
                const Shown *s = nullptr;
                for (const Shown &one : shown[side]) if (one.perk && !std::strcmp(one.perk, icon.perk) && !std::strcmp(one.image, icon.image)) s = &one;
                if (!s) continue;
                const float come = std::min(1.0f, static_cast<float>(s->age) / 60.0f), go = icon.gone ? 1.0f - static_cast<float>(icon.gone) / static_cast<float>(SF2_FIGHT_ICON_FADE) : 1.0f;
                const float x = (side ? 1.0f : -1.0f) * (kFirst - s->place), size = kScale * grown(s->pulse);
                pictures.draw(top, icon.image, x, kDown, size, come * std::max(0.0f, go));
                if (icon.show_expiration && icon.frames) expired(top, x, kDown, size, static_cast<float>(icon.elapsed) / static_cast<float>(icon.frames), come * std::max(0.0f, go));
            }
    }
};
