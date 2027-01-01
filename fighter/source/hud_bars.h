#pragma once
#include <citro2d.h>
#include <cstdio>
#include <cstring>
#include <vector>
#include "asset_tables.h"
#include "data_file.h"
#include "hud_texture.h"
#include "sf2/fight_bars.h"

/* PICA200 adapter for the two health bars. The state of each bar (health, trail,
 * delay, children) is sf2_fight_bar_*, checked against 0x4a3fddf0; this file only
 * draws it with the original pixels of HealthBar_Empty/Full/Hit.png.
 *
 * Bar space is that of the original node (Y up, origin at the centre of
 * HealthBar_Empty.png, anchor 0.5). A child column is stretched to scale_x and
 * sheared by the slope of the bar, as 0x4a02855c does. The place on the screen is
 * sf2_fight_panel_bar (0x4a4011a8); the second bar is mirrored (scale X -1). */
class HudBars {
    C3D_Tex texture{};
    bool ready = false;

    C2D_Image image(const BarFrame &f, Tex3DS_SubTexture &sub, bool column) const {
        const HudTextureSpec &bt = g_assets->bar_texture;
        /* A 1 pixel column is sampled at the centre of its texel only. */
        const float left = column ? (float(f.x) + 0.5f) / bt.width : float(f.x) / bt.width;
        const float right = column ? left : float(f.x + f.width) / bt.width;
        sub = {f.width, f.height, left, 1.0f - float(f.y) / bt.height, right, 1.0f - float(f.y + f.height) / bt.height};
        return C2D_Image{const_cast<C3D_Tex *>(&texture), &sub};
    }

public:
    float slope = 0.0f;

    bool load() {
        if (!g_assets || g_assets->bar_frame_count < 3u) return false;
        const HudTextureSpec &bt = g_assets->bar_texture;
        const uint32_t slope_bits = SF2_FIGHT_BAR_SLOPE_BITS;
        std::memcpy(&slope, &slope_bits, sizeof(slope));
        std::vector<uint8_t> raw(bt.bytes);
        FILE *f = GameFiles::open(bt.file);
        if (!f) return false;
        const bool read = std::fread(raw.data(), 1, raw.size(), f) == raw.size() && std::fgetc(f) == EOF;
        std::fclose(f);
        if (!read) return false;
        const uint32_t crc = sf2_data_crc32(0u, raw.data(), raw.size());
        if (crc != bt.crc || !C3D_TexInit(&texture, bt.width, bt.height, GPU_RGBA8)) return false;
        C3D_TexUpload(&texture, raw.data());
        C3D_TexSetFilter(&texture, GPU_LINEAR, GPU_LINEAR);
        C3D_TexSetWrap(&texture, GPU_CLAMP_TO_EDGE, GPU_CLAMP_TO_EDGE);
        ready = true;
        return true;
    }

    void destroy() { if (ready) C3D_TexDelete(&texture); ready = false; }

    /* side 0: the left bar, its fixed end on the right; side 1 mirrored. */
    void draw(const Sf2FightBar &bar, unsigned side) const {
        if (!ready || !g_assets) return;
        const BarFrame &empty = g_assets->bar_frames[0], &full = g_assets->bar_frames[1], &hit = g_assets->bar_frames[2];
        Sf2FightPlace place;
        sf2_fight_panel_bar(side, empty.width, empty.height, nullptr, &place);
        C3D_Mtx saved;
        C2D_ViewSave(&saved);
        C2D_ViewTranslate(hud_x(place.x), hud_y(place.y));
        C2D_ViewScale(place.scale_x * kHudUnit, -place.scale_y * kHudUnit);          /* bar space: Y up */
        Tex3DS_SubTexture sub;
        /* A negative scale flips the texture in its own rectangle: row 0 ends up on top in bar space. */
        C2D_DrawImageAt(image(empty, sub, false), -empty.width * 0.5f, -empty.height * 0.5f, 0.0f, nullptr, 1.0f, -1.0f);
        /* Child 0 (trail) is under child 1 (health): the order they were added in. */
        const Sf2FightBarChild *children[2] = {&bar.trail, &bar.full};
        const BarFrame *frames[2] = {&hit, &full};
        for (unsigned k = 0; k < 2; ++k) {
            const Sf2FightBarChild &c = *children[k];
            if (!c.visible || !(c.scale_x > 0.0f)) continue;
            const float height = frames[k]->height;
            C3D_Mtx bar_space;
            C2D_ViewSave(&bar_space);
            /* X = position + scale (x - 1) + slope (y - h/2), Y = y - h/2 (sf2_fight_bar_corners). */
            C2D_ViewTranslate(c.position_x - c.scale_x - slope * height * 0.5f, -height * 0.5f);
            C2D_ViewShear(slope, 0.0f);
            C2D_DrawImageAt(image(*frames[k], sub, true), 0.0f, 0.0f, 0.0f, nullptr, c.scale_x, -1.0f);
            C2D_ViewRestore(&bar_space);
        }
        C2D_ViewRestore(&saved);
    }
};
