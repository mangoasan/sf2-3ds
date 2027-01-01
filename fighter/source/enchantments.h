#pragma once
#include "app.h"
#include "sf2/shop.h"
#include "sf2/forge.h"

/* Enchantments of a thing in the shop: the second drawer 0x4a653eac and the icons on the row of the thing (docs/SHOP_LAYOUT.md, 2.4 and 3).
 * list.xml says <Enchantments><Perk Name><Set Aspect>, or the forge has given another one (sf2/forge.h); what is shown of the Perk is in game/perks.sf2 (tools/sf2_enchantments.py). */
struct Enchantment {
    const char *name, *image, *alias, *text;
    const char *numbers[2];
    int32_t power;                                          /* <Set BarSetAttribute> + BarShift: 0x4a6e12fc */

    static constexpr unsigned kMost = 4;
    static unsigned of(const App &app, uint32_t item, Enchantment out[kMost]) {
        const Sf2Tree &items = app.items.tree, &perks = app.perks.tree;
        Sf2ItemEnchantment his[kMost];
        const uint32_t many = item == SF2_TREE_NONE ? 0u : sf2_item_enchantments(&items, &app.account, sf2_tree_attribute_or(&items, item, "Name", ""), his, kMost);
        unsigned n = 0;
        for (uint32_t i = 0; i < many; ++i) {
            const uint32_t row = sf2_tree_find(&perks, 0, "Perk", "Name", his[i].name), p = his[i].node;
            if (row == SF2_TREE_NONE || !sf2_tree_attribute(&perks, row, "Alias")) continue;
            const auto word = [&](const char *key) { return sf2_tree_attribute_or(&perks, row, key, ""); };
            const bool said = p == SF2_TREE_NONE || (sf2_tree_child(&items, p, "Set") != SF2_TREE_NONE && sf2_tree_attribute(&items, sf2_tree_child(&items, p, "Set"), "Aspect"));
            out[n++] = {his[i].name, word("Image"), word("Alias"), word("Text"), {word("N0"), word("N1")},
                        (said ? his[i].aspect : sf2_tree_integer(&perks, row, "Aspect", 0)) + sf2_tree_integer(&perks, row, "Shift", 0)};
        }
        return n;
    }
    /* Text with {0} and {1} in it. */
    void describe(const App &app, char *out, size_t size) const {
        size_t n = 0;
        for (const char *w = app.word(text); *w && n + 1u < size;) {
            if (w[0] == '%' && w[1] == '%') ++w;
            if (w[0] == '{' && (w[1] == '0' || w[1] == '1') && w[2] == '}') {
                for (const char *v = numbers[w[1] - '0']; *v && n + 1u < size;) out[n++] = *v++;
                w += 3;
            } else out[n++] = *w++;
        }
        out[n] = 0;
    }
};

/* Which drawer is out. There is one place for both: the other one goes in first (0x4a651cb4, 0x4a651d28). */
class Drawers {
public:
    enum Which { kNone, kNumbers, kProperties };
    /* The drawers come out to the left, so Left opens and goes on (closed, numbers, enchantments, closed again) and Right goes back
     * (enchantments, numbers, closed) and stops there (word of the user, console videos 0649 and 0650). true: something else is wanted now. */
    bool step(int way) {
        if (!way) return false;
        const int to = way < 0 ? (static_cast<int>(wanted) + 1) % 3 : std::max(static_cast<int>(wanted) - 1, 0);
        if (to == static_cast<int>(wanted)) return false;
        wanted = static_cast<Which>(to);
        return true;
    }
    void move() {
        if (out != wanted && drawn <= 0.0f) out = wanted;
        drawn = std::clamp(drawn + (out == wanted && out != kNone ? 0.08f : -0.08f), 0.0f, 1.0f);
    }
    void want(Which one) { wanted = one; }
    bool shut() const { return wanted == kNone && drawn <= 0.0f; }
    float of(Which one) const { return out == one ? drawn : 0.0f; }
    bool open() const { return drawn >= 0.5f; }

private:
    Which wanted = kNone, out = kNone;
    float drawn = 0.0f;                                     /* 0 in, 1 out */
};

class EnchantmentDrawer {
    ui::Atlas icons;
    static constexpr float kMiddle = 405.0f, kTab = 360.0f;

public:
    bool load() { return icons.load("romfs:/ui/enchantments.sf2"); }
    void destroy() { icons.destroy(); }
    void icon(const ui::View &v, const char *image, float x, float y, float scale, float alpha) const { icons.draw(v, image, x, y, scale, alpha); }

    /* On the row of a thing (0x4a631704): the height of the star and a seventh of it from one to the next, the middle of them all at x. */
    void on_row(const App &app, const ui::View &v, uint32_t item, float x, float y, float alpha) const {
        Enchantment list[Enchantment::kMost];
        const unsigned n = Enchantment::of(app, item, list);
        for (unsigned i = 0; i < n; ++i) icons.draw(v, list[i].image, x + 48.0f * 8.0f / 7.0f * (static_cast<float>(i) - 0.5f * static_cast<float>(n - 1u)), y, 1.0f, alpha);
    }

    /* The tip of the original (0x4a62fe48: the name, then the text) comes when a finger touches the icon. Here the name stands under the rows of
     * the open drawer and the text on the band under the roll: a rule of the port. */
    void tell(const App &app, const ui::View &v, uint32_t item, float drawn) const {
        Enchantment list[Enchantment::kMost];
        if (drawn < 1.0f || !Enchantment::of(app, item, list)) return;
        char text[512];
        list[0].describe(app, text, sizeof(text));
        ui::box(ui::kScreen, 640.0f, 59.0f, 1300.0f, 118.0f, 0xff000000u);
        ui::Paragraph p;
        p.set(app.text, text, 44.0f, 1240.0f);
        p.draw(v, app.text, 640.0f, 59.0f, 44.0f, 38.0f, ui::kBeige);
    }

    /* parts: the atlas of the shop. share: how full the bar of a number is, from <BarScales>. */
    template <typename Share>
    void draw(const App &app, const ui::View &v, const ui::Atlas &parts, uint32_t item, float drawn, const Share &share) const {
        Enchantment list[Enchantment::kMost];
        const unsigned n = Enchantment::of(app, item, list);
        const float x = 588.0f - 285.0f * drawn;
        const char *const tab = n ? (drawn > 0.5f ? "Right_flag_properties" : "Left_flag_properties") : drawn > 0.5f ? "Right_flag_properties_none" : "Left_flag_properties_none";
        parts.draw(v, tab, x - 152.0f - 24.0f, kTab);
        if (drawn <= 0.0f) return;
        parts.draw(v, parts.find("Info_Panel"), x, kMiddle, -1.0f, 1.0f);
        app.text.draw(v, app.word("shopEnchantments"), x, kMiddle + 150.0f, 65.0f, ui::kDark, ui::kCentre, 278.0f);
        if (!n) {
            app.text.draw(v, app.word("shopNoEnchantments"), x, kMiddle + 30.0f, 50.0f, ui::kDark, ui::kCentre, 278.0f);
            return;
        }
        /* Rows of 55 with 5 between them behind an empty one of -33, whose middle is at +50 (0x4a64dcc0, 0x4a6501ac). In a row, 0x4a64a834: the
         * icon of 60 begins at 36 - 152, the number 13 behind it and 5 up, the bar of 170 begins 6 behind it and lies 20 down. */
        float y = kMiddle + 34.0f;
        for (unsigned i = 0; i < n; ++i, y -= 60.0f) {
            char text[16];
            icons.draw(v, list[i].image, x - 116.0f + 30.0f, y);
            std::snprintf(text, sizeof(text), "%ld", static_cast<long>(list[i].power));
            app.numbers.draw(v, text, x - 43.0f, y + 5.0f, 50.0f, ui::kDark, ui::kLeft);
            constexpr float k = 170.0f / 219.0f;
            parts.draw(v, parts.find("bar_0"), x + 35.0f, y - 20.0f, k, 17.0f / 18.0f);
            parts.draw(v, parts.find("bar_2"), x + 35.0f, y - 20.0f, k, 17.0f / 18.0f, 1.0f, 0.0f, 0.0f, share(list[i].power));
        }
        ui::Paragraph name;
        name.set(app.text, app.word(list[0].alias), 50.0f, 280.0f);
        name.draw(v, app.text, x, y - 30.0f - 20.0f * static_cast<float>(name.count), 50.0f, 46.0f, ui::kDark);
    }
};
