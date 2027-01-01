#pragma once
#include "asset_tables.h"
#include "hud_texture.h"
#include "sf2/fight_results.h"
#include "ui.h"

/* Another page of the same dialog (+0x250 = 0): what has dropped, the thing and the shadow energy. Rule of the port on the word of the user (21 December
 * 2026): it comes behind the money; 0x4a367ab8 opens with it and 0x4a36c6f8 goes on to the money. Units of the 768 assets from the centre:
 *
 *   the thing    <Item Drop="1">: its picture of the shop at 60, or at 0 when it is alone (0x4a3684e4)
 *   the energy   every <Currency Drop="1">: a sphere 45 high (1.4 times larger without a thing), 5 behind it the number, size 70; 60 between two of them,
 *                the row in the middle, 100 under the thing; the whole row 1.4 times larger, with a thing 1.1 (0x4a367774, 0x4a3673fc, 0x4a3669b4)
 *   the time     all numbers count for 30 frames (0x4a36ad10), half a second later the button; a press shows the whole number, the next one goes on
 *                (0x4a36a568, 0x4a36c6f8) */
struct FightDrops {
    static constexpr unsigned kKinds = 4;                   /* green, red, purple; the tickets of the Ascension (SF2_DROP_TICKET) */
    int64_t energy[kKinds] = {};
    int32_t resisted = 0, resists = 0;                      /* the resistance before the fight and now */
    char image[SF2_NAME] = "";                              /* of the thing, "": none */
    const ui::Atlas *sheet = nullptr;
    unsigned frame = 0;
    bool open = false, seen = false, finished = false;

    bool any() const { return image[0] || energy[0] > 0 || energy[1] > 0 || energy[2] > 0 || energy[3] > 0 || resists > resisted; }
    /* 0: there is nothing to show, or it has been shown. */
    bool begin() { if (seen || !any()) return false; frame = 0; finished = false; return open = seen = true; }
    void step() { if (++frame >= 60u) finished = true; }
    int64_t shown(unsigned i) const { return finished || frame >= 30u ? energy[i] : energy[i] * static_cast<int64_t>(frame) / 30; }
};

/* EndFightDialog 0x4a367ab8: shadow, WIN or LOSE, the rows of the prize. Places, numbers and times are
 * sf2_fight_results_*, checked against the original; its origin is the centre of the screen. The touch
 * button OK is not drawn: A does what it does. */
class HudResults {
    static constexpr float kCentre = -0.5f * SF2_FIGHT_HUD_HEIGHT;
    HudTexture pictures;

    void part(const HudPart &p, float x, float y, float sx, float sy, const C2D_ImageTint *tint = nullptr) const {
        pictures.draw(p.x, p.y, p.width, p.height, x, y + kCentre, sx, sy, tint);
    }

public:
    bool load() { return g_assets && g_assets->results_part_count >= 5u && pictures.load(g_assets->results_texture); }
    void destroy() { pictures.destroy(); }

    void draw_drops(const ui::Font &font, const ui::Atlas &common, const FightDrops &drops, unsigned winner, const char *word) const {
        if (!g_assets || g_assets->results_part_count < 5u) return;
        static constexpr const char *kSpheres[FightDrops::kKinds] = {"forge_green", "forge_red", "forge_purple", "ticket"};
        const ui::View middle = {200.0f, 120.0f, kHudUnit};
        C2D_SetTintMode(C2D_TintMult);
        C2D_ImageTint shade;
        C2D_PlainImageTint(&shade, C2D_Color32(255, 255, 255, 250), 1.0f);
        part(g_assets->results_parts[0], 0.0f, 0.0f, 26.0f, SF2_FIGHT_HUD_HEIGHT, &shade);
        part(g_assets->results_parts[winner ? 2 : 1], 0.0f, 280.0f, 1.0f, 1.0f);
        C2D_SetTintMode(C2D_TintSolid);
        const bool energy = drops.energy[0] > 0 || drops.energy[1] > 0 || drops.energy[2] > 0 || drops.energy[3] > 0;
        if (drops.resists > drops.resisted) {
            draw_resistance(middle, font, common, drops, word);
            if (!energy && !drops.image[0]) return;
        }
        const ui::Picture *const thing = drops.sheet && drops.image[0] ? drops.sheet->find(drops.image) : nullptr;
        const float place = energy ? 60.0f : 0.0f;
        if (thing) drops.sheet->draw(middle, thing, 0.0f, place);
        const float all = drops.image[0] ? 1.1f : 1.4f, high = 45.0f * (drops.image[0] ? 1.0f : 1.4f), y = drops.image[0] ? place - (thing ? thing->canvas_h : 256.0f) * 0.5f - 100.0f : 0.0f;
        char number[FightDrops::kKinds][24];
        float wide[FightDrops::kKinds], row = -60.0f;
        for (unsigned i = 0; i < FightDrops::kKinds; ++i) {
            if (drops.energy[i] <= 0) continue;
            std::snprintf(number[i], sizeof(number[i]), "%lld", static_cast<long long>(drops.shown(i)));
            wide[i] = font.width(number[i], 70.0f);
            const ui::Picture *p = common.find(kSpheres[i]);
            row += (p ? p->canvas_w * high / p->canvas_h : high) + 5.0f + wide[i] + 60.0f;
        }
        float x = -0.5f * row;
        for (unsigned i = 0; i < FightDrops::kKinds; ++i) {
            if (drops.energy[i] <= 0) continue;
            const ui::Picture *p = common.find(kSpheres[i]);
            const float size = p ? high / p->canvas_h : 1.0f, w = p ? p->canvas_w * size : high;
            common.draw(middle, p, (x + 0.5f * w) * all, y * all, size * all, size * all);
            font.draw(middle, number[i], (x + w + 5.0f) * all, y * all, 70.0f * all, C2D_Color32(0xff, 0xfc, 0xc7, 255), ui::kLeft);
            x += w + 5.0f + wide[i] + 60.0f;
        }
    }
    /* 0x4a368ed8: the bar of immunityBig 340 x 18 at 30 with the word challenge_immunity, size 70, under it. What he had is yellow, what has come is white
     * and turns yellow within two seconds. */
    static void draw_resistance(const ui::View &middle, const ui::Font &font, const ui::Atlas &common, const FightDrops &drops, const char *word) {
        const float now = static_cast<float>(drops.resists) / 1000.0f, was = static_cast<float>(drops.resisted) / 1000.0f;
        const float y = drops.image[0] ? -240.0f : 30.0f;
        const auto bar = [&](const char *name, float part) { common.draw(middle, common.find(name), 0.0f, y, 2.0f, 2.0f, 1.0f, 0.0f, 0.0f, part); };
        bar("immunity_black", 1.0f);
        bar("immunity_white", now);
        bar("immunity_yellow", drops.finished ? now : was + (now - was) * std::min(1.0f, static_cast<float>(drops.frame) / 60.0f));
        char text[96];
        std::snprintf(text, sizeof(text), "%s  %ld", word, static_cast<long>(drops.resists));
        font.draw(middle, text, 0.0f, y - 65.0f, 70.0f, C2D_Color32(0xff, 0xfc, 0xc7, 255));
    }
    /* 0x4a366c30: the experience of the fight below on the left, level.png 45 * 1.5 high from -315 and its number, size 85 * 1.3, 300 left of the width of
     * the picture and 8 lower; line -218 (0x4a36c414). They come together with the number of the whole prize (the last row of 0x4a366e28) and count
     * for 30 frames (0x4a36ac10); a press shows the whole number (0x4a36a0f4). Nothing for a fight without experience. */
    static void draw_experience(const ui::View &middle, const ui::Font &font, const ui::Atlas &common, const Sf2FightResults &results, int64_t experience) {
        constexpr unsigned kStart = SF2_RESULTS_BUTTON_FRAME - 60u;
        const ui::Picture *const level = common.find("level");
        if (experience <= 0 || !level || (!results.finished && results.frame < kStart)) return;
        const int64_t steps = results.finished ? 30 : std::min<int64_t>(30, static_cast<int64_t>(results.frame - kStart) + 1);
        const float size = 45.0f * 1.5f / level->canvas_h, y = -218.0f;
        common.draw(middle, level, -315.0f + 0.5f * size * level->canvas_w, y, size, size);
        char number[24];
        std::snprintf(number, sizeof(number), "%lld", static_cast<long long>(experience * steps / 30));
        font.draw(middle, number, 59.0f - 300.0f, y - 8.0f, 85.0f * 1.3f, C2D_Color32(0x87, 0xee, 0xfa, 255), ui::kLeft);
    }
    /* words: of the rows PRIZE, PERFECT, FIRST STRIKE, COMBO, SHOCK and of the style, in the language of the player. */
    void draw(const ui::Font &font, const ui::Atlas &common, const char *const words[6], const Sf2FightResults &results, const Sf2FightScore &score, unsigned winner, int64_t experience) const {
        if (!g_assets || g_assets->results_part_count < 5u) return;
        const ui::View middle = {200.0f, 120.0f, kHudUnit};
        C2D_SetTintMode(C2D_TintMult);
        C2D_ImageTint shade;
        C2D_PlainImageTint(&shade, C2D_Color32(255, 255, 255, static_cast<u8>(sf2_fight_results_shade(&results))), 1.0f);
        part(g_assets->results_parts[0], 0.0f, 0.0f, 26.0f, SF2_FIGHT_HUD_HEIGHT, &shade);
        part(g_assets->results_parts[winner ? 2 : 1], 0.0f, 280.0f, 1.0f, 1.0f);
        const int32_t counts[SF2_RESULT_ROWS] = {-1, score.perfect, score.first, score.combo, score.shock, -1, -1};
        C2D_SetTintMode(C2D_TintSolid);
        for (uint32_t i = 0; i < SF2_RESULT_ROWS; ++i) {
            Sf2FightResultRow row;
            sf2_fight_results_row(&results, i, &row);
            const char *word = i < 6u ? words[i] : "";
            if (row.label_visible && word[0]) {
                char label[96];
                if (counts[i] < 0) std::snprintf(label, sizeof(label), "%s", word);
                else std::snprintf(label, sizeof(label), "%s \u00d7%ld", word, static_cast<long>(counts[i]));
                font.draw(middle, label, row.label_x, row.y, row.label_size, C2D_Color32(0xff, 0xfc, 0xc7, 255), ui::kLeft);
            }
            if (!row.number_visible) continue;
            char digits[12];
            (void)sf2_fight_timer_text(row.number, digits);
            /* A number wider than 177 units is drawn smaller (0x4a1842a4 with 0x4a1841c8) and the coin stands 5 units before what is drawn. */
            const float wide = font.width(digits, row.number_size), width = wide / row.number_size * static_cast<float>(g_assets->name_font.line_height) / g_assets->name_font.scale;
            const float left = sf2_fight_result_coin(&g_assets->name_font, row.number_size, width), shrunk = wide > 0.0f ? std::min(1.0f, (SF2_RESULT_RIGHT - 5.0f - left) / wide) : 1.0f;
            font.draw(middle, digits, SF2_RESULT_RIGHT, row.y, row.number_size * shrunk, C2D_Color32(0x87, 0xee, 0xfa, 255), ui::kRight);
            if (const ui::Picture *other = std::strcmp(ui::coin_picture, "gold") ? common.find(ui::coin_picture) : nullptr) {       /* CoinIcon: the account +0x308 (tools/sf2_fight_results_oracle.py) */
                const float size = row.coin_size / other->canvas_h;
                common.draw(middle, other, left - 0.5f * size * other->canvas_w, row.y, size, size);
                continue;
            }
            const HudPart &coin = g_assets->results_parts[4];
            const float scale = row.coin_size / static_cast<float>(coin.height);
            part(coin, left - 0.5f * scale * static_cast<float>(coin.width), row.y, scale, scale);
        }
        draw_experience(middle, font, common, results, experience);
    }
};
