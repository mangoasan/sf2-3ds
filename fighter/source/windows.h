#pragma once
#include "notices.h"
#include "magic_ring.h"
#include "sf2/forge.h"

/* Windows of the original over a screen: docs/MENU_LAYOUT.md has the places and the addresses. Their parts are drawn around the
 * centre of the screen. The buttons of the original are for fingers; here one of them is chosen with the Circle Pad and pressed
 * with A, and all of them are on the bottom screen for a touch. */
namespace ui {
constexpr View kScreen{};
constexpr View kMiddle{200.0f, 120.0f, kUnit};

/* 0x4a692a9c: Btn<Colour>Left + Center + Right, 56 high, text 66. */
inline float button_width(const Font &font, const char *text, float *size) {
    const float t = font.width(text, 66.0f);
    *size = t > 267.0f ? 66.0f * 267.0f / t : 66.0f;
    return t <= 189.0f ? 242.0f : t <= 267.0f ? t / 0.781f : 342.0f;
}
inline void button(const View &v, const App &app, const char *text, float x, float y, DialogSpec::Button::Colour colour, bool chosen, float width = 0.0f, float alpha = 1.0f) {
    static const char *const names[3][2] = {{"BtnWhite", "BtnWhitePressed"}, {"BtnGreen", "BtnGreenPressed"}, {"BtnDark", "BtnDarkPressed"}};
    char part[32];
    float size;
    const float own = button_width(app.text, text, &size), w = width > 0.0f ? width : own;
    if (width > 0.0f && width < own) size *= width / own;
    const char *base = names[colour][chosen ? 1 : 0];
    const auto piece = [&](const char *end) { std::snprintf(part, sizeof(part), "%s%s", base, end); return app.common.find(part); };
    /* The inner column of Left and Right is half see-through in the atlas (the filter meets its empty edge): a thin dark line between the
     * pieces at some places of a pixel, in 2D and in 3D (console photos 0652, 0655). The middle lies under the inner halves of the ends,
     * whose last 2 units are not drawn; faded, the pieces only touch, so that nothing is laid twice. */
    const bool whole = alpha >= 1.0f;
    if (const Picture *p = piece("Center")) app.common.draw(v, p, x, y, (w - (whole ? 50.0f : 94.0f)) / p->canvas_w, 1.0f, alpha);
    app.common.draw(v, piece("Left"), x - w * 0.5f + 25.0f, y, 1.0f, 1.0f, alpha, 0.0f, 0.0f, 0.96f);
    app.common.draw(v, piece("Right"), x + w * 0.5f - 25.0f, y, 1.0f, 1.0f, alpha, 0.0f, 0.04f, 1.0f);
    app.text.draw(v, text, x, y, size, faded(chosen ? 0xff000000u : kDark, alpha));
}

/* A button of the console: L and R long dark pills; A, B, X, Y thin dark ring with a dark letter over the background (Switch style). */
constexpr float kCap = 60.0f, kInCap = 44.0f;
inline void cap(const View &v, const App &app, const char *key, float x, float y, float alpha = 1.0f, float size = kCap) {
    const bool shoulder = *key == 'L' || *key == 'R';
    if (!shoulder) {
        const u32 colour = faded(kDark, alpha);
        ring(v, x, y, size * 0.5f, std::max(2.6f, size * 0.075f), colour);
        /* 44 is an exact pre-cut bitmap of eng_text: crisp in both 2D and 3D. */
        const float letter = size >= 42.0f && size <= 48.0f ? 44.0f : size * 0.92f;
        app.numbers.draw(v, key, x, y + size * 0.02f, letter, colour);
        return;
    }
    const float r = size * 0.5f, side = size * 0.36f;
    for (unsigned ring_i = 0; ring_i < 2u; ++ring_i) {
        const float q = ring_i ? r * 0.86f : r;
        const u32 colour = faded(ring_i ? kDark : kBeige, alpha);
        box(v, x, y, side * 2.0f, q * 2.0f, colour);
        disc(v, x - side, y, q, colour);
        disc(v, x + side, y, q, colour);
    }
    app.text.draw(v, key, x, y + size * 0.02f, size * 1.08f / app.text.scale * 0.72f, faded(kBeige, alpha));
}
/* A button with a Switch-style key cap inside, to the right of its text. Shrinks text before it can touch the cap. */
inline void button_cap(const View &v, const App &app, const char *text, const char *key, float x, float y,
                       DialogSpec::Button::Colour colour, bool chosen, float max_width = 300.0f, float alpha = 1.0f) {
    constexpr float kGap = 12.0f, kSide = 68.0f;
    float size = 66.0f, tw = app.text.width(text, size);
    const float room = std::max(40.0f, max_width - kSide - kGap - kInCap);
    if (tw > room) { size *= room / tw; tw = room; }
    const float content = tw + kGap + kInCap;
    const float w = std::clamp(content + kSide, 242.0f, max_width);
    button(v, app, "", x, y, colour, chosen, w, alpha);
    const float left = x - content * 0.5f;
    app.text.draw(v, text, left + tw * 0.5f, y, size, faded(chosen ? 0xff000000u : kDark, alpha));
    cap(v, app, key, left + tw + kGap + kInCap * 0.5f, y, alpha, kInCap);
}
} // namespace ui

/* StoryDialog 0x4a3e641c and its relatives. One Line is one page; Multiline and the window without a portrait show all. */
class DialogView {
    ui::Paper paper;
    ui::Atlas face;
    ui::Paragraph page[DialogSpec::kLines];
    unsigned at = 0, chosen = SF2_BUTTON_RIGHT;
    bool has_face = false;
    float body = 0.0f;

    bool whole() const { return spec.type != DialogSpec::kRegular && spec.type != DialogSpec::kThree; }
    bool last() const { return whole() || at + 1u >= spec.count; }
    bool usable(unsigned b) const { return last() ? spec.buttons[b].there : b == SF2_BUTTON_RIGHT; }
    const char *label(unsigned b) const { return last() ? spec.buttons[b].text : spec.more[at]; }
    bool boxed() const { return spec.check[0] && last(); }
    static constexpr float kStep = 50.0f, kBig = 70.0f;
    /* Six lines of 65 stand between the name and the buttons. A longer text (eight lines in English, more in German) lay over the name: its
     * sentences go on the next page, with the button of the pages between. */
    static constexpr unsigned kRows = 6;
    void split(const App &app, float limit) {
        static DialogSpec from;
        ui::Paragraph test;
        from = spec;
        spec.count = 0;
        for (unsigned i = 0; i < from.count; ++i) {
            const char *rest = from.lines[i];
            test.measure(app.text, rest, 65.0f, limit);
            while (test.count > kRows && spec.count + (from.count - i) < DialogSpec::kLines) {
                const char *end = nullptr;
                for (const char *c = rest; *c;) {
                    const char *next = c;
                    const uint32_t code = ui::Font::next(next);
                    const bool latin_end = (code == '.' || code == '!' || code == '?') && *next == ' ';
                    const bool cjk_end = code == 0x3002u || code == 0xff01u || code == 0xff1fu;
                    if (!latin_end && !cjk_end) { c = next; continue; }
                    char part[sizeof(from.lines[0])];
                    std::snprintf(part, sizeof(part), "%.*s", static_cast<int>(next - rest), rest);
                    test.measure(app.text, part, 65.0f, limit);
                    if (test.count > kRows) break;
                    end = next;
                    c = next;
                }
                if (!end) break;
                std::snprintf(spec.lines[spec.count], sizeof(spec.lines[0]), "%.*s", static_cast<int>(end - rest), rest);
                std::snprintf(spec.more[spec.count], sizeof(spec.more[0]), "%s", app.word("dlgStoryBtnMore"));
                spec.big[spec.count++] = false;
                rest = end;
                while (*rest == ' ') ++rest;
                test.measure(app.text, rest, 65.0f, limit);
            }
            std::snprintf(spec.lines[spec.count], sizeof(spec.lines[0]), "%s", rest);
            std::snprintf(spec.more[spec.count], sizeof(spec.more[0]), "%s", from.more[i]);
            spec.big[spec.count++] = from.big[i];
        }
    }
    float height(unsigned i) const { return spec.big[i] ? kBig : kStep * static_cast<float>(page[i].count); }
    /* A picture as large as it is in the files, and the number in CarterOne_num_240 of the scale 2 (65 * 2 / 185): the new level. */
    static void big_line(const ui::View &v, const App &app, const char *text, float x, float y, bool left) {
        const char *rest = text;
        const ui::Picture *p = app.text.picture_of(ui::Font::next(rest));
        if (!p) rest = text;
        const float wide = (p ? p->canvas_w + 8.0f : 0.0f) + app.level.width(rest, 65.0f);
        float at = left ? x : x - wide * 0.5f;
        if (p) { app.common.draw(v, p, at + p->canvas_w * 0.5f, y); at += p->canvas_w + 8.0f; }
        app.level.draw(v, rest, at, y, 65.0f, ui::kDark, ui::kLeft);
    }
    void first_choice() { chosen = usable(SF2_BUTTON_RIGHT) ? SF2_BUTTON_RIGHT : usable(SF2_BUTTON_MIDDLE) ? SF2_BUTTON_MIDDLE : SF2_BUTTON_LEFT; }

public:
    DialogSpec spec{};
    bool open = false;
    uint32_t shown = 0;                                     /* windows so far, for the check of the build */
    bool checked = false;

    bool show(const App &app, const DialogSpec &what) {
        held = 0;
        spec = what;
        checked = spec.checked;
        if (spec.type == DialogSpec::kMultiline && spec.count == 1 && !spec.big[0]) spec.type = DialogSpec::kRegular;     /* drawn alike, and a long text can turn its page */
        if (!paper.loaded() && !paper.load()) return false;
        face.destroy();
        has_face = false;
        if (spec.image[0] && spec.type != DialogSpec::kNoAvatar) {
            char path[80];
            std::snprintf(path, sizeof(path), "romfs:/ui/face/%s.sf2", spec.image);
            has_face = face.load(path, true);
            if (!has_face) GameFiles::forgive();            /* a window without its picture is still a window */
        }
        const float limit = has_face ? 450.0f : spec.type == DialogSpec::kNoAvatar ? 500.0f : 700.0f;
        if (!whole() && !spec.check[0]) split(app, limit);
        for (unsigned i = 0; i < spec.count; ++i) page[i].set(app.text, spec.lines[i], 65.0f, limit);
        at = 0;
        first_choice();
        open = true;
        ++shown;
        return true;
    }
    void close() { open = false; held = 0; face.destroy(); paper.destroy(); }
    /* Answered, with the next Dialog of the quest perhaps a frame away: the roll stays as it is and the next one only changes its words,
     * as the original does between the lines of a bodyguard. No next one within kHold frames: closed. */
    static constexpr unsigned kHold = 8;
    unsigned held = 0;
    void hold() { open = false; held = kHold; }
    void tick() { if (held && !--held && !open) close(); }

    /* The button that ends the window, or -1. */
    int update(const ui::Input &in) {
        if (!open) return -1;
        static const unsigned order[3] = {SF2_BUTTON_LEFT, SF2_BUTTON_MIDDLE, SF2_BUTTON_RIGHT};
        if (const int step = in.across()) {
            int place = chosen == SF2_BUTTON_LEFT ? 0 : chosen == SF2_BUTTON_MIDDLE ? 1 : 2;
            for (place += step; place >= 0 && place < 3; place += step) if (usable(order[place])) { chosen = order[place]; break; }
        }
        if (spec.check[0] && last() && (in.down & KEY_Y)) checked = !checked;
        unsigned count = 0;
        for (unsigned b : order) count += usable(b);
        if (in.back() && last() && usable(SF2_BUTTON_LEFT) && count > 1u) return SF2_BUTTON_LEFT;       /* B: no */
        if (!in.yes()) return -1;
        if (!last()) { ++at; first_choice(); return -1; }
        return static_cast<int>(chosen);
    }

    void draw(const App &app, float eye) const {
        if (!open && !held) return;
        const ui::View v = ui::deep(ui::kMiddle, eye, -0.5f);
        ui::shade(0x7f000000u);
        if (spec.type == DialogSpec::kNoAvatar && !spec.check[0]) { draw_simple(app, v); return; }
        paper.fill(v, "Background_Center", 0.0f, 0.0f, 842.0f, 768.0f);
        if (const auto *p = paper.find("Background_left")) paper.draw(v, p, -420.0f - p->canvas_w * 0.5f, 0.0f);
        if (const auto *p = paper.find("Background_right")) paper.draw(v, p, 420.0f + p->canvas_w * 0.5f, 0.0f);
        app.common.draw(v, "MW_stripe", 0.0f, 250.0f);
        app.common.draw(v, "MW_Bottomstripe", 0.0f, -250.0f);
        app.title.draw(v, spec.title, 0.0f, 190.0f, 95.0f, ui::kBrown, ui::kCentre, 780.0f);
        const float x = has_face ? -83.75f : 0.0f;
        const ui::Align align = has_face ? ui::kLeft : ui::kCentre;
        if (has_face) face.draw(v, "face", -250.0f, 10.0f);
        /* Lines of 65 lie 50 apart (the recording of the original, 0x4a3e6e38), dark; the one with FontName carterOneLevel is 70 high. */
        const float middle = boxed() ? 35.0f : 10.0f;
        if (!whole()) page[at].draw(v, app.text, x, middle, 65.0f, kStep, ui::kDark, align);
        else {
            float high = 0.0f;
            for (unsigned i = 0; i < spec.count; ++i) high += height(i);
            float y = middle + high * 0.5f;
            for (unsigned i = 0; i < spec.count; y -= height(i++)) {
                if (spec.big[i]) big_line(v, app, spec.lines[i], x, y - kBig * 0.5f, has_face);
                else page[i].draw(v, app.text, x, y - height(i) * 0.5f, 65.0f, kStep, ui::kDark, align);
            }
        }
        if (boxed()) {                                      /* 0x4a3ea114: the pair stands 45 over the lower line, the buttons 65 higher */
            const float wide = std::min(app.text.width(spec.check, 50.0f), 560.0f), left = -(wide + 44.0f + 72.0f) * 0.5f;
            ui::cap(v, app, "Y", left + 22.0f, -205.0f, 1.0f, 44.0f);
            app.common.draw(v, "checkboxOff", left + 82.0f, -205.0f, 0.85f);
            if (checked) app.common.draw(v, "checkboxOn", left + 82.0f, -205.0f, 0.85f);
            app.text.draw(v, spec.check, left + 118.0f, -205.0f, 50.0f, ui::kDark, ui::kLeft, 560.0f);
        }
        const float lift = boxed() ? 65.0f : 0.0f;
        float size;
        const bool three = last() && spec.buttons[SF2_BUTTON_MIDDLE].there;
        if (three) {
            static const float places[3] = {-262.0f, 262.0f, 0.0f};
            for (unsigned b = 0; b < 3; ++b) if (usable(b)) ui::button(v, app, label(b), places[b], -185.0f + lift, spec.buttons[b].colour, chosen == b, 242.0f);
            return;
        }
        float right = 370.0f;
        for (unsigned b : {1u, 0u}) {
            if (!usable(b)) continue;
            const float w = ui::button_width(app.text, label(b), &size);
            ui::button(v, app, label(b), right - w * 0.5f, -190.0f + lift, spec.buttons[b].colour, chosen == b);
            right -= w + 30.0f;
        }
    }

private:
    /* SimpleDialog 0x4a324c4c: the window is as high as its text. */
    void draw_simple(const App &app, const ui::View &v) const {
        float high = 0.0f, size, buttons = 30.0f;
        for (unsigned i = 0; i < spec.count; ++i) high += height(i);
        const float q = high * 0.5f + 80.0f;
        for (unsigned b = 0; b < 3u; ++b) if (usable(b)) buttons += ui::button_width(app.text, label(b), &size) + 30.0f;
        const float wide = std::clamp(std::max(buttons, app.title.width(spec.title, 95.0f) + 60.0f), 550.0f, 840.0f);
        paper.fill(v, "Background_Center", 0.0f, 0.0f, wide + 2.0f, 768.0f);
        if (const auto *p = paper.find("Background_left")) paper.draw(v, p, -(wide + p->canvas_w) * 0.5f, 0.0f);
        if (const auto *p = paper.find("Background_right")) paper.draw(v, p, (wide + p->canvas_w) * 0.5f, 0.0f);
        app.common.draw(v, "MW_stripe", 0.0f, q + 40.0f);
        app.common.draw(v, "MW_Bottomstripe", 0.0f, -(q + 60.0f));
        app.title.draw(v, spec.title, 0.0f, q - 10.0f, 95.0f, ui::kBrown, ui::kCentre, wide - 60.0f);
        float y = high * 0.5f;
        for (unsigned i = 0; i < spec.count; y -= height(i++)) page[i].draw(v, app.text, 0.0f, y - height(i) * 0.5f, 65.0f, kStep, ui::kDark);
        const bool pair = usable(SF2_BUTTON_LEFT) && usable(SF2_BUTTON_RIGHT);
        for (unsigned b : {SF2_BUTTON_LEFT, SF2_BUTTON_MIDDLE, SF2_BUTTON_RIGHT}) {
            if (!usable(b)) continue;
            const float w = ui::button_width(app.text, label(b), &size);
            ui::button(v, app, label(b), pair && b != SF2_BUTTON_MIDDLE ? (b == SF2_BUTTON_LEFT ? -16.0f - w * 0.5f : 16.0f + w * 0.5f) : 0.0f, -(q + 10.0f), spec.buttons[b].colour, chosen == b);
        }
    }

};

/* 0x4a517cb8: the name of an act over the loading picture; 60 + 120 + 300 + 60 frames. */
class ActView {
    ui::Atlas back;
    char words[128] = "";
    unsigned frame = 0;

public:
    bool open = false;
    bool show(App &app, const char *key) {
        app.phrase(key, words, sizeof(words));
        frame = 0;
        open = back.load("romfs:/ui/loading.sf2", true);
        return open;
    }
    /* true: it is over. */
    bool update(App &app) {
        ++frame;
        if (frame <= 60u) app.music.volume(1.0f - static_cast<float>(frame) / 60.0f);
        if (frame == 60u) app.play_song("act");
        if (frame < 540u) return false;
        open = false;
        back.destroy();
        app.play_song("menu");
        return true;
    }
    void draw(const App &app, float eye) const {
        if (frame < 60u) { ui::shade(static_cast<u32>(frame * 255u / 60u) << 24); return; }
        back.draw(ui::deep(ui::kScreen, eye, 1.0f), "full", 640.0f, 384.0f, ui::cover(eye));
        ui::Paragraph lines;
        lines.set(app.title, words, 150.0f, 1200.0f);
        lines.draw(ui::kMiddle, app.title, 0.0f, 0.0f, 150.0f, 130.0f, ui::kSand);
        const unsigned dark = frame < 180u ? 255u - (frame - 60u) * 255u / 120u : frame < 480u ? 0u : (frame - 480u) * 255u / 60u;
        if (dark) ui::shade(dark << 24);
    }
};

/* The plank on top: level, energy, money (0x4a4ff53c, 0x4a4fb7c8). */
inline void draw_top_panel(const App &app, float eye) {
    const ui::View v = ui::deep(ui::kScreen, eye, -0.15f);
    if (const auto *p = app.common.find("Top_Panel")) app.common.draw(v, p, 640.0f, 720.0f, 1300.0f / p->canvas_w, 1.0f);
    constexpr float y = 730.0f, level = 288.75f, energy = 529.5f, money = 880.75f;
    char number[24];
    app.common.draw(v, "level", level - 80.5f, y);
    std::snprintf(number, sizeof(number), "%lu", static_cast<unsigned long>(app.account.level));
    app.numbers.draw(v, number, level - 35.5f, y, 50.0f, ui::kWhite, ui::kCentre, 36.0f);       /* 0x4a501b14: to the right of the star */
    const int64_t limit = sf2_account_threshold(&app.progress.tree, app.account.level);
    if (limit > 0) {
        app.common.draw(v, "level_bar_Empty_short", level + 47.5f, y);
        app.common.draw(v, app.common.find("level_bar_short"), level + 47.5f, y, 1.0f, 1.0f, 1.0f, 0.0f, 0.0f,
                        static_cast<float>(app.account.experience) / static_cast<float>(limit));
    } else app.common.draw(v, "max", level + 23.0f, y + 4.0f, 0.9f);
    app.common.draw(v, "unlimited_energy", energy, y);
    app.look_at_coins();
    app.common.draw(v, ui::coin_picture, money - 196.0f, y);
    std::snprintf(number, sizeof(number), "%lld", static_cast<long long>(app.coins(app.account.money)));
    app.numbers.draw(v, number, money - 165.0f, y, 50.0f, ui::kWhite, ui::kLeft, 130.0f);
    app.common.draw(v, "ruby", money - 5.0f, y);
    std::snprintf(number, sizeof(number), "%lld", static_cast<long long>(app.account.bonus));
    app.numbers.draw(v, number, money + 24.0f, y, 50.0f, ui::kWhite, ui::kLeft, 100.0f);
}

/* The roll with the screens, 0x4a1700b4: it opens in 15 frames. */
class MenuRoll {
    float open_part = 0.0f;
    unsigned chosen = 0;

public:
    static constexpr unsigned kItems = 5;
    static constexpr const char *kNames[kItems] = {"Dojo", "Map", "Shop", "Profile", "Settings"};
    bool open = false;
    int wanted(Scene scene) const { return scene == Scene::Dojo ? 0 : scene == Scene::Map ? 1 : scene == Scene::Shop ? 2 : scene == Scene::Profile ? 3 : -1; }

    void toggle(Scene scene) {
        open = !open;
        if (open) chosen = static_cast<unsigned>(std::max(0, wanted(scene)));
    }
    void close() { open = false; }
    void reset() { open = false; open_part = 0.0f; }
    bool seen() const { return open_part > 0.0f; }

    /* The chosen item, or -1. */
    int update(const ui::Input &in) {
        open_part = std::clamp(open_part + (open ? 1.0f : -1.0f) / 15.0f, 0.0f, 1.0f);
        if (!open) return -1;
        const int step = in.updown();
        chosen = static_cast<unsigned>((static_cast<int>(chosen + kItems) - step) % static_cast<int>(kItems));
        if (in.back()) open = false;
        if (!in.yes()) return -1;
        open = false;
        return static_cast<int>(chosen);
    }
    static int touched(const ui::Input &in) {
        for (unsigned i = 0; i < kItems; ++i) if (in.inside(64.0f * static_cast<float>(i), 80, 64, 80)) return static_cast<int>(i);
        return -1;
    }

    void draw(const App &app, const ui::Atlas &paper, Scene scene, float eye) const {
        if (open_part <= 0.0f) return;
        ui::shade(static_cast<u32>(127.0f * open_part) << 24);
        const ui::View v = ui::deep(ui::kScreen, eye, -0.5f);
        const float height = 620.0f * open_part, bottom = 692.0f - height;
        /* Only the open part of the paper is there: what hangs below the handle is cut by the order of drawing. */
        const float y = bottom + 384.0f;
        paper.fill(v, "Roll_MAP", 160.0f, (692.0f + bottom) * 0.5f, 206.0f, height);
        if (const auto *p = paper.find("Paper_left")) paper.draw(v, p, 28.0f, (692.0f + bottom) * 0.5f, 1.0f, height / p->canvas_h);
        if (const auto *p = paper.find("Paper_right")) paper.draw(v, p, 292.0f, (692.0f + bottom) * 0.5f, 1.0f, height / p->canvas_h);
        (void)y;
        char name[32];
        const int here = wanted(scene);
        for (unsigned i = 0; i < kItems; ++i) {
            const float at = 630.0f - 124.0f * static_cast<float>(i);
            if (at - 40.0f < bottom) continue;
            std::snprintf(name, sizeof(name), "%s_%s", kNames[i], i == chosen ? "pushed" : static_cast<int>(i) == here ? "active" : "normal");
            app.common.draw(v, name, 160.0f, at, i == chosen ? 1.08f : 1.0f);
            if (i == 3u) draw_notice(app, v, 160.0f, at, app.rewards_waiting + app.perks_waiting);
        }
        const float handle = bottom - 27.5f;
        app.common.fill(v, "MenuRoll_center", 160.0f, handle, 166.0f, 57.0f);
        app.common.draw(v, "MenuRoll_left", 160.0f - 121.0f, handle);
        app.common.draw(v, "MenuRoll_right", 160.0f + 121.0f, handle);
        app.text.draw(v, app.word("menu"), 160.0f, handle, 62.0f, ui::kDark, ui::kCentre, 150.0f);
    }
    /* The bottom screen of the menus: the five screens and nothing else, on the paper and between the lines of the windows (0x4a31ba7c).
     * quiet: a window of the top screen waits for an answer, the buttons rest. */
    static void draw_bar(const App &app, const ui::Atlas &paper, Scene scene, bool quiet) {
        const ui::View v{};
        paper.fill(v, "Background_Center", 512.0f, 384.0f, 1028.0f, 772.0f);
        app.common.draw(v, "MW_stripe", 512.0f, 590.0f, 1.5f);
        app.common.draw(v, "MW_Bottomstripe", 512.0f, 178.0f, 1.5f);
        static const Scene scenes[4] = {Scene::Dojo, Scene::Map, Scene::Shop, Scene::Profile};
        char name[32];
        for (unsigned i = 0; i < kItems; ++i) {
            std::snprintf(name, sizeof(name), "%s_%s", kNames[i], i < 4u && scenes[i] == scene ? "active" : "normal");
            app.common.draw(v, name, (32.0f + 64.0f * static_cast<float>(i)) / ui::kUnit, 384.0f, 1.4f, quiet ? 0.45f : 1.0f);
            if (i == 3u) draw_notice(app, v, (32.0f + 64.0f * static_cast<float>(i)) / ui::kUnit, 384.0f, app.rewards_waiting + app.perks_waiting, 1.4f, quiet ? 0.45f : 1.0f);
        }
    }
};

/* SettingsDialog 0x4a3e24bc without its network lines; the line of the 800 columns is of the port. */
class SettingsView {
    ui::Paper paper;
    ui::Atlas icons;
    unsigned chosen = 0, cheat = 0, ctrl_page = 0;
    bool sure = false, cheats = false, controls = false;     /* cheats: cheat roll; controls: stylized 3DS diagram */
    char said[64] = "";
    unsigned said_frames = 0;

    void tell(const char *text) { std::snprintf(said, sizeof(said), "%s", text); said_frames = 90u; }
    /* The amounts of the gifts of the cheats: fixed steps, Left and Right move along them. */
    static constexpr int32_t kCoinSteps[] = {1, 10, 50, 100, 500, 1000, 2000, 3000, 4000, 5000, 6000, 7000, 8000, 9000, 10000,
                                             20000, 50000, 100000, 200000, 500000, 1000000};
    static constexpr int32_t kRubySteps[] = {1, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 150, 200, 250, 300, 350, 400, 450, 500};
    static constexpr int32_t kForgeSteps[] = {10, 50, 100, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000, 250000, 500000, 1000000};
    static constexpr unsigned kCoinCount = sizeof(kCoinSteps) / sizeof(kCoinSteps[0]), kRubyCount = sizeof(kRubySteps) / sizeof(kRubySteps[0]),
                              kForgeCount = sizeof(kForgeSteps) / sizeof(kForgeSteps[0]);
    unsigned coin_step = 14, ruby_step = 11, forge_step[SF2_FORGE_MATERIALS] = {7, 6, 4};       /* 10 000 coins, 100 rubies, 10 000/5 000/1 000 energy */
    int32_t amount(unsigned row) const { return row == 0u ? kCoinSteps[coin_step] : row == 1u ? kRubySteps[ruby_step] : kForgeSteps[forge_step[row - 2u]]; }
    static const char *currency_icon(unsigned row) {
        static constexpr const char *kIcons[5] = {"\xee\x80\x82", "\xee\x80\x81", "\xee\x80\x85", "\xee\x80\x86", "\xee\x80\x87"};
        return kIcons[row < 5u ? row : 0u];
    }
    /* 1 000 000 or 1,000,000 */
    static void grouped(int64_t n, bool use_space, char *out, size_t size) {
        char digits[24];
        const int length = std::snprintf(digits, sizeof(digits), "%lld", static_cast<long long>(n));
        size_t at = 0;
        for (int i = 0; i < length && at + 2u < size; ++i) {
            if (i && (length - i) % 3 == 0 && digits[i - 1] != '-') out[at++] = use_space ? ' ' : ',';
            out[at++] = digits[i];
        }
        out[at] = 0;
    }
    /* The cheats change only the purse, the forge materials, the level and two switches of the fight (special.h): no quest, no item, no fight of the story. */
    void use_cheat(App &app) {
        Sf2Account &a = app.account;
        const bool sep = app.lang().space_group;
        app.dirty = true;
        char number[24], text[64];
        switch (cheat) {
        case 0: case 1:
            grouped(amount(cheat), sep, number, sizeof(number));
            if (cheat == 0) a.money += amount(0) * sf2_account_unit(&a);
            else a.bonus += amount(1);
            std::snprintf(text, sizeof(text), "+%s %s", number, currency_icon(cheat));
            app.play("buy");
            tell(text);
            break;
        case 2: case 3: case 4: {
            const unsigned mat = cheat - 2u;
            const int32_t add = amount(cheat);
            sf2_forge_add(&a, mat, add);
            grouped(add, sep, number, sizeof(number));
            std::snprintf(text, sizeof(text), "+%s %s", number, currency_icon(cheat));
            app.play("buy");
            tell(text);
            break;
        }
        case 5: {                                           /* what is missing to the next threshold, as a fight would give it */
            const int64_t limit = sf2_account_threshold(&app.progress.tree, a.level);
            const uint32_t before = a.level;
            if (limit > 0) (void)sf2_account_experience(&a, &app.progress.tree, std::max<int64_t>(1, limit - a.experience));
            if (a.level > before) { app.play("learn"); count_notices(app); tell(app.port_word(PortText::kLevelUp)); }
            else tell(app.port_word(PortText::kLastLevel));
            break;
        }
        case 6: special::set_flag(a, special::kImmortal, !special::flag(a, special::kImmortal)); app.play("buy"); break;
        case 7: special::set_flag(a, special::kWeak, !special::flag(a, special::kWeak)); app.play("buy"); break;
        default: break;
        }
    }
    void step_language(App &app, int delta) {
        const unsigned cur = port_language_index(app.language);
        const unsigned next = static_cast<unsigned>((static_cast<int>(cur + kPortLanguageCount) + delta) % static_cast<int>(kPortLanguageCount));
        app.load_language(kPortLanguages[next].code);
        app.dirty = true;
        language_changed = true;
    }

public:
    static constexpr unsigned kRows = 7;                    /* music, sound, language, controls, Special Edition, cheats, new game */
    static constexpr unsigned kCheats = 8;                  /* coins, rubies, green/red/purple energy, level, immortal, weak enemy */
    bool open = false, language_changed = false;
    enum Result { kNothing, kClosed, kReset };

    bool show() {
        open = paper.load() && icons.load("romfs:/ui/settings.sf2", true);
        chosen = cheat = ctrl_page = 0;
        sure = language_changed = cheats = controls = false;
        said_frames = 0;
        return open;
    }
    void close() { open = false; paper.destroy(); icons.destroy(); }
    Result update(App &app, const ui::Input &in) {
        if (said_frames) --said_frames;
        if (controls) {
            if (in.down & (KEY_L | KEY_R)) ctrl_page ^= 1u;
            else if (in.across()) ctrl_page ^= 1u;
            if (in.back() || (in.down & KEY_START)) { controls = false; return kNothing; }
            return kNothing;
        }
        if (cheats) {                                       /* B: back to the settings */
            if (const int step = in.updown()) { cheat = static_cast<unsigned>((static_cast<int>(cheat + kCheats) - step) % static_cast<int>(kCheats)); said_frames = 0; }
            if (const int step = in.across(); step && cheat < 5u) {      /* the amount: one fixed step, no wrap */
                unsigned &at = cheat == 0u ? coin_step : cheat == 1u ? ruby_step : forge_step[cheat - 2u];
                const unsigned last = (cheat == 0u ? kCoinCount : cheat == 1u ? kRubyCount : kForgeCount) - 1u;
                const unsigned to = step > 0 ? std::min(last, at + 1u) : at ? at - 1u : 0u;
                if (to != at) { at = to; said_frames = 0; }
            }
            if (in.back() || (in.down & KEY_START)) { cheats = false; said_frames = 0; return kNothing; }
            if (in.yes()) use_cheat(app);
            return kNothing;
        }
        if (const int step = in.updown()) { chosen = static_cast<unsigned>((static_cast<int>(chosen + kRows) - step) % static_cast<int>(kRows)); sure = false; }
        if (chosen == 2u) {
            if (const int step = in.across()) { step_language(app, step); return kNothing; }
        }
        if (in.back() || (in.down & KEY_START)) return kClosed;
        if (!in.yes()) return kNothing;
        Sf2Account &a = app.account;
        app.dirty = true;
        if (chosen == 0) { a.music = !a.music; app.play_song(a.music ? "menu" : ""); }
        else if (chosen == 1) { a.sound = !a.sound; app.play("buy"); }
        else if (chosen == 2) step_language(app, 1);
        else if (chosen == 3) { controls = true; ctrl_page = 0; }
        else if (chosen == 4) { special::set_flag(a, special::kEdition, !special::edition(a)); app.play("buy"); }
        else if (chosen == 5) { cheats = true; cheat = 0; said_frames = 0; }
        else if (sure) return kReset;
        else sure = true;
        return kNothing;
    }
    const char *row(const App &app, unsigned i) const {
        return i == 0 ? app.word("Settings_Music") : i == 1 ? app.word("Settings_Sound") : i == 2 ? app.word("Settings_Language") :
            i == 3 ? app.port_word(PortText::kControls) : i == 4 ? "Special Edition" : i == 5 ? app.port_word(PortText::kCheats) :
            app.port_word(sure ? PortText::kConfirmReset : PortText::kNewGame);
    }
    const char *cheat_row(const App &app, unsigned i) const {
        static constexpr PortText kIds[kCheats] = {
            PortText::kGiveCoins, PortText::kGiveRubies,
            PortText::kGreenEnergy, PortText::kRedEnergy, PortText::kPurpleEnergy,
            PortText::kPlusLevel, PortText::kImmortal, PortText::kWeakEnemy
        };
        return app.port_word(kIds[i]);
    }
    /* Rounded rectangle built cleanly from ui::box + 4 corner discs (for true Nintendo 3DS silhouette). */
    static void rbox(const ui::View &v, float x, float y, float w, float h, float r, u32 colour) {
        r = std::min(r, std::min(w, h) * 0.5f);
        ui::box(v, x, y, w - 2.0f * r, h, colour);
        ui::box(v, x, y, w, h - 2.0f * r, colour);
        const float dx = w * 0.5f - r, dy = h * 0.5f - r;
        ui::disc(v, x - dx, y - dy, r, colour);
        ui::disc(v, x + dx, y - dy, r, colour);
        ui::disc(v, x - dx, y + dy, r, colour);
        ui::disc(v, x + dx, y + dy, r, colour);
    }
    /* Minimalist Nintendo 3DS glyph next to the Controls row in Settings. */
    static void draw_mini_3ds(const ui::View &v, float x, float y, u32 ink) {
        constexpr u32 kBody = 0xffcde0e8u, kScreen = 0xffe4eff4u;
        rbox(v, x, y + 11.0f, 38.0f, 20.0f, 4.0f, ink);
        rbox(v, x, y + 11.0f, 34.0f, 16.0f, 3.0f, kBody);
        ui::box(v, x, y + 11.0f, 22.0f, 12.0f, ink);
        ui::box(v, x, y + 11.0f, 18.0f, 9.0f, kScreen);
        ui::box(v, x, y - 0.5f, 38.0f, 3.0f, ink);
        rbox(v, x, y - 12.0f, 38.0f, 20.0f, 4.0f, ink);
        rbox(v, x, y - 12.0f, 34.0f, 16.0f, 3.0f, kBody);
        ui::box(v, x, y - 11.5f, 16.0f, 11.0f, ink);
        ui::box(v, x, y - 11.5f, 13.0f, 8.5f, kScreen);
        ui::disc(v, x - 12.5f, y - 10.5f, 2.5f, ink);
        ui::disc(v, x + 12.5f, y - 11.5f, 2.5f, ink);
    }
    /* Ultra-clean thin 1.6px orthogonal leader line (Nintendo e-Manual aesthetic). */
    static void thin_line(const ui::View &v, float x0, float y0, float xm, float x1, float y1) {
        constexpr float kW = 1.8f;
        constexpr u32 kInk = 0xa81b252fu;
        const auto hseg = [&](float a, float b, float y) { ui::box(v, (a + b) * 0.5f, y, std::fabs(b - a) + kW, kW, kInk); };
        const auto vseg = [&](float x, float a, float b) { ui::box(v, x, (a + b) * 0.5f, kW, std::fabs(b - a) + kW, kInk); };
        hseg(x0, xm, y0);
        if (std::fabs(y1 - y0) > 0.5f) vseg(xm, y0, y1);
        if (std::fabs(x1 - xm) > 0.5f) hseg(xm, x1, y1);
        ui::disc(v, x1, y1, 2.8f, ui::kDark);
    }
    void draw_controls(const App &app, const ui::View &v) const {
        /* Clean, minimalist real Nintendo 3DS schematic (Nintendo e-Manual proportions: 5:3 top, 4:3 bottom, rounded shell). */
        paper.fill(v, "Background_Center", 0.0f, 0.0f, 942.0f, 768.0f);
        if (const auto *p = paper.find("Background_left")) paper.draw(v, p, -470.0f - p->canvas_w * 0.5f, 0.0f);
        if (const auto *p = paper.find("Background_right")) paper.draw(v, p, 470.0f + p->canvas_w * 0.5f, 0.0f);
        app.common.draw(v, "MW_stripe", 0.0f, 304.0f, 1.32f);
        app.common.draw(v, "MW_Bottomstripe", 0.0f, -304.0f, 1.98f);

        /* Minimalist 2-word tab switcher at top: Battle  |  Menu (L/R or Left/Right). */
        const bool battle = ctrl_page == 0u;
        const float tx_l = -105.0f, tx_r = 105.0f, ty = 236.0f;
        app.title.draw(v, app.port_word(PortText::kCtrlBattle), tx_l, ty, 64.0f, battle ? ui::kBrown : ui::faded(ui::kDark, 0.42f), ui::kCentre, 190.0f);
        app.title.draw(v, app.port_word(PortText::kCtrlMenus), tx_r, ty, 64.0f, !battle ? ui::kBrown : ui::faded(ui::kDark, 0.42f), ui::kCentre, 190.0f);
        ui::box(v, 0.0f, ty, 2.0f, 34.0f, ui::faded(ui::kDark, 0.28f));
        ui::box(v, battle ? tx_l : tx_r, ty - 30.0f, 136.0f, 3.5f, ui::kBrown);

        /* --- Real Nintendo 3DS / 3DS XL open hardware silhouette (centered at x=0, y=14) --- */
        constexpr u32 kOutline = 0xff22252au;               /* charcoal graphite contour */
        constexpr u32 kShell = 0xffd2dde3u;                 /* matte pearl-white/cream 3DS shell (ABGR) */
        constexpr u32 kShellShade = 0xffbac6ceu;            /* subtle recessed shell shade */
        constexpr u32 kBezel = 0xff24262bu;                 /* glossy black top-screen glass bezel */
        constexpr u32 kLcd = 0xffeef2f5u;                   /* clean minimalist LCD surface */
        constexpr u32 kLcdEdge = 0xff9aa6aeu;               /* thin LCD border */
        constexpr u32 kBtnFace = 0xffe2eaefu;               /* clean matte button face */
        constexpr u32 kHinge = 0xffb2bec6u;                 /* cylindrical hinge body */

        /* Subtle L / R shoulder bumpers tucked behind top corners of lower half */
        rbox(v, -124.0f, 10.0f, 54.0f, 22.0f, 8.0f, kOutline);
        rbox(v, -124.0f, 10.0f, 49.0f, 17.0f, 6.5f, kShellShade);
        rbox(v, 124.0f, 10.0f, 54.0f, 22.0f, 8.0f, kOutline);
        rbox(v, 124.0f, 10.0f, 49.0f, 17.0f, 6.5f, kShellShade);

        /* Top clam-shell lid (rounded 306 x 154, center y = +94) */
        rbox(v, 0.0f, 94.0f, 306.0f, 154.0f, 16.0f, kOutline);
        rbox(v, 0.0f, 94.0f, 300.0f, 148.0f, 14.0f, kShell);
        /* Top camera lens centered above top screen */
        ui::disc(v, 0.0f, 157.0f, 4.5f, kOutline);
        ui::disc(v, 0.0f, 157.0f, 2.0f, kShellShade);
        /* Glossy black top-screen glass bezel + exact 5:3 widescreen LCD (190 x 114) */
        rbox(v, 0.0f, 92.0f, 206.0f, 124.0f, 5.0f, kBezel);
        ui::box(v, 0.0f, 92.0f, 190.0f, 114.0f, kLcd);
        /* Left & right 6-dot speaker grilles flanking top screen */
        for (const float gx : {-126.0f, 126.0f}) {
            for (const float dy : {-10.0f, 0.0f, 10.0f}) {
                ui::disc(v, gx - 5.0f, 94.0f + dy, 2.0f, kOutline);
                ui::disc(v, gx + 5.0f, 94.0f + dy, 2.0f, kOutline);
            }
        }
        /* Signature 3DS 3D depth slider on right edge of upper lid */
        ui::box(v, 145.0f, 108.0f, 3.5f, 34.0f, kShellShade);
        rbox(v, 145.0f, 114.0f, 7.0f, 12.0f, 2.5f, kOutline);

        /* Cylindrical center hinge (w = 306, h = 18, center y = +12) */
        rbox(v, 0.0f, 12.0f, 308.0f, 18.0f, 7.0f, kOutline);
        rbox(v, 0.0f, 12.0f, 302.0f, 13.0f, 5.5f, kHinge);
        ui::box(v, 0.0f, 15.0f, 294.0f, 2.5f, kShell);      /* subtle cylindrical highlight */
        ui::box(v, -110.0f, 12.0f, 2.0f, 14.0f, kOutline);  /* left hinge seam */
        ui::box(v, 110.0f, 12.0f, 2.0f, 14.0f, kOutline);   /* right hinge seam */

        /* Lower body (rounded 306 x 162, center y = -74) */
        rbox(v, 0.0f, -74.0f, 306.0f, 162.0f, 16.0f, kOutline);
        rbox(v, 0.0f, -74.0f, 300.0f, 156.0f, 14.0f, kShell);

        /* Exact 4:3 bottom touch LCD (148 x 111, center y = -63) */
        rbox(v, 0.0f, -63.0f, 156.0f, 118.0f, 3.5f, kLcdEdge);
        ui::box(v, 0.0f, -63.0f, 148.0f, 111.0f, kLcd);

        /* Real 3DS lower bar: SELECT · HOME · START directly beneath bottom screen (y = -136) */
        rbox(v, -46.0f, -136.0f, 36.0f, 11.0f, 4.0f, kOutline);
        rbox(v, -46.0f, -136.0f, 33.0f, 8.0f, 3.0f, kBtnFace);
        rbox(v, 0.0f, -136.0f, 42.0f, 12.0f, 4.5f, kOutline);
        rbox(v, 0.0f, -136.0f, 39.0f, 9.0f, 3.5f, kBtnFace);
        rbox(v, 46.0f, -136.0f, 36.0f, 11.0f, 4.0f, kOutline);
        rbox(v, 46.0f, -136.0f, 33.0f, 8.0f, 3.0f, kBtnFace);

        /* Real Circle Pad (left upper, center -114, -36) */
        ui::disc(v, -114.0f, -36.0f, 23.0f, kShellShade);
        ui::disc(v, -114.0f, -36.0f, 20.5f, kOutline);
        ui::disc(v, -114.0f, -36.0f, 18.0f, kBtnFace);
        ui::ring(v, -114.0f, -36.0f, 13.0f, 1.5f, kShellShade);

        /* Real D-Pad (left lower, center -114, -96) */
        rbox(v, -114.0f, -96.0f, 40.0f, 14.0f, 3.0f, kOutline);
        rbox(v, -114.0f, -96.0f, 14.0f, 40.0f, 3.0f, kOutline);
        rbox(v, -114.0f, -96.0f, 36.0f, 10.0f, 2.0f, kBtnFace);
        rbox(v, -114.0f, -96.0f, 10.0f, 36.0f, 2.0f, kBtnFace);
        ui::disc(v, -114.0f, -96.0f, 3.0f, kShellShade);

        /* Real ABXY diamond (right, center +114, -56): X top, Y left, A right, B bottom */
        struct FaceBtn { const char *k; float x, y; };
        const FaceBtn faces[4] = {{"X", 114.0f, -34.0f}, {"Y", 92.0f, -56.0f}, {"A", 136.0f, -56.0f}, {"B", 114.0f, -78.0f}};
        for (const auto &b : faces) {
            ui::disc(v, b.x, b.y, 11.5f, kOutline);
            ui::disc(v, b.x, b.y, 9.5f, kBtnFace);
            app.numbers.draw(v, b.k, b.x, b.y + 1.0f, 23.0f, kOutline);
        }
        /* Power button indicator dot on bottom-right bezel */
        ui::disc(v, 118.0f, -132.0f, 4.0f, kOutline);
        ui::disc(v, 118.0f, -132.0f, 2.2f, kShellShade);

        /* --- Minimalist callout labels: short 1-2 words, zero clutter --- */
        constexpr float kLbl = 44.0f;

        /* Left side: Tabs (L, menu mode only) + clean bracket grouping Circle Pad & D-Pad -> Move / Select */
        if (!battle) {
            thin_line(v, -190.0f, 14.0f, -170.0f, -148.0f, 14.0f);
            app.text.draw(v, app.port_word(PortText::kCtrlTabs), -202.0f, 14.0f, kLbl, ui::kDark, ui::kRight, 245.0f);
        }
        /* Minimal bracket connecting Circle Pad (-114,-36) and D-Pad (-114,-96) to one clean label at y = -66 */
        {
            constexpr float kW = 1.8f;
            constexpr u32 kInk = 0xa81b252fu;
            ui::box(v, (-168.0f - 138.0f) * 0.5f, -36.0f, 30.0f + kW, kW, kInk);
            ui::box(v, (-168.0f - 138.0f) * 0.5f, -96.0f, 30.0f + kW, kW, kInk);
            ui::box(v, -168.0f, -66.0f, kW, 60.0f + kW, kInk);
            ui::box(v, (-190.0f - 168.0f) * 0.5f, -66.0f, 22.0f + kW, kW, kInk);
            ui::disc(v, -138.0f, -36.0f, 2.8f, ui::kDark);
            ui::disc(v, -138.0f, -96.0f, 2.8f, ui::kDark);
            app.text.draw(v, app.port_word(battle ? PortText::kCtrlMove : PortText::kCtrlNav), -202.0f, -66.0f, kLbl, ui::kDark, ui::kRight, 245.0f);
        }

        /* Right side: X, A, B, Y, START — clean non-crossing thin lines */
        thin_line(v, 190.0f, 14.0f, 114.0f, 114.0f, -22.5f);
        app.text.draw(v, app.port_word(battle ? PortText::kCtrlMagic : PortText::kCtrlEquip), 202.0f, 14.0f, kLbl, ui::kDark, ui::kLeft, 250.0f);

        thin_line(v, 190.0f, -36.0f, 168.0f, 147.5f, -56.0f);
        app.text.draw(v, app.port_word(battle ? PortText::kCtrlPunch : PortText::kCtrlConfirm), 202.0f, -36.0f, kLbl, ui::kDark, ui::kLeft, 250.0f);

        thin_line(v, 190.0f, -86.0f, 164.0f, 125.5f, -78.0f);
        app.text.draw(v, app.port_word(battle ? PortText::kCtrlKick : PortText::kCtrlBack), 202.0f, -86.0f, kLbl, ui::kDark, ui::kLeft, 250.0f);

        /* Y routed cleanly below B at y = -104 -> up to Y (92, -67.5) */
        {
            constexpr float kW = 1.8f;
            constexpr u32 kInk = 0xa81b252fu;
            ui::box(v, (190.0f + 162.0f) * 0.5f, -132.0f, 28.0f + kW, kW, kInk);
            ui::box(v, 162.0f, (-132.0f - 104.0f) * 0.5f, kW, 28.0f + kW, kInk);
            ui::box(v, (162.0f + 92.0f) * 0.5f, -104.0f, 70.0f + kW, kW, kInk);
            ui::box(v, 92.0f, (-104.0f - 67.5f) * 0.5f, kW, 36.5f + kW, kInk);
            ui::disc(v, 92.0f, -67.5f, 2.8f, ui::kDark);
            app.text.draw(v, app.port_word(battle ? PortText::kCtrlRanged : PortText::kCtrlRubies), 202.0f, -132.0f, kLbl, ui::kDark, ui::kLeft, 250.0f);
        }

        /* START cleanly below the console (x = 46, y = -142 -> y = -182) */
        thin_line(v, 94.0f, -182.0f, 46.0f, 46.0f, -142.0f);
        app.text.draw(v, app.port_word(battle ? PortText::kCtrlPause : PortText::kCtrlMenuRoll), 106.0f, -182.0f, kLbl, ui::kDark, ui::kLeft, 260.0f);

        ui::button(v, app, app.word("Settings_Back"), 0.0f, -250.0f, DialogSpec::Button::kRedButton, false);
    }
    void draw(const App &app, float eye) const {
        const ui::View v = ui::deep(ui::kMiddle, eye, -0.5f);
        ui::shade(0x7f000000u);
        if (controls) { draw_controls(app, v); return; }
        paper.fill(v, "Background_Center", 0.0f, 0.0f, 772.0f, 768.0f);
        if (const auto *p = paper.find("Background_left")) paper.draw(v, p, -385.0f - p->canvas_w * 0.5f, 0.0f);
        if (const auto *p = paper.find("Background_right")) paper.draw(v, p, 385.0f + p->canvas_w * 0.5f, 0.0f);
        app.common.draw(v, "MW_stripe", 0.0f, 300.0f, 1.1f);
        app.common.draw(v, "MW_Bottomstripe", 0.0f, -300.0f, 1.65f);
        const Sf2Account &a = app.account;
        const bool sep = app.lang().space_group;
        /* Seven rows of 59 between the title and the button: text 52, the chosen one on a band of 54. */
        constexpr float kTop = 176.0f, kStep = 59.0f, kText = 52.0f;
        const auto on_off = [&](bool on, float y, bool chosen_row, float size = 52.0f) {
            app.text.draw(v, app.port_word(on ? PortText::kOn : PortText::kOff), 305.0f, y, size, chosen_row ? ui::kBrown : ui::kDark, ui::kRight, 130.0f);
        };
        if (cheats) {
            app.look_at_coins();
            app.title.draw(v, app.port_word(PortText::kCheats), 0.0f, 245.0f, 95.0f, ui::kBrown, ui::kCentre, 640.0f);
            constexpr float kCTop = 182.0f, kCStep = 44.0f, kCText = 42.0f;
            for (unsigned i = 0; i < kCheats; ++i) {
                const float y = kCTop - kCStep * static_cast<float>(i);
                if (i == cheat) ui::box(v, 0.0f, y, 660.0f, 40.0f, 0x40243e67u);
                app.text.draw(v, cheat_row(app, i), -305.0f, y, kCText, i == cheat ? ui::kBrown : ui::kDark, ui::kLeft, i >= 5u ? 460.0f : 230.0f);
                if (i < 5u) {                               /* owned with real currency icon in middle, grant step at right */
                    char own[24], add[24], text[48];
                    const int64_t has = i == 0u ? app.coins(a.money) : i == 1u ? a.bonus : sf2_forge_material(&a, i - 2u);
                    grouped(has, sep, own, sizeof(own));
                    std::snprintf(text, sizeof(text), "%s %s", currency_icon(i), own);
                    app.text.draw(v, text, 95.0f, y, kCText * 0.92f, ui::faded(ui::kDark, 0.78f), ui::kRight, 175.0f);
                    grouped(amount(i), sep, add, sizeof(add));
                    std::snprintf(text, sizeof(text), "+%s %s", add, currency_icon(i));
                    app.text.draw(v, text, 305.0f, y, kCText, i == cheat ? ui::kBrown : ui::kDark, ui::kRight, 200.0f);
                }
                if (i == 6u) on_off(special::flag(a, special::kImmortal), y, i == cheat, kCText);
                if (i == 7u) on_off(special::flag(a, special::kWeak), y, i == cheat, kCText);
            }
            const float y = -178.0f;
            if (said_frames) app.text.draw(v, said, 0.0f, y, 48.0f, ui::faded(ui::kBrown, std::min(1.0f, static_cast<float>(said_frames) / 20.0f)), ui::kCentre, 620.0f);
            else if (cheat < 5u) {                          /* the chosen amount, large, between the arrows of the steps */
                char number[24], text[48];
                grouped(amount(cheat), sep, number, sizeof(number));
                std::snprintf(text, sizeof(text), "<  +%s %s  >", number, currency_icon(cheat));
                app.title.draw(v, text, 0.0f, y - 4.0f, 64.0f, ui::kBrown, ui::kCentre, 620.0f);
            }
            ui::button(v, app, app.word("Settings_Back"), 0.0f, -250.0f, DialogSpec::Button::kRedButton, false);
            return;
        }
        app.title.draw(v, app.word("Settings_Title"), 0.0f, 245.0f, 95.0f, ui::kBrown, ui::kCentre, 640.0f);
        const char *const pictures[3] = {a.music ? "music" : "music_off", a.sound ? "sound" : "sound_off", app.lang().icon};
        for (unsigned i = 0; i < kRows; ++i) {
            const float y = kTop - kStep * static_cast<float>(i);
            if (i == chosen) ui::box(v, 0.0f, y, 640.0f, 54.0f, 0x40243e67u);
            if (i < 3u) icons.draw(v, pictures[i], -240.0f, y, 0.68f);
            else if (i == 3u) draw_mini_3ds(v, -240.0f, y, i == chosen ? ui::kBrown : ui::kDark);
            if (i == 2u) {
                char lang_label[80];
                std::snprintf(lang_label, sizeof(lang_label), "< %s >", row(app, i));
                app.text.draw(v, lang_label, -187.0f, y, kText, i == chosen ? ui::kBrown : ui::kDark, ui::kLeft, 480.0f);
            } else {
                app.text.draw(v, row(app, i), -187.0f, y, kText, i == chosen ? ui::kBrown : ui::kDark, ui::kLeft, i == 4u ? 360.0f : 480.0f);
            }
            if (i == 4u) on_off(special::edition(a), y, i == chosen);
        }
        ui::button(v, app, app.word("Settings_Back"), 0.0f, -250.0f, DialogSpec::Button::kRedButton, false);
    }
};

/* What the Sensei says over a screen in the lessons (0x4a52566c): a roll at the right edge, 215 under the top, lies on its side and opens to
 * the left in 30 frames (0x4a523770, 0x4a51acb8). In it his small portrait and the words, 50 high and 330 wide. */
class SenseiLine {
    static constexpr float kLong = 656.0f, kRight = 1336.0f, kMiddle = 553.0f, kQuarter = 1.5707963f;
    ui::Atlas face;
    unsigned frames = 0;

public:
    bool load() { return face.loaded() || face.load("romfs:/ui/sensei.sf2", true); }
    void destroy() { face.destroy(); frames = 0; }
    void update(bool speaks) { frames = speaks ? std::min(frames + 1u, 30u) : 0u; }

    void draw(const App &app, const ui::Atlas &paper, const char *key, float eye) const {
        if (!frames || !face.loaded()) return;
        const ui::View v = ui::deep(ui::kScreen, eye, -0.4f);
        const float length = kLong * static_cast<float>(frames) / 30.0f, left = kRight - length, middle = kRight - length * 0.5f;
        const auto turned = [&](const ui::Atlas &from, const char *name, float x, float y, float wide, float high) {       /* sizes before the turn */
            if (const auto *p = from.find(name)) from.draw(v, p, x, y, wide / p->canvas_w, high / p->canvas_h, 1.0f, kQuarter);
        };
        turned(paper, "Roll_MAP", middle, kMiddle, 206.0f, length);
        turned(paper, "Paper_left", middle, kMiddle + 132.0f, 58.0f, length);
        turned(paper, "Paper_right", middle, kMiddle - 132.0f, 58.0f, length);
        turned(app.common, "MenuRoll_center", left - 27.5f, kMiddle, 166.0f, 57.0f);
        turned(app.common, "MenuRoll_left", left - 27.5f, kMiddle + 121.0f, 78.0f, 57.0f);
        turned(app.common, "MenuRoll_right", left - 27.5f, kMiddle - 121.0f, 78.0f, 57.0f);
        if (frames < 30u) return;
        face.draw(v, "sensei", 802.0f, kMiddle, 0.5f);
        ui::Paragraph p;
        p.set(app.text, app.word(key), 50.0f, 330.0f);
        p.draw(v, app.text, 902.0f, kMiddle, 50.0f, 52.0f, ui::kDark, ui::kLeft);
    }
};

/* The bottom screen outside of the menus: the button of the pause (0x4a405ab8) in a fight. On every screen a pale word in the corner, or
 * SELECT, shows the numbers of the loop. */
struct BottomScreen {
    /* With a magic the pause stands left of the middle and its ring right of it, as far; without one the pause has the middle for itself. So with a
     * mine, whose button shows its time; with both the pause stays in the middle and the mine is left of it. aside: one of the two is there. */
    static constexpr float kAside = 193.2f, kBoth = 288.0f, kLevel = 382.8f;                /* units; the rings lie on whole pixels with room beside pause */
    static bool pause_touched(const ui::Input &in, bool aside) { return in.inside(aside ? 44.0f : 105.0f, 65, 110, 110); }
    static bool numbers_touched(const ui::Input &in) { return in.inside(256, 204, 64, 36); }

    static void draw_fight(const App &app, bool paused, const MagicButton &button, const MagicRing &ring, const MagicButton &thrown, const MagicRing &time) {
        ui::rectangle(0, 0, 320, 240, 0xff030710u, 0xff030710u);
        const ui::View v{};
        app.common.draw(v, "MW_stripe", 512.0f, 590.0f, 1.5f, 0.55f);
        app.common.draw(v, "MW_Bottomstripe", 512.0f, 178.0f, 1.5f, 0.55f);
        const bool with_magic = ring.there && button.loaded(), with_mine = time.there && thrown.loaded();
        const float shift = with_magic && with_mine ? kBoth : kAside;
        app.common.draw(v, paused ? "Pause_pressed" : "FightPause", with_magic != with_mine ? 512.0f - kAside : 512.0f, 384.0f, 2.2f);
        if (with_magic) button.draw(v, ring, 512.0f + shift, kLevel);
        if (with_mine) thrown.draw(v, time, with_magic ? 512.0f - shift : 512.0f + shift, kLevel);
    }
    /* dark: the letters stand on paper. */
    static void draw_numbers(const App &app, bool dark) {
        const ui::View v{};
        const u32 colour = dark ? ui::kDark : ui::kSand;
        app.numbers.draw(v, "fps", 964.0f, 46.0f, 46.0f, ui::faded(colour, app.performance.shown ? 1.0f : 0.4f));
        if (!app.performance.shown) return;
        const Performance &p = app.performance;
        char line[96];
        std::snprintf(line, sizeof(line), "%.1f fps   %.1f ms", p.per_second, p.frame);
        app.numbers.draw(v, line, 512.0f, 716.0f, 72.0f, p.per_second > 1.0f && p.per_second < 57.0f ? (dark ? 0xff1a1aa0u : 0xff5a6cffu) : colour);
        std::snprintf(line, sizeof(line), "CPU %.1f + %.1f   GPU %.1f / %.1f   max %.1f", p.cpu, p.draw, p.gpu, p.gpu_worst, p.worst);
        app.numbers.draw(v, line, 512.0f, 652.0f, 46.0f, colour);
        /* Nothing stands on the two ornamental lines of draw_fight (590 and 178). */
        std::snprintf(line, sizeof(line), "VRAM %lu   out %lu KB", static_cast<unsigned long>(p.video / 1024u), static_cast<unsigned long>(p.outside / 1024u));
        app.numbers.draw(v, line, 440.0f, 104.0f, 46.0f, colour);
        std::snprintf(line, sizeof(line), "slow %lu   %s %d%%   free %lu KB", static_cast<unsigned long>(p.slow), p.wide ? "800" : p.slider > 0.0f ? "3D" : "400", static_cast<int>(p.slider * 100.0f),
                      static_cast<unsigned long>(p.free / 1024u));
        app.numbers.draw(v, line, 440.0f, 46.0f, 46.0f, colour);
    }
};

/* PauseFightDialog 0x4a3901d0: home, sound, music, play. */
class PauseView {
    ui::Atlas icons;
    unsigned chosen = 3;

public:
    bool open = false;
    enum Result { kNothing, kPlay, kHome };
    bool show() { chosen = 3; open = icons.load("romfs:/ui/settings.sf2", true); return open; }
    void close() { open = false; icons.destroy(); }
    Result update(App &app, const ui::Input &in, bool aside) {
        chosen = static_cast<unsigned>(std::clamp(static_cast<int>(chosen) + in.across(), 0, 3));
        if ((in.down & (KEY_START | KEY_B)) || BottomScreen::pause_touched(in, aside)) return kPlay;
        if (!in.yes()) return kNothing;
        if (chosen == 1u) { app.account.sound = !app.account.sound; app.dirty = true; }
        if (chosen == 2u) { app.account.music = !app.account.music; app.music.volume(app.account.music ? 1.0f : 0.0f); app.dirty = true; }
        return chosen == 0u ? kHome : chosen == 3u ? kPlay : kNothing;
    }
    void pictures(const App &app, const char *out[4]) const {
        out[0] = "pause_home";
        out[1] = app.account.sound ? "pause_PauseSound_on" : "pause_PauseSound_off";
        out[2] = app.account.music ? "pause_PauseMusic_on" : "pause_PauseMusic_off";
        out[3] = "pause_play";
    }
    void draw(const App &app, float eye) const {
        const ui::View v = ui::deep(ui::kMiddle, eye, -0.5f);
        ui::rectangle(0, 0, 400, 180, 0x7f000000u, 0xc0000000u);
        ui::rectangle(0, 180, 400, 60, 0xc0000000u, 0xff000000u);
        const char *heading = app.port_word(PortText::kCtrlPause);
        app.title.draw(v, heading, 4.0f, 100.0f, 132.0f, 0xb0000000u, ui::kCentre, 760.0f);
        app.title.draw(v, heading, 0.0f, 104.0f, 132.0f, 0xffa8e4ffu, ui::kCentre, 760.0f);
        const char *names[4];
        pictures(app, names);
        for (unsigned i = 0; i < 4u; ++i) {
            const float x = -300.0f + 200.0f * static_cast<float>(i);
            icons.draw(v, names[i], x, -104.0f, i == chosen ? 1.12f : 1.0f);
            if (i == chosen) icons.draw(v, "pause_Pause_selected", x, -104.0f, 1.12f);
        }
    }
};
