#pragma once
#include "app.h"
#include "sf2/reward.h"
#include "windows.h"

/* The map of a zone with its battles and the panel of the chosen one on the right: docs/MAP_LAYOUT.md.
 * During an act-to-act flight both zones stay in memory side by side (step 1365, uniform scroll 0x4a174440); the old one is freed once the flight ends. */
class MapScreen {
    ui::Paper paper;
    unsigned frame = 0;

    static constexpr unsigned kMost = 12;
    struct Point {
        uint32_t node;                                      /* <Battle> */
        char name[SF2_NAME];
        float x, y;                                         /* on the screen */
        bool locked, soon;                                  /* soon: the build does not have this fight yet (the next act) */
        uint32_t next;                                      /* <Fight> that waits, or NONE: completed */
        uint32_t difficulty;                                /* 0..4 */
        int64_t wait;                                       /* seconds until a duel may be fought again */
        unsigned done, all;
    };
    struct Zone {
        ui::Atlas land, icons;
        uint32_t node = SF2_TREE_NONE;
        unsigned number = 0, count = 0, chosen = 0;
        Point points[kMost]{};
        void destroy() { land.destroy(); icons.destroy(); node = SF2_TREE_NONE; number = count = chosen = 0; }
    };
    Zone zones[2];
    unsigned active = 0;
    unsigned fly_frames = 0, fly_left = 0;
    bool on_button = false;                 /* the stick or the cross went to the first button of the quests (the sun): A presses it */
    int fly_dir = 0;                                        /* +1 moving right (to higher act), -1 moving left */

    Zone &cur() { return zones[active]; }
    const Zone &cur() const { return zones[active]; }
    Zone &old() { return zones[active ^ 1u]; }
    const Zone &old() const { return zones[active ^ 1u]; }

    /* "ZONE_1" of "ZONE_1|BOSS_LYNX|" in a. */
    static void zone_of(const char *battle, char out[32]) {
        size_t n = 0;
        while (battle[n] && battle[n] != '|' && n < 31u) { out[n] = battle[n]; ++n; }
        out[n] = 0;
    }

    static bool load_zone_into(Zone &z, App &app, const char *name) {
        const Sf2Tree &t = app.stages.tree;
        const uint32_t root = sf2_tree_child(&t, 0, "Zones");
        const uint32_t node = root == SF2_TREE_NONE ? root : sf2_tree_find(&t, root, "Zone", "Name", name);
        const unsigned number = node == SF2_TREE_NONE ? 0u : static_cast<unsigned>(sf2_tree_integer(&t, node, "FileName", 0));
        if (!number) return false;
        if (number != z.number) {
            z.land.destroy();
            z.icons.destroy();
            char path[48];
            std::snprintf(path, sizeof(path), "romfs:/ui/zone%u_map.sf2", number);
            if (!z.land.load(path, true)) { z.destroy(); return false; }
            std::snprintf(path, sizeof(path), "romfs:/ui/zone%u.sf2", number);
            if (!z.icons.load(path)) { z.destroy(); return false; }
            z.number = number;
        }
        z.node = node;
        return true;
    }

    /* Acts whose fights share one pack keep them in all/, the first ones beside it (tools/sf2_packs.py). */
    static bool built(const char *fight) {
        for (const char *folder : {"all/", ""}) {
            char path[SF2_NAME + 24];
            std::snprintf(path, sizeof(path), "romfs:/battle/%s%s.sf2", folder, fight);
            for (char *c = path + 14; *c; ++c) if (*c == '|') *c = '_';
            std::FILE *f = std::fopen(path, "rb");
            if (f) std::fclose(f);
            if (f) return true;
        }
        return false;
    }

    void fill_points(Zone &z, App &app, const char *keep) {
        const Sf2Tree &t = app.stages.tree;
        const char *const name = sf2_tree_attribute_or(&t, z.node, "Name", "");
        z.count = 0;
        z.chosen = 0;
        for (uint32_t b = sf2_tree_child(&t, z.node, "Battle"); b != SF2_TREE_NONE && z.count < kMost; b = sf2_tree_next(&t, b, "Battle")) {
            Point p{};
            std::snprintf(p.name, sizeof(p.name), "%s|%s|", name, sf2_tree_attribute_or(&t, b, "Name", ""));
            const Sf2AccountBattle *mine = sf2_account_battle(&app.account, p.name, 0);
            if (!mine || mine->hidden || !sf2_tree_attribute(&t, b, "X") || !std::strcmp(sf2_tree_attribute_or(&t, b, "Type", ""), "HIDDEN")) continue;
            p.node = b;
            p.x = 640.0f + static_cast<float>(sf2_tree_integer(&t, b, "X", 0));
            p.y = 443.5f + static_cast<float>(sf2_tree_integer(&t, b, "Y", 0));
            p.locked = mine->locked;
            p.next = sf2_stage_next(&t, &app.account, b, p.name);
            if (p.next != SF2_TREE_NONE) {
                char fight[SF2_NAME];
                std::snprintf(fight, sizeof(fight), "%s%s", p.name, sf2_tree_attribute_or(&t, p.next, "Name", ""));
                if (app.rated) p.difficulty = sf2_rating_word(&app.difficulty.settings, app.rating(fight, SF2_DIFFICULTY_PANEL));
                p.wait = sf2_stage_wait(&t, &app.account, p.next, fight, static_cast<int64_t>(osGetTime() / 1000u));
                p.soon = !built(fight);
            }
            bool before = true;
            for (uint32_t f = sf2_tree_child(&t, b, "Fight"); f != SF2_TREE_NONE; f = sf2_tree_next(&t, f, "Fight")) {
                before = before && f != p.next;
                p.done += before;
                ++p.all;
            }
            if (!std::strncmp(p.name, keep, std::strlen(p.name) - 1u)) z.chosen = z.count;
            z.points[z.count++] = p;
        }
    }

    const char *attribute(const App &app, const Point &p, const char *name, const char *otherwise = "") const {
        return sf2_tree_attribute_or(&app.stages.tree, p.node, name, otherwise);
    }

    void finish_flight() {
        if (!fly_left && !old().land.loaded()) return;
        fly_left = fly_frames = 0;
        ui::frame_sync();
        old().destroy();
    }

public:
    bool leaving = false;
    bool flying() const { return fly_left > 0u; }

    /* The battles of the zone that the player has, in the order of stages.xml. */
    void refresh(App &app, unsigned flight = 0u) {
        char keep[SF2_NAME] = "";
        std::snprintf(keep, sizeof(keep), "%s", app.account.focus);
        char zone[32];
        zone_of(keep, zone);
        const Sf2Tree &t = app.stages.tree;
        const uint32_t root = sf2_tree_child(&t, 0, "Zones");
        const auto resolve = [&](const char *n) -> const char * {
            if (!n || !*n) return nullptr;
            const uint32_t node = root == SF2_TREE_NONE ? root : sf2_tree_find(&t, root, "Zone", "Name", n);
            return node != SF2_TREE_NONE && sf2_tree_integer(&t, node, "FileName", 0) > 0 ? n : nullptr;
        };
        const char *target = resolve(zone);
        if (!target) target = resolve(app.account.zone);
        if (!target) target = "ZONE_1";
        const uint32_t target_node = root == SF2_TREE_NONE ? root : sf2_tree_find(&t, root, "Zone", "Name", target);
        const unsigned target_number = target_node == SF2_TREE_NONE ? 0u : static_cast<unsigned>(sf2_tree_integer(&t, target_node, "FileName", 0));

        if (flight && cur().number && target_number && target_number != cur().number) {
            finish_flight();
            Zone &next = old();
            if (load_zone_into(next, app, target)) {
                fill_points(next, app, keep);
                const unsigned before = cur().number;
                active ^= 1u;
                fly_dir = cur().number > before ? 1 : -1;
                fly_frames = flight;
                fly_left = flight;
                choose(app, cur().chosen);
                return;
            }
            /* Fallback if two maps do not fit in memory: free old map and switch without darkening. */
            GameFiles::forgive();
            next.destroy();
        }

        finish_flight();
        if (!load_zone_into(cur(), app, target)) {
            if (std::strcmp(target, "ZONE_1")) (void)load_zone_into(cur(), app, "ZONE_1");
        }
        fill_points(cur(), app, keep);
        choose(app, cur().chosen);
    }
    void choose(App &app, unsigned i) {
        Zone &z = cur();
        if (i >= z.count) return;
        z.chosen = i;
        std::snprintf(app.account.focus, sizeof(app.account.focus), "%s", z.points[i].name);
    }

    bool enter(App &app) {
        if (!paper.load()) return false;
        active = 0;
        fly_frames = fly_left = 0;
        on_button = false;
        zones[0].destroy();
        zones[1].destroy();
        refresh(app, 0u);
        app.map_moved = false;
        app.map_frames = 0;
        frame = 0;
        return cur().node != SF2_TREE_NONE && cur().land.loaded() && cur().icons.loaded();
    }
    void leave() { zones[0].destroy(); zones[1].destroy(); paper.destroy(); fly_frames = fly_left = 0; }
    const ui::Atlas &roll_paper() const { return paper; }
    unsigned battles() const { return cur().count; }
    unsigned chosen_number() const { return cur().chosen; }
    const char *chosen_name() const { return cur().count ? cur().points[cur().chosen].name : ""; }

    /* The fight "zone|battle|number" the button starts, or "". */
    void fight_name(const App &app, char out[SF2_NAME]) const {
        out[0] = 0;
        const Zone &z = cur();
        if (!z.count || z.points[z.chosen].locked || z.points[z.chosen].soon || z.points[z.chosen].wait || z.points[z.chosen].next == SF2_TREE_NONE) return;
        std::snprintf(out, SF2_NAME, "%s%s", z.points[z.chosen].name, sf2_tree_attribute_or(&app.stages.tree, z.points[z.chosen].next, "Name", ""));
    }

    /* The last fight of the story is won: its panel shows the film again instead of a fight (types 0x13 and 0x16 in 0x4a4d2a6c), VideoButtonPress. */
    bool film_again(const App &app, const Point &p) const {
        const char *type = attribute(app, p, "Type");
        return p.next == SF2_TREE_NONE && !p.locked && (!std::strcmp(type, "FINAL_BATTLE") || !std::strcmp(type, "FINAL_BATTLE_TITAN"));
    }
    bool film_again(const App &app) const { return cur().count && film_again(app, cur().points[cur().chosen]); }

    /* true: FIGHT was pressed. */
    bool update(App &app, const ui::Input &in, bool quiet) {
        Zone &z = cur();
        if (++frame % 60u == 0u) for (unsigned i = 0; i < z.count; ++i) if (z.points[i].wait > 0) --z.points[i].wait;
        if (fly_left) {
            if (--fly_left == 0u) finish_flight();
            return false;                                   /* ignore input during act-to-act flight */
        }
        if (app.map_moved) {
            const unsigned want_frames = app.map_frames ? std::min<unsigned>(120u, app.map_frames) : 0u;
            app.map_moved = false;
            app.map_frames = 0;
            refresh(app, want_frames);
        }
        if (quiet || !cur().count || fly_left) return false;
        /* The nearest point on that side. */
        const int dx = in.across(), dy = in.updown();
        if (!button_here(app)) on_button = false;
        if (dx || dy) {
            Zone &cz = cur();
            float best = 1.0e9f;
            unsigned to = cz.chosen;
            bool button = false;
            /* From the button, or from the chosen point: the button of the quests is one more place on the map (X, Y as the points). */
            const float fx = on_button ? app.map_buttons[0].x : cz.points[cz.chosen].x, fy = on_button ? app.map_buttons[0].y : cz.points[cz.chosen].y;
            for (unsigned i = 0; i <= cz.count; ++i) {
                const bool is_button = i == cz.count;
                if (is_button ? on_button || !button_here(app) : !on_button && i == cz.chosen) continue;
                const float x = (is_button ? app.map_buttons[0].x : cz.points[i].x) - fx, y = (is_button ? app.map_buttons[0].y : cz.points[i].y) - fy;
                const float along = x * static_cast<float>(dx) + y * static_cast<float>(dy), side = std::fabs(dx ? y : x);
                if (along <= 1.0f) continue;
                if (const float far = along + 2.0f * side; far < best) { best = far; to = i; button = is_button; }
            }
            if (button) on_button = true;
            else if (best < 1.0e9f) { on_button = false; if (to != cz.chosen) choose(app, to); }       /* without a sound (0x4a4c9188) */
        }
        if (on_button) return false;                        /* A goes to the button: pressed_button */
        if ((in.down & (KEY_L | KEY_R))) { change_zone(app, in.down & KEY_R ? 1 : -1); return false; }
        return in.yes();
    }
    /* Another map the player has: L and R go there. */
    bool zone_there(const App &app, int step) const {
        char name[32], zone[32];
        std::snprintf(name, sizeof(name), "ZONE_%d", static_cast<int>(cur().number) + step);
        for (uint32_t i = 0; i < app.account.battle_count; ++i) {
            zone_of(app.account.battles[i].name, zone);
            if (!std::strcmp(zone, name) && !app.account.battles[i].hidden) return true;
        }
        return false;
    }
    void change_zone(App &app, int step) {
        const int next_num = static_cast<int>(cur().number) + step;
        if (next_num <= 0) return;
        char name[32];
        std::snprintf(name, sizeof(name), "ZONE_%d", next_num);
        for (uint32_t i = 0; i < app.account.battle_count; ++i) {
            char zone[32];
            zone_of(app.account.battles[i].name, zone);
            if (std::strcmp(zone, name) || app.account.battles[i].hidden) continue;
            char path[48];
            std::snprintf(path, sizeof(path), "romfs:/ui/zone%d.sf2", next_num);
            FILE *f = GameFiles::open(path);
            if (!f) { GameFiles::forgive(); return; }       /* the pictures of this zone are not in the build */
            std::fclose(f);
            std::snprintf(app.account.focus, sizeof(app.account.focus), "%s", app.account.battles[i].name);
            const unsigned diff = static_cast<unsigned>(step < 0 ? -step : step);
            refresh(app, std::min(50u, 20u * diff));        /* 0x4a4e1a84: min(50, 20 * diff), 20 for neighbor */
            return;
        }
    }

    void draw_zone(const App &app, float eye, const Zone &z, float shift) const {
        const ui::View v = ui::kScreen;
        const ui::View near = v;                            /* the points and their words: on the screen, the same for both eyes; only the land lies deeper */
        /* SetMapMask 0xRRGGBBAA (0xDBA37D90 in the eclipse, 0xffffff00: none): setColor of the picture of the map alone (0x4a4c6dc0, 0x4a4c79e0),
         * its texels times red, green and blue; the last byte is not used, the points and the strip below keep their colours. */
        const uint32_t mask = sf2_quests_map_mask(&app.account);
        const u32 colour = mask && mask >> 8 != 0xffffffu ? C2D_Color32(static_cast<u8>(mask >> 24), static_cast<u8>(mask >> 16), static_cast<u8>(mask >> 8), 255) : 0u;
        const float over = ui::cover(eye);
        z.land.draw(ui::deep(v, eye, 1.0f), z.land.find("map"), 640.0f + shift, 443.5f, over, over, 1.0f, 0.0f, 0.0f, 1.0f, colour);
        for (unsigned pass = 0; pass < 2u; ++pass)
            for (unsigned i = 0; i < z.count; ++i) {
                if ((i == z.chosen) != (pass == 1u)) continue;
                const Point &p = z.points[i];
                char name[64];
                const char *icon = attribute(app, p, "Icon", "training");
                std::snprintf(name, sizeof(name), "%s_%s", p.locked ? (i == z.chosen ? "locked_active" : "locked") : i == z.chosen ? "active" : "base", icon);
                const auto *picture = z.icons.find(name);
                if (!picture) { std::snprintf(name, sizeof(name), "%s_%s", i == z.chosen ? "active" : "base", icon); picture = z.icons.find(name); }
                z.icons.draw(near, picture, p.x + shift, p.y);
                app.text.draw(near, app.word(attribute(app, p, "Alias")), p.x + shift, p.y - 70.0f, ui::Screen::wide ? 45.0f : 50.0f, ui::kBlack, ui::kCentre, 240.0f);
            }
    }

    void draw(const App &app, float eye) const {
        ui::View v = ui::kScreen;
        ui::shade(0xff030710u);
        const ui::View front = ui::deep(v, eye, -0.3f);
        if (fly_left && fly_frames && old().land.loaded()) {
            const float t = 1.0f - static_cast<float>(fly_left) / static_cast<float>(fly_frames);
            const auto *mp = cur().land.find("map");
            const float step = (mp ? mp->w : 1365.0f) * static_cast<float>(fly_dir);
            draw_zone(app, eye, old(), -step * t);
            draw_zone(app, eye, cur(), step * (1.0f - t));
        } else draw_zone(app, eye, cur(), 0.0f);
        const char *zone = sf2_tree_attribute_or(&app.stages.tree, cur().node, "Name", "");
        app.title.draw(v, app.word(zone), 461.75f, 85.0f, 74.0f, ui::kSand, ui::kCentre, 663.5f);
        if (zone_there(app, -1)) ui::cap(v, app, "L", 90.0f, 85.0f);
        if (zone_there(app, 1)) ui::cap(v, app, "R", 830.0f, 85.0f);
        if (cur().count) panel(app, front, cur().points[cur().chosen]);
        buttons(app, ui::deep(v, eye, 1.0f));               /* the sun of the eclipse stands in the sky, not before the mountains */
        draw_top_panel(app, eye);
    }
    /* The buttons of the quests (ShowMapButton: X, Y of a map 768 high, from the bottom): the key X presses the first one, or the cross
     * goes there and A presses it (it grows and beats then). While a ShowEclipseModeTutorial waits for one, it beats. */
    static constexpr uint32_t kButtonKey = KEY_X;
    void buttons(const App &app, const ui::View &v) const {
        for (unsigned i = 0; i < app.map_button_count; ++i) {
            const App::MapButton &b = app.map_buttons[i];
            if (!app.common.find(b.image)) continue;
            const bool asked = app.quests.ask == SF2_ASK_BUTTON && !std::strcmp(app.quests.ask_text, b.name);
            const bool big = asked || (i == 0 && on_button);
            const float beat = big ? 1.0f + 0.12f * std::sin(static_cast<float>(frame) * 0.2f) : 1.0f;
            app.common.draw(v, b.image, b.x, b.y, (big ? 1.3f : 1.0f) * beat);     /* no letter under it: X, or the cross and A */
        }
    }
    /* The name of the button the player pressed now, or nullptr: X, or A while the cross stands on it or the lesson waits for it. */
    const char *pressed_button(const App &app, const ui::Input &in) const {
        if (!(in.down & kButtonKey) && !((on_button || app.quests.ask == SF2_ASK_BUTTON) && in.yes())) return nullptr;
        return button_here(app) && !fly_left ? app.map_buttons[0].name : nullptr;
    }
    bool button_here(const App &app) const { return app.map_button_count && app.common.find(app.map_buttons[0].image); }

private:
    /* 396.5 x 700 in the right lower corner; its middle line is X 1081.75. y: from the top, as in the document. */
    void panel(const App &app, const ui::View &v, const Point &p) const {
        const ui::Atlas &icons = cur().icons;
        constexpr float kMiddle = 1081.75f, kStep = 90.0f * 1.08f * 0.4633f * 56.0f / 65.0f;      /* lines of 56 with the height 90 (0x4a1845fc), as in docs/MENU_LAYOUT.md */
        const Sf2Tree &t = app.stages.tree;
        const auto text = [&](const char *s, float top, float size, u32 colour, float limit) { app.text.draw(v, s, kMiddle, 768.0f - top, size, colour, ui::kCentre, limit); };
        paper.fill(v, "Roll_MAP", kMiddle, 418.0f, 284.0f, 700.0f);
        paper.fill(v, "Paper_left", 912.5f, 418.0f, 58.0f, 700.0f);
        paper.fill(v, "Paper_right", 1251.0f, 418.0f, 58.0f, 700.0f);
        app.common.fill(v, "Roll_center", kMiddle, 68.0f, 300.0f, 37.0f);
        app.common.draw(v, "Roll_left", 922.5f, 68.0f);
        app.common.draw(v, "Roll_right", 1241.0f, 68.0f);
        app.title.draw(v, app.word(attribute(app, p, "Title")), kMiddle, 654.0f, 74.0f, ui::kDark, ui::kCentre, 260.5f);
        char name[64];
        std::snprintf(name, sizeof(name), "preview_%s", attribute(app, p, "Preview"));
        icons.draw(v, name, kMiddle, 550.5f);
        const char *type = attribute(app, p, "Type");
        const bool fake = p.soon || !std::strcmp(type, "FAKE"), completed = p.next == SF2_TREE_NONE;
        if (p.locked || fake || completed || p.wait) {
            const char *why = sf2_tree_attribute(&t, p.node, "Description");
            /* 0x4a4d8d14: a battle the player has locked says only what opens it (0x4a4ce8bc), without the board. So does the FAKE one of an act
             * that is still closed: 0x4a4d2a6c asks for the type 0x11 (0x4a26195c) first and leaves with the Description alone. */
            if (!(p.locked || fake) || !why) {
                icons.draw(v, "board", kMiddle, 416.5f);
                const char *word = fake ? "battleComingSoon" : p.locked || p.wait ? "battleLocked" : "battleCompleted";
                text(app.word(word), 351.5f, fake ? 48.0f : 70.0f, 0xff96ffffu, 270.0f);
            }
            if (p.wait && !(p.locked && why)) {                                   /* 0x4a4d961c */
                char left[24];
                std::snprintf(left, sizeof(left), "%02d:%02d:%02d", static_cast<int>(p.wait / 3600), static_cast<int>(p.wait / 60 % 60), static_cast<int>(p.wait % 60));
                app.numbers.draw(v, left, kMiddle, 280.5f, 50.0f, ui::kDark);
            } else if (why && (fake || p.locked)) {                      /* one that is won says nothing more (0x4a4d2a6c) */
                ui::Paragraph lines;
                lines.set(app.text, app.word(why), 56.0f, 240.5f);
                lines.draw(v, app.text, kMiddle, 291.5f, 56.0f, kStep, ui::kDark);
            }
            if (film_again(app, p)) icons.draw(v, "video", kMiddle, 233.0f, 0.7f);
            return;
        }
        const bool bosses = !std::strncmp(type, "BOSSES", 6) || !std::strcmp(type, "FINAL_BATTLE_TITAN"),
                   survival = !std::strcmp(type, "SURVIVAL"), duel = !std::strcmp(type, "PERIODIC");
        char line[160];
        const unsigned marks = bosses ? p.all - 1u : survival || duel ? 0u : p.all;
        if (bosses && p.done + 1u == p.all) {
            std::snprintf(line, sizeof(line), "%s %s", app.word(attribute(app, p, "Title")), app.word("challengeBoss"));
            ui::Paragraph lines;
            lines.set(app.text, line, 56.0f, 240.5f);
            lines.draw(v, app.text, kMiddle, 361.5f, 56.0f, kStep, ui::kDark);
        } else if (marks) {
            if (bosses) std::snprintf(line, sizeof(line), "%s", app.word("bodyguards"));
            else stage(app, p, line, sizeof(line));
            const float scale = bosses && p.all < 7u ? 1.0f : 0.71f;
            const unsigned row = std::max(1u, static_cast<unsigned>(280.5f / (43.0f * scale))), rows = (marks + row - 1u) / row;
            const float first = bosses ? 313.5f : 313.5f + 34.1f * static_cast<float>(rows - 1u) * 0.5f;
            text(line, 768.0f - 68.0f - (first + 38.0f), 56.0f, ui::kDark, 260.0f);
            for (unsigned i = 0; i < marks; ++i) {
                const unsigned in_row = std::min(row, marks - i / row * row);
                icons.draw(v, i < p.done ? "indicatorOn" : "indicatorOff", kMiddle + (static_cast<float>(i % row) - static_cast<float>(in_row - 1u) * 0.5f) * 43.0f * scale,
                           68.0f + first - 48.0f * scale * static_cast<float>(i / row), scale);
            }
        }
        if (!std::strcmp(type, "ASCENSION")) {                      /* the chest of <RewardImage> at 0.8, and the resistance (0x4a4d2244) */
            icons.draw(v, sf2_tree_attribute_or(&t, p.next, "RewardImage", ""), kMiddle, 340.0f, 0.8f);
            const int32_t has = sf2_resistance(&app.account, attribute(app, p, "ShowResistance")), needs = sf2_resistance_asked(&t, p.node, p.next);
            icons.draw(v, "immunity_brown", kMiddle, 242.0f);
            icons.draw(v, icons.find("immunity_yellow"), kMiddle, 242.0f, 1.0f, 1.0f, 1.0f, 0.0f, 0.0f, static_cast<float>(has) / static_cast<float>(SF2_RESISTANCE_MOST));
            std::snprintf(line, sizeof(line), "%s %ld", app.word("challenge_immunity"), static_cast<long>(has));
            if (needs > 0) std::snprintf(line + std::strlen(line), sizeof(line) - std::strlen(line), "/%ld", static_cast<long>(needs));
            app.text.draw(v, line, kMiddle, 216.0f, 44.0f, has < needs ? 0xff071c9bu : ui::kDark, ui::kCentre, 270.0f);
            std::snprintf(line, sizeof(line), "\xee\x80\x88 %lld", static_cast<long long>(sf2_currency(&app.account, SF2_TICKET)));
            app.text.draw(v, line, kMiddle, 459.0f, 46.0f, ui::kDark, ui::kCentre, 200.0f);
        }
        if (duel) for (uint32_t from : {p.next, p.node}) {      /* <Description Alias> of the Rules */
            const uint32_t rules = sf2_tree_child(&t, from, "Rules"), say = rules == SF2_TREE_NONE ? rules : sf2_tree_child(&t, rules, "Description");
            if (say == SF2_TREE_NONE) continue;
            ui::Paragraph lines;
            lines.set(app.text, app.word(sf2_tree_attribute_or(&t, say, "Alias", "")), 50.0f, 260.5f);
            lines.draw(v, app.text, kMiddle, 396.5f, 50.0f, 50.0f, ui::kDark);
            break;
        }
        if (app.rated && !survival && !(bosses && p.done + 1u == p.all)) {
            static constexpr const char *kSlider[SF2_RATING_WORDS] = {"difficulty_very_easy", "difficulty_easy", "difficulty_middle", "difficulty_hard", "difficulty_very_hard"};
            char word[8];
            std::snprintf(word, sizeof(word), "diff%lu", static_cast<unsigned long>(p.difficulty));
            icons.draw(v, "difficulty_empty", kMiddle, 301.0f);
            icons.draw(v, kSlider[p.difficulty], kMiddle, 301.0f);
            text(app.word(word), 494.0f, 50.0f, ui::kDark, 260.0f);
        }
        reward(app, v, p, survival);
        ui::button(v, app, app.word("startFight"), kMiddle, 153.0f, DialogSpec::Button::kBeigeButton, false);
    }
    void stage(const App &app, const Point &p, char *out, size_t size) const {
        const char *w = app.word("stage");                  /* Stage {0}/{1} */
        size_t n = 0;
        while (*w && n + 4u < size) {
            if (w[0] == '{' && (w[1] == '0' || w[1] == '1') && w[2] == '}') {
                n += static_cast<size_t>(std::snprintf(out + n, size - n, "%u", w[1] == '0' ? p.done + 1u : p.all));
                w += 3;
            } else out[n++] = *w++;
        }
        out[n] = 0;
    }
    static int64_t shown_purple(const Sf2Tree &t, uint32_t fight, uint32_t number, uint32_t level, int eclipse) {
        const uint32_t all = sf2_tree_child(&t, fight, "Rewards");
        uint32_t r = all == SF2_TREE_NONE ? all : sf2_tree_child(&t, all, "Reward");
        if (r == SF2_TREE_NONE) return 0;
        for (uint32_t next; number && (next = sf2_tree_next(&t, r, "Reward")) != SF2_TREE_NONE; --number) r = next;
        int64_t total = 0;
        const auto scan = [&](uint32_t parent) {
            if (parent == SF2_TREE_NONE) return;
            for (uint32_t c = sf2_tree_child(&t, parent, "Currency"); c != SF2_TREE_NONE; c = sf2_tree_next(&t, c, "Currency")) {
                if (sf2_tree_integer(&t, c, "ShowReward", 0) == 1 && !std::strcmp(sf2_tree_attribute_or(&t, c, "Name", ""), "ForgeMaterial3"))
                    total += static_cast<int64_t>(std::strtod(sf2_tree_attribute_or(&t, c, "ExpectedValue", "0"), nullptr));
            }
        };
        const auto with_levels = [&](uint32_t parent) {
            if (parent == SF2_TREE_NONE) return;
            scan(parent);
            for (uint32_t l = sf2_tree_child(&t, parent, "Level"); l != SF2_TREE_NONE; l = sf2_tree_next(&t, l, "Level"))
                if (static_cast<int32_t>(level) >= sf2_tree_integer(&t, l, "Min", 0) && static_cast<int32_t>(level) <= sf2_tree_integer(&t, l, "Max", 0x7fffffff)) scan(l);
        };
        with_levels(r);
        with_levels(sf2_tree_child(&t, r, eclipse ? "EclipseModeReward" : "NormalModeReward"));
        return total;
    }
    void reward(const App &app, const ui::View &v, const Point &p, bool survival) const {
        const Sf2Tree &t = app.stages.tree;
        const int eclipse = sf2_quests_eclipse(&app.account);
        const bool show_orbs = sf2_forge_open(&app.account) != 0;
        Sf2StageReward first, last;
        const uint32_t many = sf2_stage_rewards(&t, p.next);
        if (many < 2u || !sf2_stage_reward_mode(&t, p.next, 1u, app.account.level, eclipse, &first) ||
            !sf2_stage_reward_mode(&t, p.next, many - 1u, app.account.level, eclipse, &last)) return;
        int64_t low[5] = {first.money, first.bonus, show_orbs ? first.forge[0] : 0, show_orbs ? first.forge[1] : 0,
                          show_orbs ? shown_purple(t, p.next, 1u, app.account.level, eclipse) : 0};
        int64_t high[5] = {last.money, last.bonus, show_orbs ? last.forge[0] : 0, show_orbs ? last.forge[1] : 0,
                           show_orbs ? shown_purple(t, p.next, many - 1u, app.account.level, eclipse) : 0};
        if (special::edition(app.account)) {                /* special.h: the coins and the rubies of Special Edition */
            const uint32_t battle = sf2_tree_parent(&t, p.next);
            const unsigned act = battle == SF2_TREE_NONE ? 1u : special::act_of_battle(t, battle);
            low[0] = special::coins(first.money, act);
            high[0] = special::coins(last.money, act);
            low[1] = special::rubies(t, p.next, 1u, true, app.account.level, first.bonus);
            high[1] = special::rubies(t, p.next, many - 1u, true, app.account.level, last.bonus);
        }
        for (int64_t *coins : {&low[0], &high[0]}) *coins = app.coins(sf2_coins_up(*coins, sf2_account_unit(&app.account)));   /* 0x4a4cdde4, 0x4a4d1500 */
        const char *const icons[5] = {ui::coin_picture, "ruby", "forge_green", "forge_red", "forge_purple"};
        const auto row = [&](const int64_t numbers[5], float top) {
            char text[5][24];
            float width = 0.0f;
            for (unsigned i = 0; i < 5u; ++i) if (numbers[i] > 0) {
                std::snprintf(text[i], sizeof(text[i]), "%lld", static_cast<long long>(numbers[i]));
                width += (width > 0.0f ? 22.0f : 0.0f) + 46.0f + app.numbers.width(text[i], 68.0f);
            }
            if (width <= 0.0f) return;
            const float fit = width > 276.0f ? 276.0f / width : 1.0f;
            float x = 1081.75f - width * fit * 0.5f;
            for (unsigned i = 0; i < 5u; ++i) if (numbers[i] > 0) {
                const ui::Picture *pic = app.common.find(icons[i]);
                const float icon_scale = (pic && pic->canvas_h > 0.0f ? 40.0f / pic->canvas_h : 0.85f) * fit;
                app.common.draw(v, icons[i], x + 18.0f * fit, 768.0f - top, icon_scale);
                app.numbers.draw(v, text[i], x + 46.0f * fit, 768.0f - top, 68.0f * fit, ui::kDark, ui::kLeft);
                x += (68.0f + app.numbers.width(text[i], 68.0f)) * fit;
            }
        };
        if (!survival) { row(high, 552.0f); return; }
        app.text.draw(v, app.word("survive_min"), 1081.75f, 413.5f, 64.0f, 0xff243e67u, ui::kCentre, 260.0f);
        row(low, 404.5f);
        app.text.draw(v, app.word("survive_max"), 1081.75f, 299.0f, 64.0f, 0xff243e67u, ui::kCentre, 260.0f);
        row(high, 519.0f);
    }
};
