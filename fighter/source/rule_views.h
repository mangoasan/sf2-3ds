#pragma once
#include <cstdio>
#include <cstring>
#include "hud_texture.h"
#include "sf2/battle_rules.h"
#include "sf2/fight_messages.h"
#include "ui.h"

/* What the screen shows of the <Rules> of a contest (sf2/battle_rules.h). Read in the code, not compared with a running original:
 *
 *   points      0x4a40b5e4 -> 0x4a406d44: a node 220 under the top, three texts of size 100 in the font carterOneNumbers (0x4a696a10): the
 *               points of the player end 20 left of the middle, those of the opponent (or the number to reach) begin 20 right of it; ":" 5
 *               higher, or "/"
 *   the bars    0x4a4bfed0 -> 0x4a3feba0: hidden, the rest of the panel stays (no_bar, asked by draw_round)
 *   countdown   0x4a3feb90 -> 0x4a402318: message 4 of the list under the bar, whenever the seconds have changed (hud_messages.h draws it)
 *   darkness    0x4a40a930: a black picture over the whole arena, its opacity is darkness
 *   ringout     0x4a40a710, 0x4a4bcdd4: two animated red strips on the left and right outer zones (ringout_1..20, SequentionSpeed 3 frames),
 *               each 2*floor+7 high at y = floor + 7 - height/2, in the fighters layer (z = 1)
 *   the area    0x4a40a768, 0x4a40a7a4: a picture as wide as the area and twice as high as the location, its foot (height / 2 + floor / 8) under the
 *               middle, behind the fighters; on it the sign, 1.5 of its own size, a third of the picture over the foot. The sign fades with the
 *               picture: that is a conclusion, the opacity of the original is set for the picture alone */
class RuleViews {
    static constexpr int32_t kStay = 200;                   /* internalSettings.xml, HotGroundTimer */
    static constexpr unsigned kRingoutFrames = 20u;
    static constexpr float kRingoutSpeed = 3.0f;            /* 0x4a4bcdd4 default SequentionSpeed */
    ui::Atlas pictures, strip, edge;
    ui::Font numbers;
    char shown[32] = "";                                    /* the picture of strip */
    bool ground = false, score = false, has_edge = false;
    int32_t seconds[2] = {-1, -1};
    float edge_frame = 0.0f;

public:
    /* Only what these rules show. Without its file a thing is not drawn, the fight goes on. */
    bool load(const Sf2BattleRules &rules) {
        bool all = true;
        for (uint32_t i = 0; i < rules.count; ++i) {
            if (rules.rows[i].kind == SF2_BATTLE_HOT_GROUND && !ground) all = (ground = pictures.load("romfs:/ui/fight_rules.sf2", true)) && all;
            if (rules.rows[i].kind == SF2_BATTLE_RINGOUT && !has_edge) all = (has_edge = edge.load("romfs:/ui/ringout.sf2")) && all;
        }
        if (rules.has_points && !score) all = (score = numbers.load("romfs:/ui/points_numbers.sf2", 1.0f, 0.0f)) && all;
        if (rules.area.present && (!strip.loaded() || std::strcmp(rules.area.image, shown))) {     /* another opponent may have another one */
            char path[64];
            std::snprintf(path, sizeof(path), "romfs:/ui/%.*s.sf2", static_cast<int>(std::strcspn(rules.area.image, ".")), rules.area.image);
            std::snprintf(shown, sizeof(shown), "%s", rules.area.image);
            all = strip.load(path) && all;
        }
        return all;
    }
    void destroy() {
        pictures.destroy();
        strip.destroy();
        edge.destroy();
        numbers.destroy();
        shown[0] = 0;
        ground = score = has_edge = false;
        reset();
    }
    void reset() { seconds[0] = seconds[1] = -1; edge_frame = 0.0f; }

    /* Once after every frame of the fight. 0x4a4b0758: the number has changed; a round begins without a message. */
    void update(const Sf2BattleRules &rules, bool running, Sf2FightMessages messages[2], uint32_t factor = 1u) {
        if (has_edge) edge_frame += 1.0f / static_cast<float>(factor ? factor : 1u);
        for (uint32_t i = 0; i < rules.count; ++i) {
            const Sf2BattleRule &r = rules.rows[i];
            if (r.kind != SF2_BATTLE_HOT_GROUND || r.fighter > 1u) continue;
            int32_t &last = seconds[r.fighter];
            if (running && last >= 0 && last != r.seconds) (void)sf2_fight_messages_hot_ground(&messages[r.fighter], r.seconds, kStay);
            last = r.seconds;
        }
    }

    /* Behind the HUD, over the fighters. */
    static void darken(const Sf2BattleRules &rules, bool running) {
        if (!rules.has_dark || !running || rules.darkness <= 0.0f) return;
        C2D_DrawRectSolid(0.0f, 0.0f, 0.0f, 400.0f, 240.0f, static_cast<u32>(rules.darkness) << 24);
    }
    /* In the layer of the fighters: x, y, scale of its middle, y down. */
    void draw_area(const Sf2BattleRules &rules, float x, float y, float scale, float height, float floor) const {
        const Sf2BattleArea &a = rules.area;
        if (!a.present || !a.on || a.alpha <= 0.0f || !strip.loaded()) return;
        const ui::View v = {x, y, scale};
        const float foot = -height * 0.5f - floor * 0.125f, seen = a.alpha / 255.0f;
        if (const ui::Picture *p = strip.find("area")) strip.draw(v, p, a.position, foot + height, a.width / p->canvas_w, 2.0f * height / p->canvas_h, seen);
        if (const ui::Picture *p = *a.icon ? strip.find("icon") : nullptr) strip.draw(v, p, a.position, foot + 2.0f * height / 3.0f, 1.5f, 1.5f, seen);
    }
    /* 0x4a40a710: the red ringout strips on the left and right edges, z = 1 in the fighters layer. */
    void draw_ringout(const Sf2BattleRules &rules, float x, float y, float scale, float width, float height, float floor) const {
        if (!has_edge || !edge.loaded()) return;
        const Sf2BattleRule *ring = nullptr;
        for (uint32_t i = 0; i < rules.count; ++i) if (rules.rows[i].kind == SF2_BATTLE_RINGOUT) { ring = &rules.rows[i]; break; }
        if (!ring || !ring->node_count) return;
        char key[8];
        std::snprintf(key, sizeof(key), "%u", 1u + static_cast<unsigned>(edge_frame / kRingoutSpeed) % kRingoutFrames);
        const ui::Picture *p = edge.find(key);
        if (!p) return;
        const ui::View v = {x, y, scale};
        const float h = 2.0f * floor + 7.0f, cy = (floor + 7.0f) - height * 0.5f;
        const float left_w = ring->least[0] + width * 0.5f, right_w = width * 0.5f - ring->most[0];
        if (left_w > 0.0f) edge.draw(v, p, ring->least[0] * 0.5f - width * 0.25f, cy, left_w / p->canvas_w, h / p->canvas_h);
        if (right_w > 0.0f) edge.draw(v, p, ring->most[0] * 0.5f + width * 0.25f, cy, right_w / p->canvas_w, h / p->canvas_h);
    }
    const ui::Atlas *picture() const { return ground ? &pictures : nullptr; }

    void draw(const Sf2BattleRules &rules) const {
        if (!rules.has_points || !score) return;
        const ui::View top = {200.0f, 0.0f, kHudUnit};
        const bool to_reach = rules.point_rule.type == SF2_BATTLE_SCORE;
        char text[16];
        std::snprintf(text, sizeof(text), "%ld", static_cast<long>(rules.points[0]));
        numbers.draw(top, text, -20.0f, -220.0f, 100.0f, 0xffffffffu, ui::kRight);
        std::snprintf(text, sizeof(text), "%ld", static_cast<long>(to_reach ? rules.point_rule.most : rules.points[1]));
        numbers.draw(top, text, 20.0f, -220.0f, 100.0f, 0xffffffffu, ui::kLeft);
        numbers.draw(top, to_reach ? "/" : ":", 0.0f, to_reach ? -220.0f : -215.0f, 100.0f, 0xffffffffu, ui::kCentre);
    }
};
