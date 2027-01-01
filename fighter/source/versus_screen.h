#pragma once
#include "app.h"
#include "battle_data.h"
#include "fight_screen.h"
#include "windows.h"

/* What stands before a fight (0x4a3fe67c, docs/MAP_LAYOUT.md, 6): the row of the opponents (0x4a404a50), then the two fighters and VS
 * (0x4a40536c). In the row of a battle with bodyguards stand its fights, in any other the opponents of this fight, when there are two or more;
 * with Rounds 1 it comes before every one of them (0x4a40c1a8, 0x4a2a2584). A Survival has neither. Places are from the centre of the screen. It is a screen of
 * its own here and leaves before the arena is read: both do not fit into the memory of the Old 3DS. */
class VersusScreen {
public:
    static constexpr unsigned kMost = 8;

private:
    static constexpr float kFace = 1.0f / 0.9f;             /* the files of the portraits are made for the dialogs */
    static constexpr int kRow = 276, kPair = 204;           /* frames of both parts */
    static constexpr float kTurn = 26.45f * 0.017453293f;   /* of the stripe, clockwise (0x4a18c3f0) */

    ui::Atlas back, parts, hero, faces[kMost];
    float places[kMost]{}, start = 0.0f;
    unsigned count = 0, current = 0;
    uint32_t opponents = 1;
    bool fights = false;                                    /* in the row: the fights of a battle, not the opponents of one fight */
    int frame = 0;
    char names[2][96]{};

    static float part(int at, int from, int frames) { return std::clamp(static_cast<float>(at - from) / static_cast<float>(frames), 0.0f, 1.0f); }

    /* The portrait of the last opponent of a fight; with name also what he is called. */
    static bool opponent(const App &app, const char *file, uint32_t variant, ui::Atlas &face, char *name, size_t size) {
        TableFile<BattleSpec> battle;
        char path[128];
        if (variant > 1u) std::snprintf(path, sizeof(path), "romfs:/battle/%s.e1.v%lu.sf2", file, static_cast<unsigned long>(variant));
        else std::snprintf(path, sizeof(path), "romfs:/battle/%s.sf2", file);
        if (!battle.load(path, "BTTL", kTableVersion)) return false;
        if (name) std::snprintf(name, size, "%s", app.word(battle->names[1]));
        return face.load(battle->faces[1], true);
    }
    uint32_t variants(const char *file) {
        TableFile<BattleSpec> battle;
        char path[128];
        std::snprintf(path, sizeof(path), "romfs:/battle/%s.sf2", file);
        if (!battle.load(path, "BTTL", kTableVersion)) return 0u;
        opponents = battle->enemies;
        every = battle->rules->rounds <= 1u;
        FightScreen::tune_of(battle->music, tune);
        return battle->variants;
    }

public:
    char tune[40] = "";                                     /* of this contest (Music of stages.xml); it begins here */
    bool every = false;                                     /* one round with every opponent: the row comes before each */
    uint32_t drawn[kMost]{};                                /* the Warriors of all opponents of this fight */
    uint32_t variant = 1;                                   /* which Warrior of a Group was drawn: the fight takes the same one */

    /* fight: "zone|battle|number", folder: of the pack that has its files (move_pack.h). false: this fight begins at once, or its files are not here and the fight itself says so. */
    bool enter(const App &app, const char *fight, const char *folder) {
        leave();
        const Sf2Tree &t = app.stages.tree;
        uint32_t battle = SF2_TREE_NONE;
        const uint32_t node = sf2_stage_fight(&t, fight, &battle);
        if (node == SF2_TREE_NONE || battle == SF2_TREE_NONE) return false;
        const char *type = sf2_tree_attribute_or(&t, battle, "Type", "");
        for (const char *without : {"SURVIVE", "SURVIVAL", "RAID"}) if (!std::strcmp(type, without)) return false;
        char file[SF2_NAME], other[SF2_NAME + 32];
        std::snprintf(file, sizeof(file), "%s%s", folder, fight);
        for (char *c = file; *c; ++c) if (*c == '|') *c = '_';
        const uint32_t many = variants(file);
        variant = many > 1u ? 1u + static_cast<uint32_t>(svcGetSystemTick() >> 4) % many : 1u;
        fights = !std::strcmp(type, "BOSSES") || !std::strcmp(type, "BOSSES_REPLAYABLE") || !std::strcmp(type, "FINAL_BATTLE_TITAN");
        char own[80];
        app.player_face(own, sizeof(own));
        bool ok = many && back.load("romfs:/ui/versus_back.sf2", true) && parts.load("romfs:/ui/versus.sf2", true) && hero.load(own, true);
        std::snprintf(names[0], sizeof(names[0]), "%s", app.word("NAME_SHADOW"));
        if (ok && fights) {
            const char *cut = std::strrchr(file, '_');
            const int length = cut ? static_cast<int>(cut + 1 - file) : 0;
            for (uint32_t f = sf2_tree_child(&t, battle, "Fight"); ok && f != SF2_TREE_NONE && count < kMost; f = sf2_tree_next(&t, f, "Fight")) {
                const bool mine = f == node;
                if (mine) current = count;
                std::snprintf(other, sizeof(other), "%.*s%s", length, file, sf2_tree_attribute_or(&t, f, "Name", ""));
                ok = opponent(app, other, mine ? variant : 1u, faces[count], mine ? names[1] : nullptr, sizeof(names[1]));
                count += ok;
            }
        } else if (ok) {
            opponents = std::clamp<uint32_t>(opponents, 1u, kMost);
            ok = opponent(app, file, variant, faces[0], names[1], sizeof(names[1]));
            count = ok;
            drawn[0] = variant;
            for (uint32_t n = 2; ok && n <= opponents; ++n) {
                std::snprintf(other, sizeof(other), "%s.e%lu.v1", file, static_cast<unsigned long>(n));
                TableFile<BattleSpec> battle;
                char path[128];
                std::snprintf(path, sizeof(path), "romfs:/battle/%s.sf2", other);
                ok = battle.load(path, "BTTL", kTableVersion);
                if (!ok) break;
                drawn[n - 1u] = battle->variants > 1u ? 1u + static_cast<uint32_t>(svcGetSystemTick() >> 4) % battle->variants : 1u;
                battle.unload();
                std::snprintf(other, sizeof(other), "%s.e%lu.v%lu", file, static_cast<unsigned long>(n), static_cast<unsigned long>(drawn[n - 1u]));
                ok = opponent(app, other, 1u, faces[count], nullptr, 0);
                count += ok;
            }
        }
        if (!ok) { GameFiles::forgive(); leave(); return false; }
        place();
        return true;
    }
    /* Before the next opponent of a fight with one round each. number: from 1; drawn: which Warriors the first screen has shown. false: the fight goes on at once. */
    bool enter_next(const App &app, const char *fight, const char *folder, uint32_t number, const uint32_t before[kMost]) {
        leave();
        char file[SF2_NAME], other[SF2_NAME + 32];
        std::snprintf(file, sizeof(file), "%s%s", folder, fight);
        for (char *c = file; *c; ++c) if (*c == '|') *c = '_';
        fights = false;
        char own[80];
        app.player_face(own, sizeof(own));
        bool ok = variants(file) && number && number <= opponents && opponents <= kMost && back.load("romfs:/ui/versus_back.sf2", true) && parts.load("romfs:/ui/versus.sf2", true) && hero.load(own, true);
        std::snprintf(names[0], sizeof(names[0]), "%s", app.word("NAME_SHADOW"));
        for (uint32_t n = 1; ok && n <= opponents; ++n) {
            drawn[n - 1u] = std::max<uint32_t>(before[n - 1u], 1u);
            if (n == 1u) std::snprintf(other, sizeof(other), "%s", file);
            else std::snprintf(other, sizeof(other), "%s.e%lu.v%lu", file, static_cast<unsigned long>(n), static_cast<unsigned long>(drawn[n - 1u]));
            const bool mine = n == number;
            if (mine) current = count;
            ok = opponent(app, other, n == 1u ? drawn[0] : 1u, faces[count], mine ? names[1] : nullptr, sizeof(names[1]));
            count += ok;
        }
        if (!ok) { GameFiles::forgive(); leave(); return false; }
        place();
        return true;
    }
    bool open() const { return back.loaded(); }
    void leave() {
        back.destroy();
        parts.destroy();
        hero.destroy();
        for (auto &f : faces) f.destroy();
        count = current = 0;
        frame = 0;
    }
private:
    /* 0x4a404734: the next portrait 282 further, the boss at the end of his fights 352.5; the whole row waits behind the left edge. */
    void place() {
        float x = -352.5f;
        for (unsigned i = 0; i < count; ++i) places[i] = x += fights && i + 1u == count ? 352.5f : 282.0f;
        start = -200.0f - x - 640.0f;
        frame = count > 1u ? 0 : kRow;
    }

public:
    bool in_row() const { return frame < kRow; }
    int at() const { return frame; }

    /* false: the fight may begin. A press goes on to the next part; that is of the port. */
    bool update(const ui::Input &in) {
        ++frame;
        if (in.down & (KEY_A | KEY_B | KEY_START | KEY_TOUCH)) frame = in_row() ? kRow : kRow + kPair;
        return frame < kRow + kPair;
    }

    void draw(const App &app, float eye) const {
        if (!back.loaded()) return;
        back.draw(ui::deep(ui::kScreen, eye, 1.6f), "full", 640.0f, 384.0f, ui::cover(eye * 1.6f));
        if (in_row()) draw_row(eye);
        else draw_pair(app, eye, frame - kRow);
    }

private:
    void draw_row(float eye) const {
        const float go = part(frame, 6, 120), grow = part(frame, 156, 30);
        const float x = start + (-places[current] - start) * go;
        for (unsigned pass = 0; pass < 2u; ++pass)          /* the one of this fight lies above the others */
            for (unsigned i = 0; i < count; ++i) {
                if ((i == current) != (pass == 1u)) continue;
                const float own = fights && i + 1u == count ? 1.05f : 0.7f;
                const float scale = own * (i == current ? 1.0f + 0.5f * grow : 1.0f), alpha = i == current ? 1.0f : 1.0f - 128.0f / 255.0f * grow;
                const ui::View v = ui::deep(ui::kMiddle, eye, i == current ? 1.15f - 1.0f * grow : 1.15f);
                faces[i].draw(v, "face", x + places[i], 0.0f, scale * kFace, alpha);
                if (i < current) parts.draw(v, "botCompleted", x + places[i], 0.0f, scale, alpha);
            }
    }
    void draw_pair(const App &app, float eye, int at) const {
        /* 4-plane stereoscopic separation (ui::deep clamps negative values to 0):
         *   parchment (+1.6) -> diagonal stripe (+1.15) -> fighters (+0.55) -> VS emblem & names (0.0). */
        const ui::View stripe = ui::deep(ui::kMiddle, eye, 1.15f), fighters = ui::deep(ui::kMiddle, eye, 0.55f), sign = ui::kMiddle;
        /* 0x4a18c514: the stripe fills from the left to the right in 12 frames, the left half first. */
        const float full = 2.0f * part(at, 60, 12), c = std::cos(kTurn), s = std::sin(kTurn);
        static constexpr const char *kHalves[2] = {"Stripe_left", "Stripe_right"};
        for (unsigned i = 0; i < 2u; ++i) {
            const ui::Picture *p = parts.find(kHalves[i]);
            const float shown = std::clamp(full - static_cast<float>(i), 0.0f, 1.0f);
            if (!p || shown <= 0.0f) continue;
            const float along = (i ? 0.5f : -0.5f) * p->canvas_w + (i ? -1.0f : 1.0f) * (0.005f * p->canvas_w + 2.0f);      /* the smoothed edges are cut off and the halves lie over one another */
            parts.draw(stripe, p, 9.0f + along * c, 18.0f - along * s, 1.0f, 1.0f, 1.0f, kTurn, i ? 0.005f : 0.0f, i ? shown : std::min(shown, 0.995f));
        }
        const float come = part(at, 0, 24), fall = part(at, 36, 12);
        parts.draw(sign, "VS", 0.0f, 0.0f, 100.0f - 99.0f * fall, at < 36 ? 0.0f : fall);
        hero.draw(fighters, hero.find("face"), -940.0f + 630.0f * come, -90.0f, -kFace, kFace);
        faces[current].draw(fighters, "face", 940.0f - 630.0f * come, 122.0f, kFace);
        if (at < 84) return;
        app.title.draw(sign, names[0], -310.0f, 180.0f, 97.0f, 0xffa0d9ffu, ui::kCentre, 560.0f);
        app.title.draw(sign, names[1], 310.0f, -148.0f, 97.0f, 0xffa0d9ffu, ui::kCentre, 560.0f);
    }
};
