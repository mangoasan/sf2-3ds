#pragma once
/* The credits behind the last film of the story: CreditsScreen, 0x4a319774. The heading, the parts of assets/credits and a word of thanks go up over the
 * picture of the loading, 2 units in a frame (CreditsScrollSpeed); a finger on the bottom screen drags them, a touch or Back ends them. */
#include "windows.h"

class CreditsScreen {
    static constexpr float kFirst = -65.0f, kSpeed = 2.0f, kGap = 15.0f, kLine = 100.0f;    /* 0x4a317d2c, 0x4a317eb4, 0x4a318464 */
    ui::Atlas back;
    float at = kFirst, length = 0.0f, last_y = 0.0f, dragged = 0.0f;
    bool finger = false;

    static const char *part(const App &app, unsigned n, bool name) {
        char key[24];
        std::snprintf(key, sizeof(key), name ? "Credits|%u|Name" : "Credits|%u", n);
        return sf2_words_find(&app.words, key);
    }
    /* One part or its measure: the heading at the right end of its half, the names at the left of theirs; the text in the file ends with an empty line. */
    float draw_part(const App &app, const ui::View *v, const char *name, const char *names, float top) const {
        const float head = kLine * app.title.node_scale(75.0f), step = kLine * app.text.node_scale(60.0f);
        if (v) app.title.draw(*v, name, -kGap, top + (app.lang().shift_y < 0.0f ? 10.0f : 9.0f) - head * 0.5f, 75.0f, ui::kSand, ui::kRight);
        float y = top - step * 0.5f;
        for (const char *s = names;;) {
            const char *const end = s + std::strcspn(s, "\n");
            if (v && std::fabs(y + at - ui::kHeight * 0.5f) < ui::kHeight * 0.5f + step) app.text.draw(*v, s, end, kGap, y, 60.0f, ui::kSand, ui::kLeft);
            y -= step;
            if (!*end) break;
            s = end + 1;
        }
        return std::max(head, top - (y - step * 0.5f));
    }
    /* All of them from the heading down; returns where they end. */
    float lay(const App &app, const ui::View *v) const {
        if (v) app.title.draw(*v, app.word("credits"), 0.0f, 0.0f, 180.0f, ui::kSand);
        float y = -100.0f;
        for (unsigned n = 0;; ++n) {
            const char *const name = part(app, n, true), *const names = part(app, n, false);
            if (!name || !names) break;
            y -= draw_part(app, v, name, names, y) + kGap;
        }
        const float thanks = app.title.node_scale(75.0f) * kLine;
        if (v) app.title.draw(*v, app.word("CreditsFamilies"), -kGap, y - thanks * 0.5f, 75.0f, ui::kSand);
        return y - thanks - kGap;
    }

public:
    bool enter(const App &app) {
        at = kFirst;
        finger = false;
        length = ui::kHeight * 0.5f - lay(app, nullptr);
        return back.load("romfs:/ui/loading.sf2", true);
    }
    void leave() { back.destroy(); }
    /* false: they are over. */
    bool update(const ui::Input &in) {
        if (in.touching) {
            if (!finger) dragged = 0.0f;                    /* 0x4a3177c8, 0x4a317b88, 0x4a317ae0 */
            else {
                const float step = (last_y - in.touch_y) * ui::kHeight / 240.0f;
                at += step;
                dragged += std::fabs(step);
            }
            last_y = in.touch_y;
            finger = true;
        } else if (finger) {
            finger = false;
            if (dragged <= 10.0f) return false;
        }
        at = std::max(kFirst, at + kSpeed);
        return !(in.down & (KEY_A | KEY_B | KEY_START)) && at <= length + ui::kHeight * 0.5f;
    }
    void draw(const App &app, float eye) const {
        back.draw(ui::deep(ui::kScreen, eye, 1.0f), "full", 640.0f, 384.0f, ui::cover(eye));
        const ui::View v = ui::kScreen.moved(640.0f, at);
        (void)lay(app, &v);
    }
};
