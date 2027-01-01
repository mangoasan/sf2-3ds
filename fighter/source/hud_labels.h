#pragma once
#include <citro2d.h>
#include <cstdio>
#include <cstring>
#include <vector>
#include "asset_tables.h"
#include "data_file.h"
#include "sf2/fight_labels.h"

/* PICA200 adapter: original pixels, plist rotation/trim already undone offline.
 * The original node is centred on the screen; UI units follow the 768 assets.
 * No game state or label timers live here. */
class HudLabels {
    C3D_Tex texture{};
    bool ready = false;
    const HudFrame *find(const char *name) const {
        if (name && g_assets) for (uint32_t i = 0; i < g_assets->hud_frame_count; ++i) if (!std::strcmp(name, g_assets->hud_frames[i].name)) return &g_assets->hud_frames[i];
        return nullptr;
    }
    void image(const HudFrame &f, float x, float y, float scale) const {
        const HudTextureSpec &ht = g_assets->hud_texture;
        Tex3DS_SubTexture sub{f.width, f.height,
            float(f.x)/ht.width, 1.0f-float(f.y)/ht.height,
            float(f.x+f.width)/ht.width, 1.0f-float(f.y+f.height)/ht.height};
        C2D_Image img{const_cast<C3D_Tex *>(&texture), &sub};
        C2D_DrawImageAt(img, x, y, 0.0f, nullptr, scale, scale);
    }
public:
    bool load() {
        if (!g_assets || !g_assets->hud_frame_count) return false;
        const HudTextureSpec &ht = g_assets->hud_texture;
        std::vector<uint8_t> raw(ht.bytes);
        FILE *f = GameFiles::open(ht.file);
        if (!f) return false;
        const bool read = std::fread(raw.data(), 1, raw.size(), f)==raw.size() && std::fgetc(f)==EOF;
        std::fclose(f);
        if (!read) return false;
        const uint32_t crc = sf2_data_crc32(0u, raw.data(), raw.size());
        if (crc!=ht.crc || !C3D_TexInit(&texture, ht.width, ht.height, GPU_RGBA8)) return false;
        C3D_TexUpload(&texture, raw.data());
        C3D_TexSetFilter(&texture, GPU_LINEAR, GPU_LINEAR);
        C3D_TexSetWrap(&texture, GPU_CLAMP_TO_EDGE, GPU_CLAMP_TO_EDGE);
        ready=true;
        return true;
    }
    void destroy() { if (ready) C3D_TexDelete(&texture); ready=false; }
    void draw(uint32_t label, uint32_t round) const {
        if (!ready) return;
        const HudFrame *word=find(sf2_fight_label_sprite(label));
        if (!word) return;
        constexpr float unit=240.0f/768.0f;
        /* 4a3ff270: black pixel, opacity 0xb2, covering the screen. */
        C2D_DrawRectSolid(0, 0, 0, 400, 240, 0xb2000000u);
        float word_x=0;
        if (label==2) {
            char number[16]; std::snprintf(number, sizeof(number), "%lu", static_cast<unsigned long>(round));
            constexpr float font_scale=180.0f/220.0f;       /* as high as on the recording of the original: 84 of 768 */
            float width=0;
            for (const char *p=number; *p; ++p) { char s[2]={*p,0}; if (const auto *g=find(s)) width+=g->advance; }
            width *= font_scale;
            Sf2FightLabelPlacement place{};
            sf2_fight_label_place(word->width, width, &place);
            word_x=place.word_x;
            float pen=200.0f+(place.number_x-width*0.5f)*unit;
            /* BMFont line metrics; the middle of the digits lies 2 units over the one of the word, as there. */
            const float top=120.0f-9.0f*unit-169.0f*font_scale*unit*0.5f;
            for (const char *p=number; *p; ++p) {
                char s[2]={*p,0}; const auto *g=find(s); if (!g) continue;
                image(*g, pen+g->xoffset*font_scale*unit, top+g->yoffset*font_scale*unit, font_scale*unit);
                pen+=g->advance*font_scale*unit;
            }
        }
        image(*word, 200.0f+(word_x-word->width*0.5f)*unit, 120.0f-word->height*0.5f*unit, unit);
    }
};
