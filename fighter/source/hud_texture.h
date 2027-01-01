#pragma once
#include <citro2d.h>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <vector>
#include "asset_tables.h"
#include "data_file.h"
#include "sf2/fight_panel.h"

/* One unit of the original HUD (768 units high, 0x4a1c7150) in pixels of the top
 * screen, and a point of the HUD: X from the centre, Y up from the top edge
 * (0x4a3fe328 puts the HUD node there). */
constexpr float kHudUnit = 240.0f / SF2_FIGHT_HUD_HEIGHT;
inline float hud_x(float x) { return 200.0f + x * kHudUnit; }
inline float hud_y(float y) { return -y * kHudUnit; }

/* A texture of original pixels. The pictures are drawn about three to five times
 * smaller than they are, so the GPU reads mipmaps made from them at start. */
class HudTexture {
    C3D_Tex texture{};
    float tex_width = 1.0f, tex_height = 1.0f;         /* of the first level of the file */
    bool ready = false;

    /* A file of tools/sf2_scene_formats.py: "SF2T", format, first level that is there, levels, more halvings (the height, the width << 4), the levels.
     * A8 is black with an opacity for the GPU. The height goes alone where 240 rows cannot show it but 800 columns show the width. */
    bool levels(const HudTextureSpec &spec, const std::vector<uint8_t> &raw, bool video) {
        static constexpr GPU_TEXCOLOR kFormats[] = {GPU_RGB8, GPU_ETC1, GPU_ETC1A4, GPU_RGBA8, GPU_A8, GPU_LA8};
        const unsigned format = raw[4], count = raw[6], across = raw[5] + (raw[7] >> 4), down = raw[5] + (raw[7] & 15u);
        const size_t size = raw.size() - 8u;
        if (format > 5u || !count || (spec.width >> across) < 8 || (spec.height >> down) < 8) return false;
        const auto make = [&](bool vram) {
            return C3D_TexInitWithParams(&texture, nullptr, C3D_TexInitParams{static_cast<u16>(spec.width >> across), static_cast<u16>(spec.height >> down),
                                                                              static_cast<u8>(count - 1u), kFormats[format], GPU_TEX_2D, vram});
        };
        void *const lift = video ? linearAlloc(size) : nullptr;                       /* the GPU copies from here into VRAM */
        const bool vram = lift && make(true);
        if (!vram && !make(false)) { if (lift) linearFree(lift); return false; }
        ready = true;
        if (C3D_TexCalcTotalSize(texture.size, texture.maxLevel) != size) { if (lift) linearFree(lift); destroy(); return false; }
        if (vram) {
            std::memcpy(lift, raw.data() + 8, size);
            GSPGPU_FlushDataCache(lift, size);
            C3D_SyncTextureCopy(static_cast<u32 *>(lift), 0, static_cast<u32 *>(texture.data), 0, size, 8);
        } else {
            std::memcpy(texture.data, raw.data() + 8, size);
            C3D_TexFlush(&texture);
            if (video) slow += size;
        }
        if (lift) linearFree(lift);
        tex_width = spec.width;
        tex_height = spec.height;
        C3D_TexSetFilter(&texture, GPU_LINEAR, GPU_LINEAR);
        C3D_TexSetFilterMipmap(&texture, GPU_NEAREST);
        C3D_TexSetWrap(&texture, GPU_CLAMP_TO_EDGE, GPU_CLAMP_TO_EDGE);
        return true;
    }

public:
    /* fast: for pictures that cover the screen. The texture moves to VRAM (the GPU reads it several times
     * faster than linear memory) and one mipmap level is read instead of two. Without room it stays.
     * skip: leaves out the first levels, for a picture that is always drawn so small that the GPU takes
     * a later one anyway; with skip alone (vram false) the rest stays in linear memory. */
    bool load(const HudTextureSpec &spec, bool fast = false, int skip = 0, bool vram = true) {
        std::vector<uint8_t> raw(spec.bytes);
        FILE *f = GameFiles::open(spec.file);
        if (!f) return false;
        const bool read = std::fread(raw.data(), 1, raw.size(), f) == raw.size() && std::fgetc(f) == EOF;
        std::fclose(f);
        if (!read) return false;
        const uint32_t crc = sf2_data_crc32(0u, raw.data(), raw.size());
        if (crc != spec.crc) return false;
        if (raw.size() > 8u && !std::memcmp(raw.data(), "SF2T", 4)) return levels(spec, raw, vram);
        if (!C3D_TexInitMipmap(&texture, spec.width, spec.height, GPU_RGBA8)) return false;
        C3D_TexUpload(&texture, raw.data());
        C3D_TexGenerateMipmap(&texture, GPU_TEXFACE_2D);
        tex_width = spec.width;
        tex_height = spec.height;
        C3D_Tex quick{};
        if (vram && fast && skip && vramSpaceFree() < (C3D_TexCalcTotalSize(texture.size, texture.maxLevel) >> 2 * skip)) vram = false;
        if (fast && C3D_TexInitWithParams(&quick, nullptr, C3D_TexInitParams{static_cast<u16>(spec.width >> skip), static_cast<u16>(spec.height >> skip),
                                                                             static_cast<u8>(texture.maxLevel - skip), GPU_RGBA8, GPU_TEX_2D, vram})) {
            const u32 size = C3D_TexCalcTotalSize(quick.size, quick.maxLevel);
            auto *from = static_cast<u8 *>(texture.data);
            for (int level = 0; level < skip; ++level) from += C3D_TexCalcLevelSize(texture.size, level);
            if (vram) {
                GSPGPU_FlushDataCache(from, size);
                C3D_SyncTextureCopy(reinterpret_cast<u32 *>(from), 0, static_cast<u32 *>(quick.data), 0, size, 8);
            } else {
                std::memcpy(quick.data, from, size);
                C3D_TexFlush(&quick);
            }
            C3D_TexDelete(&texture);
            texture = quick;
            if (!vram) slow += size;
        } else if (fast) slow += C3D_TexCalcTotalSize(texture.size, texture.maxLevel);
        C3D_TexSetFilter(&texture, GPU_LINEAR, GPU_LINEAR);
        C3D_TexSetFilterMipmap(&texture, fast ? GPU_NEAREST : GPU_LINEAR);
        C3D_TexSetWrap(&texture, GPU_CLAMP_TO_EDGE, GPU_CLAMP_TO_EDGE);
        ready = true;
        return true;
    }

    /* Bytes of pictures loaded fast that found no room in VRAM: the first thing to look at when a fight is slow. */
    static inline uint32_t slow = 0;

    void destroy() { if (ready) C3D_TexDelete(&texture); ready = false; }

    /* A part of the texture centred at (cx, cy), size w x h, all in pixels of the screen; what lies below
     * the line bottom is not drawn. */
    void draw_pixels(const HudPart &p, float cx, float cy, float w, float h, float bottom = 1.0e6f) const {
        if (!ready || cy - h * 0.5f >= bottom) return;
        const float tw = tex_width, th = tex_height;
        const float shown = cy + h * 0.5f > bottom ? (bottom - cy) / h + 0.5f : 1.0f;
        cy -= h * 0.5f * (1.0f - shown);
        h *= shown;
        const Tex3DS_SubTexture sub = {p.width, p.height, float(p.x) / tw, 1.0f - float(p.y) / th,
                                       float(p.x + p.width) / tw, 1.0f - (float(p.y) + float(p.height) * shown) / th};
        const C2D_Image image = {const_cast<C3D_Tex *>(&texture), &sub};
        C2D_DrawParams params{};
        params.pos = {cx, cy, w, h};
        params.center = {w * 0.5f, h * 0.5f};
        C2D_DrawImage(image, &params, nullptr);
    }

    /* A picture (its place in the file; turned: it lies there turned clockwise, as plist files keep it)
     * centred at (cx, cy), size w x h in pixels, turned clockwise by angle; h below 0 is upside down. */
    void draw_turned(uint16_t x, uint16_t y, uint16_t width, uint16_t height, bool turned, float cx, float cy, float w, float h, float angle,
                     const C2D_ImageTint *tint = nullptr) const {
        if (!ready) return;
        /* tex3ds.h knows a turned picture by top < bottom, and its top left corner is (top, left): with the sheet of a plist file, turned
         * clockwise, that is the lower left one. So it is drawn upside down once more. */
        if (turned) h = -h;
        const float tw = tex_width, th = tex_height;
        const Tex3DS_SubTexture sub = turned ?
            Tex3DS_SubTexture{width, height, 1.0f - float(y) / th, float(x) / tw, 1.0f - float(y + width) / th, float(x + height) / tw} :
            Tex3DS_SubTexture{width, height, float(x) / tw, 1.0f - float(y) / th, float(x + width) / tw, 1.0f - float(y + height) / th};
        const C2D_Image image = {const_cast<C3D_Tex *>(&texture), &sub};
        C2D_DrawParams params{};
        params.pos = {cx, cy, w, h};
        params.center = {std::fabs(w) * 0.5f, std::fabs(h) * 0.5f};
        params.angle = angle;
        C2D_DrawImage(image, &params, tint);
    }

    /* A picture by its corner, not turned: the cheapest call. */
    void draw_corner(uint16_t x, uint16_t y, uint16_t width, uint16_t height, float left, float top, float sx, float sy, const C2D_ImageTint *tint) const {
        if (!ready) return;
        const float u = 1.0f / float(tex_width), v = 1.0f / float(tex_height);      /* powers of two: the same numbers */
        const Tex3DS_SubTexture sub = {width, height, float(x) * u, 1.0f - float(y) * v, float(x + width) * u, 1.0f - float(y + height) * v};
        C2D_DrawImageAt(C2D_Image{const_cast<C3D_Tex *>(&texture), &sub}, left, top, 0.0f, tint, sx, sy);
    }

    /* A part at the origin of the current view, for views that shear. column: the part is one pixel wide
     * and repeated beside itself; it is sampled at the centre of its pixel and stretched by sx. */
    void draw_here(const HudPart &p, bool column, float sx, float sy) const {
        if (!ready) return;
        const float w = tex_width, h = tex_height;
        const float left = column ? (float(p.x) + 0.5f) / w : float(p.x) / w, right = column ? left : float(p.x + p.width) / w;
        const Tex3DS_SubTexture sub = {p.width, p.height, left, 1.0f - float(p.y) / h, right, 1.0f - float(p.y + p.height) / h};
        C2D_DrawImageAt(C2D_Image{const_cast<C3D_Tex *>(&texture), &sub}, 0.0f, 0.0f, 0.0f, nullptr, sx, sy);
    }

    /* Pixels x, y, width, height of the texture as a picture whose centre is at
     * (cx, cy) of the HUD, scaled by the node scales (negative X mirrors). */
    void draw(uint16_t x, uint16_t y, uint16_t width, uint16_t height, float cx, float cy, float sx, float sy,
              const C2D_ImageTint *tint = nullptr) const {
        if (!ready || !width || !height) return;
        const float w = tex_width, h = tex_height;
        const Tex3DS_SubTexture sub = {width, height, float(x) / w, 1.0f - float(y) / h, float(x + width) / w, 1.0f - float(y + height) / h};
        const C2D_Image image = {const_cast<C3D_Tex *>(&texture), &sub};
        C2D_DrawParams params{};
        params.pos = {hud_x(cx), hud_y(cy), float(width) * sx * kHudUnit, float(height) * sy * kHudUnit};
        params.center = {std::fabs(params.pos.w) * 0.5f, params.pos.h * 0.5f};
        C2D_DrawImage(image, &params, tint);
    }
};
