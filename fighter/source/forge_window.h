#pragma once
#include "app.h"
#include "enchantments.h"
#include "sf2/forge.h"
#include "sf2/shop.h"
#include "windows.h"

/* The forge over the shop (docs/FORGE.md). The original has a roll of three tiles beside the things (ForgeRoll, 0x4a636fa8: the name of the recipe,
 * the bar of its strength, the price in shadow energy) and a hint with the enchantments a tile can give (0x4a637e18). On the small screen they are one
 * window: three recipes beside each other, below them what the chosen one can give. Left and right choose, A enchants, B goes back. */
class ForgeWindow {
    unsigned chosen = 0;
    uint32_t item = SF2_TREE_NONE, frame = 0;
    static constexpr float kColumn = 345.0f;

public:
    bool open = false, lesson = false;                      /* lesson: the first time, with the words of ShowForgeTutorial */
    bool asks = false;                                      /* the window of the question waits for its answer */

    static const char *amount(int64_t n, char out[24]) {    /* 4a636fa8 writes them whole; from a million on they would not fit here */
        if (n >= 1000000) std::snprintf(out, 24, "%lldM", static_cast<long long>(n / 1000000));
        else std::snprintf(out, 24, "%lld", static_cast<long long>(n));
        return out;
    }
    static const char *type_of(const App &app, uint32_t node) { return sf2_tree_attribute_or(&app.items.tree, node, "Type", ""); }
    static const char *name_of(const App &app, uint32_t node) { return sf2_tree_attribute_or(&app.items.tree, node, "Name", ""); }
    bool price(const App &app, unsigned recipe, int64_t out[SF2_FORGE_MATERIALS]) const {
        return sf2_forge_price(&app.forge.tree, sf2_forge_recipe(&app.forge.tree, recipe), type_of(app, item), app.account.level, out);
    }
    uint32_t choices(const App &app, unsigned recipe, const char *names[SF2_FORGE_CHOICES]) const {
        return sf2_forge_choices(&app.forge.tree, &app.items.tree, &app.account, sf2_forge_recipe(&app.forge.tree, recipe), type_of(app, item), names);
    }

    void show(App &app, uint32_t node, const char *recipe, bool first) {
        open = true;
        asks = false;
        lesson = first;
        item = node;
        chosen = 0;
        for (unsigned i = 0; i < SF2_FORGE_RECIPES; ++i)
            if (!std::strcmp(sf2_tree_attribute_or(&app.forge.tree, sf2_forge_recipe(&app.forge.tree, i), "Name", ""), recipe)) chosen = i;
        const char *given = sf2_account_variable(&app.account, "ForgeTutorialMaterialsGiven");
        if (!first || (given && !std::strcmp(given, "1"))) return;
        int64_t cost[SF2_FORGE_MATERIALS];                  /* 0x4a52b428: once, the whole price of the recipe the lesson stands at */
        if (!price(app, 0, cost)) return;
        for (unsigned i = 0; i < SF2_FORGE_MATERIALS; ++i) sf2_forge_add(&app.account, i, cost[i]);
        sf2_account_set(&app.account, "ForgeTutorialMaterialsGiven", "1");
        app.dirty = true;
    }
    void close() { open = asks = lesson = false; }

    unsigned recipe() const { return chosen; }
    enum Said { kNothing, kPoor, kLocked, kHas, kAsk };
    Said update(const App &app, const ui::Input &in) {
        ++frame;
        const int step = ((in.down & (KEY_RIGHT | KEY_R)) ? 1 : 0) - ((in.down & (KEY_LEFT | KEY_L)) ? 1 : 0);
        chosen = static_cast<unsigned>(std::clamp(static_cast<int>(chosen) + step, 0, static_cast<int>(SF2_FORGE_RECIPES) - 1));
        if (in.back()) { close(); return kNothing; }
        if (!in.yes()) return kNothing;
        const char *names[SF2_FORGE_CHOICES];
        int64_t cost[SF2_FORGE_MATERIALS];
        const uint32_t n = choices(app, chosen, names);
        if (!n || !price(app, chosen, cost)) return kLocked;
        Sf2ItemEnchantment had[4];                          /* 0x4a698a10 draws nothing then: said here instead of a question without a result */
        const uint32_t own = sf2_item_enchantments(&app.items.tree, &app.account, name_of(app, item), had, 4u);
        uint32_t taken = 0;
        for (uint32_t i = 0; i < n; ++i)
            for (uint32_t k = 0; k < own; ++k) if (!std::strcmp(had[k].name, names[i])) { ++taken; break; }
        if (taken == n) return kHas;
        if (!sf2_forge_pays(&app.account, cost)) return kPoor;
        asks = true;
        return kAsk;
    }
    void question(const App &app, DialogSpec &d) const {
        int64_t cost[SF2_FORGE_MATERIALS];
        (void)price(app, chosen, cost);
        d = DialogSpec{};
        d.type = DialogSpec::kNoAvatar;
        std::snprintf(d.title, sizeof(d.title), "%s", app.word("dlgEnchantmentTitle"));
        Sf2ItemEnchantment had[4];
        const bool replaced = sf2_item_enchantments(&app.items.tree, &app.account, name_of(app, item), had, 4u) != 0u;
        std::snprintf(d.lines[0], sizeof(d.lines[0]), "%s", app.word(replaced ? "dlgEnchantmentMessageEnchanted" : "dlgEnchantmentMessage1"));
        d.count = 1;
        if (!replaced) { cost_text(cost, d.lines[1], sizeof(d.lines[1])); std::strncat(d.lines[1], "?", 2); d.count = 2; }
        d.buttons[SF2_BUTTON_LEFT].there = d.buttons[SF2_BUTTON_RIGHT].there = true;
        d.buttons[SF2_BUTTON_LEFT].colour = DialogSpec::Button::kRedButton;
        d.buttons[SF2_BUTTON_RIGHT].colour = DialogSpec::Button::kGreenButton;
        std::snprintf(d.buttons[SF2_BUTTON_LEFT].text, sizeof(d.buttons[0].text), "%s", app.word("dlgCancelButton"));
        std::snprintf(d.buttons[SF2_BUTTON_RIGHT].text, sizeof(d.buttons[0].text), "%s", app.word("btnEnchantment"));
    }
    /* true: the thing has another enchantment now, the window is closed. */
    bool decide(App &app, bool yes) {
        asks = false;
        if (!yes) return false;
        const uint32_t recipe = sf2_forge_recipe(&app.forge.tree, chosen);
        app.account.seed ^= static_cast<uint32_t>(svcGetSystemTick());     /* another draw for the same save */
        if (sf2_forge_enchant(&app.forge.tree, &app.items.tree, &app.account, item, recipe, &app.account.seed) != SF2_FORGE_DONE) return false;
        app.play("upgrade");
        app.dirty = true;
        std::snprintf(app.quests.enchantment, sizeof(app.quests.enchantment), "%s|%s|0", name_of(app, item), sf2_tree_attribute_or(&app.forge.tree, recipe, "Name", ""));
        (void)sf2_quests_event(&app.quests, "Enchantment");
        if (app.feats_ready) (void)sf2_feats_enchanted(&app.feats);
        open = false;
        return true;
    }

    /* "17 green 5 red": the pictures are characters of ui::kInline. */
    static void cost_text(const int64_t cost[SF2_FORGE_MATERIALS], char *out, size_t size) {
        size_t n = 0;
        out[0] = 0;
        for (unsigned i = 0; i < SF2_FORGE_MATERIALS && n < size; ++i) {
            char number[24];
            if (cost[i]) n += static_cast<size_t>(std::snprintf(out + n, size - n, "%s\xee\x80%c %s", n ? "  " : "", 0x85 + static_cast<int>(i), amount(cost[i], number)));
        }
    }

    void draw(const App &app, const ui::View &v, const ui::Atlas &paper, const EnchantmentDrawer &icons) const {
        if (!open) return;
        ui::box(ui::kScreen, 640.0f, 393.0f, 1300.0f, 552.0f, 0x90000000u);
        paper.fill(v, "Roll_MAP", 640.0f, 405.0f, 1080.0f, 548.0f);
        paper.fill(v, "Paper_left", 100.0f, 405.0f, 58.0f, 548.0f);
        paper.fill(v, "Paper_right", 1180.0f, 405.0f, 58.0f, 548.0f);
        for (const float y : {679.0f, 131.0f}) {
            app.common.fill(v, "Roll_center", 640.0f, y, 1040.0f, 37.0f);
            app.common.draw(v, "Roll_left", 110.0f, y);
            app.common.draw(v, "Roll_right", 1170.0f, y);
        }
        app.title.draw(v, app.word("dlgEnchantmentTitle"), 640.0f, 622.0f, 66.0f, ui::kDark, ui::kCentre, 420.0f);
        char text[160];
        for (unsigned i = 0; i < SF2_FORGE_MATERIALS; ++i) {        /* what he has */
            char number[24];
            std::snprintf(text, sizeof(text), "\xee\x80%c %s", 0x85 + static_cast<int>(i), amount(sf2_forge_material(&app.account, i), number));
            app.text.draw(v, text, 905.0f + 95.0f * static_cast<float>(i), 622.0f, 46.0f, ui::kDark, ui::kCentre, 92.0f);
        }
        app.text.draw(v, app.word(name_of(app, item)), 290.0f, 622.0f, 46.0f, ui::kDark, ui::kCentre, 320.0f);
        const char *names[SF2_FORGE_CHOICES];
        for (unsigned i = 0; i < SF2_FORGE_RECIPES; ++i) {
            const float x = 640.0f + kColumn * (static_cast<float>(i) - 1.0f);
            if (i == chosen) ui::box(v, x, 482.0f, 330.0f, 196.0f, 0x38000000u);
            const uint32_t recipe = sf2_forge_recipe(&app.forge.tree, i);
            app.text.draw(v, app.word(sf2_tree_attribute_or(&app.forge.tree, recipe, "Alias", "")), x, 546.0f, 54.0f, ui::kDark, ui::kCentre, 316.0f);
            int64_t cost[SF2_FORGE_MATERIALS];
            if (!choices(app, i, names) || !price(app, i, cost)) {
                ui::Paragraph p;                            /* Complex: the six things of a set, 0x4a70657c */
                p.set(app.text, app.word("forgeRecipeComplexLocked"), 36.0f, 316.0f);
                p.draw(v, app.text, x, 460.0f, 36.0f, 36.0f, ui::kDark);
                continue;
            }
            app.text.draw(v, app.word("forgeCurrenciesCost"), x, 494.0f, 42.0f, ui::kDark, ui::kCentre, 316.0f);
            cost_text(cost, text, sizeof(text));
            app.text.draw(v, text, x, 432.0f, 52.0f, sf2_forge_pays(&app.account, cost) ? ui::kDark : 0xff071c9bu, ui::kCentre, 316.0f);
        }
        const uint32_t n = choices(app, chosen, names);
        if (n) app.text.draw(v, app.word("hintPossibleEnchantments"), 640.0f, 352.0f, 46.0f, ui::kDark, ui::kCentre, 900.0f);
        Sf2ItemEnchantment had[4];
        const uint32_t own = sf2_item_enchantments(&app.items.tree, &app.account, name_of(app, item), had, 4u);
        for (uint32_t i = 0; i < n && i < 9u; ++i) {
            const uint32_t row = sf2_tree_find(&app.perks.tree, 0, "Perk", "Name", names[i]);
            if (row == SF2_TREE_NONE) continue;
            bool has = false;                               /* 0x4a637e18 writes it with <opacity=102>: it does not come again */
            for (uint32_t k = 0; k < own; ++k) has |= !std::strcmp(had[k].name, names[i]);
            const float x = 140.0f + kColumn * static_cast<float>(i % 3u), y = 298.0f - 46.0f * static_cast<float>(i / 3u), alpha = has ? 0.4f : 1.0f;
            icons.icon(v, sf2_tree_attribute_or(&app.perks.tree, row, "Image", ""), x + 20.0f, y, 0.7f, alpha);
            app.text.draw(v, app.word(sf2_tree_attribute_or(&app.perks.tree, row, "Alias", "")), x + 48.0f, y, 40.0f, ui::faded(ui::kDark, alpha), ui::kLeft, 285.0f);
        }
        ui::button_cap(v, app, app.word("btnEnchantment"), "A", 640.0f, 176.0f, DialogSpec::Button::kGreenButton, false, 420.0f);
        if (lesson) {
            ui::box(ui::kScreen, 640.0f, 59.0f, 1300.0f, 118.0f, 0xff000000u);
            ui::Paragraph p;
            p.set(app.text, app.word(frame / 300u % 2u ? "tutorial_forge_random_enchantment" : "tutorial_forge_materials"), 46.0f, 1220.0f);
            p.draw(v, app.text, 640.0f, 59.0f, 46.0f, 42.0f, ui::kBeige);
        }
    }
};
