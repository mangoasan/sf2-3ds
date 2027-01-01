#pragma once
#include "fight_screen.h"
#include "notices.h"
#include "windows.h"

/* Achievements: docs/ACHIEVEMENTS.md has the places and the addresses. */

/* The strip over a fight: 0x4a40b00c, 0x4a5c4d14, 0x4a5c4c68. The centre stands 230 under the upper edge. 30 frames it comes, stays until 120
 * and leaves in 60; then the next one. It has no sound of its own. */
class FeatPopup {
    static constexpr unsigned kIn = 30, kHold = 120, kOut = 60;
    static constexpr float kY = 768.0f - 230.0f, kIcon = 65.0f, kGap = 10.0f, kSize = 60.0f, kWide = 230.0f;
    ui::Atlas panel, icon;
    const char *words = "";
    unsigned frame = 0;

public:
    uint32_t shown = 0;
    bool open() const { return frame != 0u; }
    void close() { frame = 0; panel.destroy(); icon.destroy(); }

    /* The fight begins: what it is for the counters. */
    void begin(App &app, FightScreen &fight) {
        close();
        fight.arena.touches.feed = FeatFeed{};
        if (!app.feats_ready) return;
        uint32_t battle = SF2_TREE_NONE;
        const uint32_t node = sf2_stage_fight(&app.stages.tree, app.fight, &battle);
        if (node == SF2_TREE_NONE || battle == SF2_TREE_NONE) { sf2_feats_drop(&app.feats); return; }
        const auto &given = fight.assets.wearer.given[SF2_SLOT_WEAPON];
        const Sf2FeatFight what = {app.fight, sf2_tree_attribute_or(&app.stages.tree, battle, "Type", ""), given[0] ? given : app.account.worn[SF2_SLOT_WEAPON],
                                   sf2_tree_next(&app.stages.tree, node, "Fight") == SF2_TREE_NONE, 0u,
                                   app.rating(app.fight, SF2_DIFFICULTY_QUEST)};
        sf2_feats_fight(&app.feats, &what);
        Sf2StageReward reward;
        const bool cap = sf2_stage_reward(&app.stages.tree, node, 1u, app.account.level, &reward) && sf2_feats_level_cap(&app.account, &app.progress.tree, reward.experience);
        fight.arena.touches.feed.begin(&app.feats, cap);
        if (!panel.load("romfs:/ui/feat/panel.sf2")) GameFiles::forgive();
    }
    /* Once in a frame of the program while the fight goes on. */
    void update(App &app, FightScreen &fight) {
        FeatFeed &feed = fight.arena.touches.feed;
        if (!feed.feats) return;
        if (frame && ++frame > kIn + (kHold - kIn) + kOut) frame = 0;
        if (!frame)
            if (const uint32_t node = sf2_feats_next(&app.feats); node != SF2_TREE_NONE) {
                const Sf2Tree &t = app.achievements.tree;
                char path[80];
                std::snprintf(path, sizeof(path), "romfs:/ui/feat/%s.sf2", sf2_tree_attribute_or(&t, node, "Icon", ""));
                ui::frame_sync();                            /* the old icon may still be in the picture that is drawn */
                if (!icon.load(path)) GameFiles::forgive();
                words = app.word(sf2_tree_attribute_or(&t, node, "Name", ""));
                frame = 1;
                ++shown;
            }
        feed.popup = frame != 0u;
    }
    /* keep: the counts go to the account. */
    void end(App &app, FightScreen &fight, bool keep) {
        if (fight.arena.touches.feed.feats) {
            if (keep && sf2_feats_close(&app.feats)) app.dirty = true;
            sf2_feats_drop(&app.feats);
        }
        fight.arena.touches.feed = FeatFeed{};
        count_notices(app);
    }

    void draw(const App &app) const {
        if (!frame) return;
        const float alpha = frame <= kIn ? static_cast<float>(frame) / static_cast<float>(kIn) : frame <= kHold ? 1.0f : 1.0f - static_cast<float>(frame - kHold) / static_cast<float>(kOut);
        ui::Paragraph text;
        text.set(app.text, words, kSize, kWide);
        float wide = 0.0f;
        for (unsigned i = 0; i < text.count; ++i) wide = std::max(wide, app.text.width(text.lines[i].from, text.lines[i].to, kSize));
        const float size = text.count > 2u ? kSize * 2.0f / static_cast<float>(text.count) : kSize;       /* the panel holds two lines */
        wide = std::min(wide * size / kSize, kWide);
        const float left = 640.0f - (wide + kIcon + kGap) * 0.5f;
        panel.draw(ui::kScreen, "panel", 640.0f, kY, 1.0f, alpha);
        icon.draw(ui::kScreen, "icon", left + kIcon * 0.5f, kY, 1.0f, alpha);
        const u32 colour = ui::faded(ui::kDark, alpha);
        float y = kY + size * 0.8f * static_cast<float>(text.count ? text.count - 1u : 0u) * 0.5f;
        for (unsigned i = 0; i < text.count; ++i, y -= size * 0.8f)
            app.text.draw(ui::kScreen, text.lines[i].from, text.lines[i].to, left + kIcon + kGap + wide * 0.5f, y, size, colour, ui::kCentre, kWide);
    }
};

/* The third page of the profile: 0x4a5d7914, the rows 0x4a5df0b0, the panel 0x4a5c4490. */
class FeatPage {
    static constexpr float kStep = 134.0f;                  /* rows of 100 with 34 between */
    static constexpr unsigned kRun = 30;                    /* SpeedScrollAchievements */
    ui::Atlas pictures;
    std::vector<Sf2FeatRow> rows;
    unsigned chosen = 0, run = 0;
    float at = 0.0f, from = 0.0f;

    void read(const App &app) {
        rows.resize(SF2_FEATS_ROWS);
        rows.resize(sf2_feats_rows(&app.feats, rows.data(), SF2_FEATS_ROWS));
        chosen = rows.empty() ? 0u : std::min(chosen, static_cast<unsigned>(rows.size()) - 1u);
    }
    /* 0x4a5d59d4: the list runs to the first reward that waits. */
    void to_waiting() {
        for (unsigned i = 0; i < rows.size(); ++i) if (rows[i].reached && !rows[i].taken) { chosen = i; from = at; run = kRun; return; }
    }

public:
    bool enter(App &app) {
        chosen = run = 0;
        at = 0.0f;
        if (app.feats_ready) read(app);
        count_notices(app);
        return pictures.load("romfs:/ui/achievements.sf2");
    }
    void leave() { pictures.destroy(); std::vector<Sf2FeatRow>().swap(rows); }
    bool empty() const { return rows.empty(); }
    void show() { to_waiting(); }
    /* What the picture of the page depends on: the profile keeps it in a texture. */
    unsigned chosen_row() const { return chosen * 2u + (chosen < rows.size() && rows[chosen].taken ? 1u : 0u); }
    float place() const { return at; }

    void update(App &app, const ui::Input &in) {
        if (const int step = -in.updown(); step && !rows.empty()) {
            chosen = static_cast<unsigned>(std::clamp(static_cast<int>(chosen) + step, 0, static_cast<int>(rows.size()) - 1));
            run = 0;
        }
        const float to = static_cast<float>(chosen);
        if (run) { --run; at = to + (from - to) * static_cast<float>(run) / static_cast<float>(kRun); }
        else at += std::fabs(to - at) < 0.02f ? to - at : (to - at) * 0.25f;
        if (in.yes() && chosen < rows.size() && sf2_feats_take(&app.feats, rows[chosen].node)) {      /* 0x4a5da30c */
            if (special::edition(app.account)) {            /* special.h: the rubies of Special Edition in place of BonusPrize */
                const Sf2Tree &t = app.achievements.tree;
                const int32_t bonus = sf2_tree_integer(&t, rows[chosen].node, "BonusPrize", 0);
                app.account.bonus += special::feat_rubies(sf2_tree_attribute_or(&t, rows[chosen].node, "Name", ""), bonus) - bonus;
            }
            app.play("buy");
            app.dirty = true;
            read(app);
            count_notices(app);
            to_waiting();
        }
    }

    /* Icon 520 (as the rows of the Moves), from its centre the bar 185.5 and the number 175 to the right (0x4a5df770, 0x4a5ddca8). */
    void draw_list(const App &app, const ui::View &v, const ui::Atlas &parts, uint32_t frame) const {
        const auto *bar_empty = pictures.find("achiev_progress_empty");
        const auto *bar_full = pictures.find("Level_bar");
        const float pulse = 0.75f + 0.25f * std::sin(static_cast<float>(frame) * 0.1f);      /* SelectOpacity 127..255 */
        for (unsigned i = 0; i < rows.size(); ++i) {
            const float away = (static_cast<float>(i) - at) * kStep, y = 405.0f - away;
            if (std::fabs(away) > 340.0f) continue;
            const Sf2FeatRow &r = rows[i];
            const float fade = std::clamp(1.0f - 0.5f * std::fabs(away) / 272.0f, 0.5f, 1.0f);
            const bool waits = r.reached && !r.taken;
            if (i == chosen) ui::box(v, 640.0f, y, 398.0f, 118.0f, 0x30000000u);
            pictures.draw(v, sf2_tree_attribute_or(&app.achievements.tree, r.node, "Icon", ""), 520.0f, y, 1.0f, fade * (waits ? pulse : 1.0f));
            if (i == chosen || waits) parts.draw(v, "icons_kick_glow", 520.0f, y, 1.0f, (i == chosen ? 1.0f : 0.7f) * pulse * fade);
            if (bar_empty) pictures.draw(v, bar_empty, 705.5f, y + 20.0f, 212.0f / bar_empty->canvas_w, 1.0f, fade);
            const float fill = r.need > 0 ? std::clamp(static_cast<float>(r.value) / static_cast<float>(r.need), 0.0f, 1.0f) : 1.0f;
            if (bar_full) pictures.draw(v, bar_full, 705.5f, y + 20.0f, 212.0f / bar_full->canvas_w, 1.0f, fade, 0.0f, 0.0f, fill);
            char number[32];
            std::snprintf(number, sizeof(number), "%ld/%ld", static_cast<long>(std::min(r.value, r.need)), static_cast<long>(r.need));
            app.text.draw(v, r.value >= r.need ? app.word("achievement_Completed") : number, 695.0f, y - 20.0f, 64.0f, ui::faded(waits ? ui::kBrown : ui::kDark, fade), ui::kCentre, 230.0f);
        }
    }
    void draw_about(const App &app, const ui::View &v) const {
        constexpr float x = 984.0f, y = 405.0f;
        if (chosen >= rows.size()) return;
        const Sf2FeatRow &r = rows[chosen];
        const Sf2Tree &t = app.achievements.tree;
        app.text.draw(v, app.word(sf2_tree_attribute_or(&t, r.node, "Name", "")), x + 4.0f, y + 141.5f, 65.0f, ui::kDark, ui::kCentre, 244.0f);
        char words[640];
        const_cast<App &>(app).phrase(sf2_tree_attribute_or(&t, r.node, "Description", ""), words, sizeof(words));
        const bool waits = r.reached && !r.taken;
        const float top = y + 104.0f, bottom = y + (r.taken ? -175.0f : waits ? -76.0f : -114.0f), room = top - bottom;
        float size = 44.2f, step = 40.0f;
        ui::Paragraph p;
        p.set(app.text, words, size, 244.0f);
        while (p.count > 1u && static_cast<float>(p.count) * step > room && size > 26.0f) {
            size -= 2.0f;
            step = size * 0.92f;
            p.set(app.text, words, size, 244.0f);
        }
        p.draw(v, app.text, x + 4.0f, (top + bottom) * 0.5f, size, step, ui::kDark);
        if (r.taken) return;
        /* 0x4a5c2410: the reward stays until it is taken, 40 above the button (0x4a5c21b4). */
        const int32_t money = sf2_tree_integer(&t, r.node, "MoneyPrize", 0), prize = sf2_tree_integer(&t, r.node, "BonusPrize", 0);
        const int32_t bonus = special::edition(app.account) ? special::feat_rubies(sf2_tree_attribute_or(&t, r.node, "Name", ""), prize) : prize;
        char line[96];
        std::snprintf(line, sizeof(line), "%s %s%ld", app.word("achievementReward"), money > 0 ? "\xee\x80\x82" : "\xee\x80\x81", static_cast<long>(money > 0 ? money : bonus));
        if (money > 0 || bonus > 0) app.text.draw(v, line, x, y + (waits ? -107.0f : -147.0f), 52.0f, ui::kDark, ui::kCentre, 244.0f);
        if (waits) ui::button_cap(v, app, app.word("achievement_BtnReward"), "A", x, y - 157.0f, DialogSpec::Button::kBeigeButton, false, 242.0f);
    }
};
