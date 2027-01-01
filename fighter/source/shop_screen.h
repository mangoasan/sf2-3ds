#pragma once
#include "app.h"
#include "achievements.h"
#include "enchantments.h"
#include "sf2/perk_tree.h"
#include "sf2/shop.h"
#include "fight_screen.h"
#include "forge_window.h"
#include "item_pictures.h"
#include "windows.h"

/* The shop: places, order and rules of docs/SHOP_LAYOUT.md. Not there yet: the strike with a weapon that
 * is tried on. The buttons of the console: up and down choose, L and R change the
 * section, A buys or upgrades for coins, Y for rubies, X puts on, takes off or tries on, right and left step
 * through the drawers: closed, the numbers of the fighter, the enchantments of the thing. */
class ShopScreen {
    static constexpr unsigned kTabs = 5, kMost = 144;      /* all 137 weapons of the game: a full table drops the strongest */
    static constexpr const char *kTypes[kTabs] = {"Weapon", "Armor", "Helm", "Ranged", "Magic"};
    static constexpr float kGaps[kTabs] = {55.0f, 105.0f, 105.0f, 35.0f, 105.0f}, kHeights[kTabs] = {151.0f, 352.0f, 353.0f, 151.0f, 352.0f};
    static constexpr u32 kPoor = 0xff071c9bu, kGain = 0xff027044u, kGold = 0xff2a2a36u;     /* 9b1c07, 447002, 362a1c (as 0xAABBGGRR) */
    ui::Atlas back, parts;
    ui::Paper paper;
    ItemPictures pictures;
    struct { uint32_t revision, chosen; } looked{};
    unsigned section = 0;                                   /* whose pictures are in memory */
    Sf2ShopRow rows[kMost]{};
    unsigned count = 0, chosen = 0, tab = 0;
    float at = 0.0f;                                        /* the row in the middle of the roll, on its way to chosen */
    char said[96] = "";
    unsigned said_frames = 0;
    char tried[SF2_NAME] = "";                              /* not his yet, only in the picture */
    char shows[SF2_SLOTS][SF2_NAME]{};                      /* what the fighter beside the roll wears now */
    bool dressed = false;                                   /* he is what he should be; stands: there is one at all */
    bool stands = false;
    uint32_t revision = 0;                                  /* another number when the list, the money or a thing has changed */
    mutable ui::Still still;
    char show_kind[32] = "";                                /* pending shop try-on Move kind: "Armor", "Helm", or weapon SubType */
    /* A weapon not owned is tried on (0x4a659cb0 -> 0x4a659780 + 0x4a652324 hides the roll, panel, buttons and tabs while the strike plays):
     * the UI fades away cleanly revealing the original dojo background, then the strike plays in full view. */
    bool trying = false;
    char pending_tryon[32] = "";
    float veil = 0.0f;                                      /* 0: shop UI; 1: clean dojo try-on stage */
    void start(FightScreen &fight, const char *play) {
        if (!*play) return;
        if (!std::strncmp(play, "TryOn/", 6)) {
            trying = true;
            std::snprintf(pending_tryon, sizeof(pending_tryon), "%s", play);
            return;
        }
        (void)fight.play_shop(play);
    }
    Drawers drawers;
    EnchantmentDrawer properties;
    ForgeWindow forge;
    bool forge_told = false;                                /* the words behind the first enchantment wait */
    struct { bool there = false, rubies = false; char name[SF2_NAME] = ""; } deal;       /* what the window asks about */

    void list(const App &app, const char *keep) {
        ++revision;
        count = sf2_shop_list(&app.items.tree, &app.account, kTypes[tab], 52u, rows, kMost);
        chosen = count ? std::min(chosen, count - 1u) : 0u;
        for (unsigned i = 0; i < count; ++i) if (!std::strcmp(rows[i].name, keep)) chosen = i;
    }
    void tell(const char *what) { std::snprintf(said, sizeof(said), "%s", what); said_frames = 120u; }
    /* 0x4a6bd344, "Insufficient Currency": the words of the original. */
    void poor(const App &app, bool for_rubies) { tell(app.word(for_rubies ? "dlgNotEnoughRubyMessage" : "dlgNotEnoughGoldMessageABtestNoCoins")); }
    bool sells(const Sf2ShopRow &r) const { return !r.owned || r.next != SF2_TREE_NONE; }
    bool closed(const Sf2ShopRow &r) const { return r.owned ? r.next_locked : r.locked; }
    bool can_forge(const App &app) const { return count && rows[chosen].owned && app.forge.tree.nodes && sf2_forge_open(&app.account); }
    static int64_t coins(const Sf2ShopRow &r) { return r.owned ? r.next_price : r.price; }
    static int32_t rubies(const Sf2ShopRow &r) { return r.owned ? r.next_bonus : r.bonus; }

    /* 0x4a64017c: first the level and the money, then the window that asks, then the purchase. */
    void offer(App &app, bool for_rubies) {
        if (!count || !sells(rows[chosen])) return;
        const Sf2ShopRow &r = rows[chosen];
        const int64_t cost = for_rubies ? rubies(r) : coins(r);
        if (!cost) return;
        if (closed(r)) return;                              /* the lock and the star with the level are on the thing */
        if (cost > (for_rubies ? app.account.bonus : app.account.money)) poor(app, for_rubies);
        else {
            deal.there = true;
            deal.rubies = for_rubies;
            std::snprintf(deal.name, sizeof(deal.name), "%s", r.name);
        }
    }
    void trade(App &app, bool for_rubies) {
        if (!count || !sells(rows[chosen])) return;
        const Sf2ShopRow row = rows[chosen];
        const int r = row.owned ? sf2_shop_upgrade(&app.items.tree, &app.account, row.node, for_rubies) : sf2_shop_buy(&app.items.tree, &app.account, row.node, for_rubies);
        if (r == SF2_SHOP_MONEY) poor(app, for_rubies);
        else if (r == SF2_SHOP_DONE) {
            app.play(row.owned ? "upgrade" : "buy");
            ++revision;
            app.dirty = true;                               /* the quests hear of both: 0x4a278c68, 0x4a26f550 */
            std::snprintf(app.quests.purchase, sizeof(app.quests.purchase), "%s", row.name);
            sf2_quests_event(&app.quests, "Purchase");
        }
        list(app, row.name);                                /* a stronger item moves down the roll */
        tried[0] = 0;
        show_kind[0] = 0;
        if (!row.owned && r == SF2_SHOP_DONE && tab <= 2u) {
            const char *kind = tab == 1u ? "Armor" : tab == 2u ? "Helm" : sf2_tree_attribute_or(&app.items.tree, row.node, "SubType", "Fists");
            std::snprintf(show_kind, sizeof(show_kind), "%s", kind);
        }
        dressed = false;
    }
    /* The button on the left: what is worn comes off (Fists instead of a weapon), what is owned goes on, unowned is tried on. */
    void wear(App &app) {
        if (!count) return;
        dressed = false;
        show_kind[0] = 0;
        if (!rows[chosen].owned) {                          /* 0x4a659cb0 */
            std::snprintf(tried, sizeof(tried), "%s", rows[chosen].name);
            if (tab <= 2u) {
                const char *kind = tab == 1u ? "Armor" : tab == 2u ? "Helm" : sf2_tree_attribute_or(&app.items.tree, rows[chosen].node, "SubType", "Fists");
                /* A weapon not owned is tried on: the stage TryOn (Shop*SuperSlash); what is put on shows its entry (fight_screen.h play_shop). */
                std::snprintf(show_kind, sizeof(show_kind), "%s%s", tab == 0u ? "TryOn/" : "", kind);
            }
            return;
        }
        tried[0] = 0;
        static const char *const bare[kTabs] = {"Fists", "Body", "Head", "NoRanged", "NoMagic"};
        const int32_t slot = sf2_shop_slot(kTypes[tab]);
        const bool taking_off = rows[chosen].worn;
        if (taking_off && slot >= 0) std::snprintf(app.account.worn[slot], SF2_NAME, "%s", bare[tab]);
        else (void)sf2_shop_wear(&app.items.tree, &app.account, rows[chosen].node);
        if (tab <= 2u) {
            const char *kind = tab == 1u ? "Armor" : tab == 2u ? "Helm" : taking_off ? "Fists" : sf2_tree_attribute_or(&app.items.tree, rows[chosen].node, "SubType", "Fists");
            std::snprintf(show_kind, sizeof(show_kind), "%s", kind);
        }
        app.dirty = true;
        list(app, rows[chosen].name);
    }

public:
    static const char *type_word(const App &app, unsigned i) {
        static constexpr PortText kIds[5] = {PortText::kTabWeapon, PortText::kTabArmor, PortText::kTabHelm, PortText::kTabRanged, PortText::kTabMagic};
        return app.port_word(kIds[i < 5u ? i : 0u]);
    }
    int32_t row() const { return count ? static_cast<int32_t>(tab * 100u + chosen) : -1; }
    /* For the check of the story: 1 owned, 2 worn, 4 locked. */
    uint32_t state() const { return count ? (rows[chosen].owned ? 1u : 0u) | (rows[chosen].worn ? 2u : 0u) | (closed(rows[chosen]) ? 4u : 0u) : 0u; }

    bool enter(App &app) {
        if (!back.load("romfs:/ui/shop_back.sf2") || !parts.load("romfs:/ui/shop.sf2") ||
            !paper.load() || !properties.load()) return false;
        section = kTabs;
        (void)still.make();                                 /* without it everything is drawn in every frame */
        stands = dressed = trying = forge_told = false;
        pending_tryon[0] = 0;
        forge.close();
        veil = 0.0f;
        show(app, app.shop_tab, app.shop_item);
        app.shop_tab[0] = app.shop_item[0] = 0;
        return true;
    }
    void leave() { still.drop(); back.destroy(); parts.destroy(); pictures.destroy(); paper.destroy(); properties.destroy(); }
    /* 0x4a656ba0: without an item the worn one is in the middle, else the weakest that is not locked. */
    void show(App &app, const char *type, const char *item) {
        for (unsigned i = 0; i < kTabs; ++i) if (!std::strcmp(kTypes[i], type)) tab = i;
        if (section != tab) pictures.section(app, kTypes[section = tab]);
        chosen = 0;
        tried[0] = 0;
        show_kind[0] = 0;
        dressed = false;
        list(app, item);
        if (!*item) for (unsigned i = 0; i < count; ++i) if (rows[i].worn) chosen = i;
        at = static_cast<float>(chosen);
        pictures.near(rows, count, chosen);
    }
    /* The window a purchase waits for (0x4a50e03c). false: there is none. */
    bool asks(const App &app, DialogSpec &d) {
        if (forge.asks) { forge.question(app, d); return true; }
        if (forge_told) {                                   /* tutorial_forge_show_enchantment */
            forge_told = false;
            d = DialogSpec{};
            std::snprintf(d.title, sizeof(d.title), "%s", app.word("characterSensei"));
            std::snprintf(d.image, sizeof(d.image), "character_sensei");
            std::snprintf(d.lines[0], sizeof(d.lines[0]), "%s", app.word("tutorial_forge_show_enchantment"));
            d.count = 1;
            d.buttons[SF2_BUTTON_RIGHT].there = true;
            std::snprintf(d.buttons[SF2_BUTTON_RIGHT].text, sizeof(d.buttons[0].text), "%s", app.word("dlgStoryThanks"));
            return true;
        }
        if (!deal.there || !count) return false;
        const Sf2ShopRow &r = rows[chosen];
        d = DialogSpec{};
        d.type = DialogSpec::kNoAvatar;
        std::snprintf(d.title, sizeof(d.title), "%s", app.word(r.owned ? "dlgUpgradeTitle" : "dlgBuyTitle"));
        std::snprintf(d.lines[0], sizeof(d.lines[0]), "%s", app.word(r.owned ? "dlgUpgradeMessage" : "dlgBuyMessage"));
        std::snprintf(d.lines[1], sizeof(d.lines[1]), "\xee\x80%c %lld?", deal.rubies ? 0x81 : 0x82,
                      static_cast<long long>(deal.rubies ? rubies(r) : app.coins(coins(r))));      /* U+E001 ruby, U+E002 gold: ui::kInline */
        d.count = 2;
        d.buttons[SF2_BUTTON_LEFT].there = d.buttons[SF2_BUTTON_RIGHT].there = true;
        d.buttons[SF2_BUTTON_LEFT].colour = DialogSpec::Button::kRedButton;
        d.buttons[SF2_BUTTON_RIGHT].colour = DialogSpec::Button::kGreenButton;
        std::snprintf(d.buttons[SF2_BUTTON_LEFT].text, sizeof(d.buttons[0].text), "%s", app.word("dlgCancelButton"));
        std::snprintf(d.buttons[SF2_BUTTON_RIGHT].text, sizeof(d.buttons[0].text), "%s", app.word(r.owned ? "dlgUpgradeButton" : "shopBuy"));
        return true;
    }
    void decide(App &app, bool yes) {
        if (forge.asks) {
            const bool first = forge.lesson;
            if (!forge.decide(app, yes)) return;
            forge_told = first;
            forge.lesson = false;
            ++revision;
            drawers.want(Drawers::kProperties);             /* the drawer shows what the thing has now */
            Enchantment got[Enchantment::kMost];
            if (count && Enchantment::of(app, rows[chosen].node, got)) tell(app.word(got[0].alias));
            return;
        }
        if (deal.there && yes && count && !std::strcmp(rows[chosen].name, deal.name)) trade(app, deal.rubies);
        deal.there = false;
    }
    /* The forge for the thing in the middle of the roll. recipe "": the first one; lesson: ShowForgeTutorial. */
    void open_forge(App &app, const char *recipe, bool lesson) {
        if (!count || !app.forge.tree.nodes) return;
        if (!rows[chosen].owned) for (unsigned i = 0; i < count; ++i) if (rows[i].owned) { chosen = i; at = static_cast<float>(i); }
        if (!rows[chosen].owned) return;
        drawers.want(Drawers::kNone);
        forge.show(app, rows[chosen].node, recipe, lesson);
    }
    bool forging() const { return forge.open; }
    /* true: the player leaves. */
    bool update(App &app, const ui::Input &in) {
        if (said_frames) --said_frames;
        if (looked.revision != revision || looked.chosen != chosen) { looked = {revision, chosen}; pictures.near(rows, count, chosen); }
        if (forge.open) {
            const auto said_now = forge.update(app, in);
            if (said_now == ForgeWindow::kLocked && forge.recipe() == SF2_FORGE_RECIPES - 1u) tell(app.word("forgeRecipeComplexLocked"));
            return false;
        }
        veil = std::clamp(veil + (trying ? 1.0f / 6.0f : -1.0f / 8.0f), 0.0f, 1.0f);
        if (trying || veil > 0.0f) return false;            /* the list and its buttons are off while the strike plays */
        const float rest = static_cast<float>(chosen) - at;
        at += std::fabs(rest) < 0.02f ? rest : rest * 0.25f;
        int to = static_cast<int>(tab) + ((in.down & KEY_R) ? 1 : 0) - ((in.down & KEY_L) ? 1 : 0);
        if (to = (to + static_cast<int>(kTabs)) % static_cast<int>(kTabs); to != static_cast<int>(tab)) show(app, kTypes[to], "");
        if (const int step = -in.updown(); step && count) chosen = static_cast<unsigned>(std::clamp(static_cast<int>(chosen) + step, 0, static_cast<int>(count) - 1));
        if ((in.down & KEY_RIGHT) && drawers.shut() && can_forge(app)) { open_forge(app, "", false); return false; }
        if (const int way = ((in.down & KEY_RIGHT) ? 1 : 0) - ((in.down & KEY_LEFT) ? 1 : 0); way && drawers.step(way)) ++revision;     /* a press, not a held key: Left goes round */
        drawers.move();
        if (in.yes()) offer(app, false);
        else if (in.down & KEY_Y) offer(app, true);
        else if (in.down & KEY_X) wear(app);
        return in.back();
    }
    /* The fighter beside the roll. By the word of the user, not of <Shop><Override>: he comes once with the weapon he wears and goes on with
     * his stance in every section; only the thing that is tried on, put on or taken off changes. A new start needs another weapon. */
    bool dress(App &app, FightScreen &fight) {
        if (dressed) {
            if (trying && *pending_tryon && veil >= 0.85f) {
                char play[32];
                std::snprintf(play, sizeof(play), "%s", pending_tryon);
                pending_tryon[0] = 0;
                if (!fight.play_shop(play)) trying = false;
            }
            fight.stand_still();
            if (trying && !*pending_tryon && !fight.shop_move_id) trying = false;
            return !fight.arena.error;
        }
        char given[SF2_SLOTS][SF2_NAME]{}, wanted[SF2_SLOTS][SF2_NAME]{};
        if (const int32_t slot = sf2_shop_slot(kTypes[tab]); *tried && slot >= 0 && slot <= SF2_SLOT_WEAPON) std::snprintf(given[slot], SF2_NAME, "%s", tried);
        for (unsigned i = 0; i < SF2_SLOTS; ++i) std::memcpy(wanted[i], *given[i] ? given[i] : app.account.worn[i], SF2_NAME);
        const bool same_weapon = stands && !std::strcmp(shows[SF2_SLOT_WEAPON], wanted[SF2_SLOT_WEAPON]);
        const bool same_clothes = !std::strcmp(shows[SF2_SLOT_ARMOR], wanted[SF2_SLOT_ARMOR]) && !std::strcmp(shows[SF2_SLOT_HELM], wanted[SF2_SLOT_HELM]);
        char play[32] = "";
        std::snprintf(play, sizeof(play), "%s", show_kind);
        show_kind[0] = 0;
        dressed = true;
        const bool calm = tab == 1u || tab == 2u;           /* Armor, Helm: ShopIdle without the weapon (fight_screen.h be_calm) */
        if (same_weapon && same_clothes) {
            fight.be_calm(calm);
            start(fight, play);
            return dress(app, fight);
        }
        if (same_weapon) fight.be_calm(calm);
        if (same_weapon ? fight.change_clothes(given) : fight.stand(app, given)) {
            std::memcpy(shows, wanted, sizeof(shows));
            stands = true;
            fight.be_calm(calm);
            start(fight, play);
            return true;
        }
        if (!*tried && stands && same_weapon) { GameFiles::forgive(); return true; }
        GameFiles::forgive();                               /* a thing whose model or Moves the port does not have yet stays in the roll only */
        tell(app.port_word(PortText::kCannotShow));
        tried[0] = 0;
        std::memset(given, 0, sizeof(given));
        std::snprintf(given[SF2_SLOT_WEAPON], SF2_NAME, "Fists");
        std::memcpy(shows, given, sizeof(shows));
        stands = true;
        return fight.stand(app, given);
    }

    /* What stands still is in the texture of still: the screen, then the panel on the right, then the roll. Every part is painted again only
     * when it changes; the fighter and what may lie over him are drawn in every frame. */
    void draw(const App &app, float eye, const FightScreen &fight) const {
        const ui::View v = ui::deep(ui::kScreen, eye, -0.3f);
        const uint32_t state = ui::Look::of([&] {
            ui::Look::all(eye, revision, tab, app.account.money, app.account.bonus, app.account.level, app.account.experience, app.text.serial);
        });
        const uint32_t row = state ^ chosen * 0x9e3779b1u, place = ui::Look::of([&] { ui::Look::word(row); ui::Look::add(at); });
        const auto behind = [&] {
            back.draw(ui::deep(ui::kScreen, eye, 1.0f), "full", 640.0f, 384.0f, ui::cover(eye));
            ui::shade(90u << 24);
        };
        constexpr float u = ui::kUnit, kRollLeft = 386.0f, kRollRight = 857.0f, kRollTop = 700.0f, kBand = 118.0f;
        still.part(0, 0.0f, 0.0f, 400.0f, 240.0f, state, [&] {
            behind();
            ui::box(ui::kScreen, 640.0f, 59.0f, 1300.0f, kBand, 0xff000000u);
            for (unsigned i = 0; i < kTabs; ++i) {
                char name[32];
                std::snprintf(name, sizeof(name), "tab_%s%s", kTypes[i], i == tab ? "_active" : "");
                parts.draw(v, name, 392.0f + 124.0f * static_cast<float>(i), 59.0f);
            }
            ui::cap(v, app, "L", 258.0f, 59.0f);
            ui::cap(v, app, "R", 1022.0f, 59.0f);
            for (const float y : {679.0f, 131.0f}) app.common.draw(v, "Roll_right", 848.0f, y);
            draw_top_panel(app, eye);
        });
        still.part(1, v.px(820.0f), v.py(626.0f), v.px(1136.0f), v.py(184.0f), row, [&] { behind(); if (count) info(app, v, rows[chosen]); });
        still.part(2, v.px(kRollLeft), v.py(kRollTop), v.px(kRollRight), v.py(110.0f), place, [&] {
            behind();
            if (count) parts.draw(v, "Info_Panel", 977.0f, 405.0f);
            ui::box(ui::kScreen, 640.0f, 59.0f, 1300.0f, kBand, 0xff000000u);
            /* The roll 494 x 548 around (640; 405). */
            paper.fill(v, "Roll_MAP", 640.0f, 405.0f, 382.0f, 548.0f);
            paper.fill(v, "Paper_left", 422.0f, 405.0f, 58.0f, 548.0f);
            paper.fill(v, "Paper_right", 858.0f, 405.0f, 58.0f, 548.0f);
            items(app, v);
            parts.draw(v, parts.find("Roll_Shadow"), 640.0f, 405.0f, 1.0f, 514.0f / 474.0f);
            for (const float y : {679.0f, 131.0f}) {
                app.common.fill(v, "Roll_center", 640.0f, y, 340.0f, 37.0f);
                app.common.draw(v, "Roll_left", 432.0f, y);
                app.common.draw(v, "Roll_right", 848.0f, y);
            }
            draw_top_panel(app, eye);
        });
        still.show();
        {
            if (veil <= 0.0f) {                             /* a drawer that comes out covers him from its left edge on: no legs below it (videos 0649, 0650) */
                const float drawn = std::max(drawers.of(Drawers::kNumbers), drawers.of(Drawers::kProperties)), edge = 588.0f - 285.0f * drawn - 152.0f;
                const ui::Clip fighter(ui::kScreen, 0.0f, kBand, v.px(drawn > 0.0f ? std::min(451.0f, edge) : 451.0f) / u, 672.0f);
                fight.draw_standing(350.0f, 239.0f, std::round(eye * 0.4f));
            }
            const ui::Clip free(ui::kScreen, 0.0f, kBand, v.px(451.0f) / u, 672.0f);
            const auto enchanted = [&] {
                properties.draw(app, v, parts, count ? rows[chosen].node : SF2_TREE_NONE, drawers.of(Drawers::kProperties), [&](int32_t value) { return share(app, "Enchantment", value); });
            };
            const bool above = drawers.of(Drawers::kProperties) > 0.0f;         /* the open one lies over the tab of the other: z 20 and 10 */
            if (!above) enchanted();
            numbers(app, v);
            if (above) enchanted();
            paper.fill(v, "Paper_left", 422.0f, 405.0f, 58.0f, 548.0f);     /* the edge of the roll is over them */
            for (const float y : {679.0f, 131.0f}) app.common.draw(v, "Roll_left", 432.0f, y);
        }
        if (count) properties.tell(app, v, rows[chosen].node, drawers.of(Drawers::kProperties));
        if (count && !drawers.open()) {                        /* the open drawer lies there */
            ui::button_cap(v, app, app.word(!rows[chosen].owned ? "btnShopTry" : rows[chosen].worn ? "btnShopUnequip" : "btnShopEquip"),
                           "X", 246.0f, can_forge(app) ? 581.0f : 548.0f, DialogSpec::Button::kBeigeButton, false, 282.0f);
            /* docs/SHOP_LAYOUT.md: with the forge there are two of them, the green one below. Right opens it. */
            if (can_forge(app)) ui::button_cap(v, app, app.word("btnEnchantment"), ">", 246.0f, 500.0f, DialogSpec::Button::kGreenButton, false, 282.0f);
        }
        if (veil > 0.0f) {                                  /* 0x4a659cb0: shop UI fades away cleanly revealing the original dojo background */
            const float t = veil * veil * (3.0f - 2.0f * veil);
            {
                const ui::Clip area(ui::kScreen, 0.0f, 0.0f, 1280.0f, 706.0f);
                const float c = ui::cover(eye);
                back.draw(ui::deep(ui::kScreen, eye, 1.0f), back.find("full"), 640.0f, 384.0f, c, c, t);
                ui::shade(static_cast<u32>(90.0f * t) << 24);
            }
            const ui::Clip fighter(ui::kScreen, 0.0f, 0.0f, 1280.0f, 706.0f);
            fight.draw_standing(350.0f, 239.0f, std::round(eye * 0.4f));
        }
        forge.draw(app, v, paper, properties);
        if (said_frames) {
            ui::box(v, 640.0f, 384.0f, 1100.0f, 110.0f, 0xe01b252fu);
            app.text.draw(v, said, 640.0f, 384.0f, 60.0f, ui::kSand, ui::kCentre, 1060.0f);
        }
    }

private:
    void items(const App &app, const ui::View &v) const {
        if (!count) {
            ui::Paragraph p;
            p.set(app.text, app.word(tab == 4u ? "shopMagicLocked" : "shopRangedLocked"), 55.0f, 340.0f);
            p.draw(v, app.text, 640.0f, 405.0f, 55.0f, 62.0f, ui::kDark);
            return;
        }
        const float high = kHeights[tab], step = high + kGaps[tab];
        /* Nothing comes out over the rolls: the list is seen between them (544 high, 0x4a657fa4). */
        const ui::Clip window(v, 440.0f, 149.5f, 840.0f, 660.5f);
        for (unsigned i = 0; i < count; ++i) {
            const float away = (static_cast<float>(i) - at) * step, y = 405.0f - away;
            if (std::fabs(away) > 272.0f + high * 0.5f + 60.0f) continue;
            const Sf2ShopRow &r = rows[i];
            const bool locked = r.locked && !r.owned;
            const float alpha = std::clamp(1.0f - 0.5f * std::fabs(away) / 272.0f, 0.5f, 1.0f) * (locked ? 0.5f : 1.0f), low = y - high * 0.5f - 20.0f;
            if (i == chosen) ui::box(v, 640.0f, y, 398.0f, high, 0x30000000u);
            if (const auto *sheet = pictures.of(r.image)) { const auto *p = sheet->find(r.image); sheet->draw(v, p, 640.0f, y, high / p->canvas_h * 0.98f, high / p->canvas_h * 0.98f, alpha); }
            else app.text.draw(v, app.word(r.name), 640.0f, y, 55.0f, ui::faded(ui::kDark, alpha), ui::kCentre, 360.0f);
            char number[8];
            std::snprintf(number, sizeof(number), "%lu", static_cast<unsigned long>(r.owned ? std::max<uint32_t>(1u, r.upgrade_level / 100u) : static_cast<uint32_t>(r.level)));
            parts.draw(v, "star", 640.0f - 156.5f, low, 1.0f, alpha);
            app.numbers.draw(v, number, 640.0f - 125.0f, low - 6.0f, 65.0f, ui::faded(kGold, alpha), ui::kLeft);
            properties.on_row(app, v, r.node, 640.0f, low, alpha);
            if (r.worn) parts.draw(v, "wear", 742.0f, low, 1.0f, alpha);
            if (r.owned) parts.draw(v, "jackdaw_green", 790.0f, low, 1.0f, alpha);
            if (locked) app.common.draw(v, "lock", 640.0f, y, 1.0f);
        }
    }

    /* Start + gain for the level + what is worn (0x4a6d40a0); swap: with this thing on instead of the one in its place. */
    static int32_t total(const Sf2FightPlayer &p, const char *name) {
        const auto value = [&](const Sf2FightAttributeList &l) {
            for (uint32_t i = 0; i < l.count; ++i) if (!std::strncmp(l.values[i].name.data, name, l.values[i].name.length) && !name[l.values[i].name.length]) return l.values[i].value;
            return int32_t{0};
        };
        int32_t sum = value(p.numbers.start) + value(p.numbers.gain) * p.numbers.level;
        for (uint32_t i = 0; i < p.numbers.item_count; ++i) sum += value(p.numbers.items[i]);
        return sum;
    }
    /* The drawer: the panel 304 x 433, open around X 303, behind the roll when it is closed (docs/SHOP_LAYOUT.md, 3 and 6.1). */
    void numbers(const App &app, const ui::View &v) const {
        const float drawn = drawers.of(Drawers::kNumbers);
        const float x = 588.0f - 285.0f * drawn;
        parts.draw(v, drawn > 0.5f ? "Right_flag" : "Left_flag", x - 152.0f - 24.0f, 450.0f);
        if (drawn <= 0.0f) return;
        parts.draw(v, parts.find("Info_Panel"), x, 405.0f, -1.0f, 1.0f);
        static constexpr const char *kShown[] = {"HeadDefense", "BodyDefense", "UnarmedDamage", "WeaponDamage", "RangedDamage", "MagicDamage"};
        if (tally.revision != revision || tally.chosen != chosen) count_up(app, kShown);
        float y = 405.0f + 2.5f * 67.0f;
        for (unsigned i = 0; i < 6u; ++i) {
            char text[32];
            std::snprintf(text, sizeof(text), "attribute_%s", kShown[i]);
            parts.draw(v, text, x - 88.5f, y, 0.85f);
            std::snprintf(text, sizeof(text), "%ld", static_cast<long>(tally.value[i]));
            app.numbers.draw(v, text, x - 43.0f, y + 10.0f, 47.0f, ui::kDark, ui::kLeft);
            if (const int32_t change = tally.change[i]) {
                const float after = x - 34.0f + app.numbers.width(text, 47.0f);
                std::snprintf(text, sizeof(text), "%+ld", static_cast<long>(change));
                app.numbers.draw(v, text, after, y + 10.0f, 45.0f, change > 0 ? 0xff2f6b55u : 0xff16129du, ui::kLeft);
            }
            constexpr float k = 150.0f / 219.0f;
            parts.draw(v, parts.find("bar_0"), x + 32.0f, y - 18.0f, k, 17.0f / 18.0f);
            parts.draw(v, parts.find("bar_2"), x + 32.0f, y - 18.0f, k, 17.0f / 18.0f, 1.0f, 0.0f, 0.0f, tally.part[i]);
            y -= 67.0f;
        }
    }
    /* The whole list of things is read for these numbers: once for a choice, not in every picture. */
    mutable struct { uint32_t revision = UINT32_MAX, chosen = 0; int32_t value[6]{}, change[6]{}; float part[6]{}; } tally;
    void count_up(const App &app, const char *const names[6]) const {
        tally.revision = revision;
        tally.chosen = chosen;
        Sf2FightPlayer now, then;
        if (!sf2_fight_player_read(&now, &app.account, nullptr, &app.items.tree, &app.progress.tree)) return;
        char given[SF2_SLOTS][SF2_NAME]{};
        const int32_t slot = sf2_shop_slot(kTypes[tab]);
        const bool other = count && !rows[chosen].worn && slot >= 0;
        if (other) std::snprintf(given[slot], SF2_NAME, "%s", rows[chosen].name);
        if (!sf2_fight_player_read(&then, &app.account, given, &app.items.tree, &app.progress.tree)) return;
        for (unsigned i = 0; i < 6u; ++i) {
            const char *const n = names[i];
            const int32_t value = total(now, n);
            const int32_t change = other && rows[chosen].owned ? sf2_item_attribute(&app.items.tree, rows[chosen].node, rows[chosen].upgrade_level, n) +
                total(then, n) - sf2_item_attribute(&app.items.tree, rows[chosen].node, 0u, n) - value : total(then, n) - value;
            tally.value[i] = value;
            tally.change[i] = change;
            tally.part[i] = share(app, n, value);
        }
    }

    /* 0x4a644f14: the share of a bar, from <BarScales>. */
    static float share(const App &app, const char *name, int32_t value) {
        const Sf2Tree &t = app.settings.tree;
        const uint32_t all = sf2_tree_child(&t, 0, "BarScales"), scale = all == SF2_TREE_NONE ? all : sf2_tree_find(&t, all, "BarScale", "Name", std::strcmp(name, "UnarmedDamage") ? name : "BodyDefense");
        const uint32_t limits = scale == SF2_TREE_NONE ? scale : sf2_tree_child(&t, scale, "ItemLimits");
        if (limits == SF2_TREE_NONE) return 0.5f;
        uint32_t row = SF2_TREE_NONE;
        for (uint32_t l = sf2_tree_child(&t, limits, "Limit"); l != SF2_TREE_NONE && row == SF2_TREE_NONE; l = sf2_tree_next(&t, l, "Limit")) {
            const char *levels = sf2_tree_attribute(&t, l, "Level");
            if (!levels) row = l;                           /* the last one fits every level */
            for (const char *p = levels; p && *p && row == SF2_TREE_NONE;) {
                char *end;
                if (std::strtoul(p, &end, 10) == app.account.level) row = l;
                p = *end == '|' ? end + 1 : nullptr;
            }
        }
        if (row == SF2_TREE_NONE) return 0.5f;
        const float top = static_cast<float>(sf2_tree_integer(&t, row, "LevelMultiplier", 0) * static_cast<int32_t>(app.account.level) + sf2_tree_integer(&t, row, "Shift", 0));
        return std::clamp(std::exp2((static_cast<float>(value) - top) * std::strtof(sf2_tree_attribute_or(&t, scale, "Power", "0.5"), nullptr) / 10.0f), 0.03f, 1.0f);
    }

    /* The panel 304 x 433 around (977; 405). */
    void info(const App &app, const ui::View &v, const Sf2ShopRow &r) const {
        constexpr float x = 977.0f, y = 405.0f;
        static constexpr const char *kShown[] = {"HeadDefense", "BodyDefense", "UnarmedDamage", "WeaponDamage", "RangedDamage", "MagicDamage"};
        parts.draw(v, "Info_Panel", x, y);
        app.text.draw(v, app.word(r.name), x, y + 151.5f, 65.0f, ui::kDark, ui::kCentre, 244.0f);
        const Sf2Tree &t = app.items.tree;
        const uint32_t then_level = r.next == SF2_TREE_NONE ? r.upgrade_level : static_cast<uint32_t>(sf2_tree_integer(&t, r.next, "UpgradeLevel", 0));
        unsigned lines = 0;
        for (const char *n : kShown) lines += sf2_item_attribute(&t, r.node, r.upgrade_level, n) != 0;
        float line = y + 37.0f + 30.0f * static_cast<float>(lines ? lines - 1u : 0u);
        char text[48];
        for (const char *n : kShown) {
            const int32_t now = sf2_item_attribute(&t, r.node, r.upgrade_level, n), then = sf2_item_attribute(&t, r.node, then_level, n);
            if (!now) continue;
            std::snprintf(text, sizeof(text), "attribute_%s", n);
            parts.draw(v, text, x - 108.0f + 23.4f, line, 0.85f);
            std::snprintf(text, sizeof(text), "%ld", static_cast<long>(now));
            app.numbers.draw(v, text, x - 51.0f, line + 10.0f, 50.0f, ui::kDark, ui::kLeft);
            const float after = x - 44.0f + app.numbers.width(text, 50.0f);
            if (then > now) {
                std::snprintf(text, sizeof(text), "(+%ld)", static_cast<long>(then - now));
                app.numbers.draw(v, text, after, line + 10.0f, 45.0f, kGain, ui::kLeft);
            }
            constexpr float k = 170.0f / 219.0f;
            parts.draw(v, parts.find("bar_0"), x + 27.0f, line - 14.0f, k, 17.0f / 18.0f);
            parts.draw(v, parts.find("bar_4"), x + 27.0f, line - 14.0f, k, 17.0f / 18.0f, 1.0f, 0.0f, 0.0f, share(app, n, then));
            parts.draw(v, parts.find("bar_2"), x + 27.0f, line - 14.0f, k, 17.0f / 18.0f, 1.0f, 0.0f, 0.0f, share(app, n, now));
            line -= 60.0f;
        }
        if (r.owned && r.next != SF2_TREE_NONE) {
            if (sf2_tree_integer(&t, r.next, "Milestone", 0)) std::snprintf(text, sizeof(text), "%s", app.word("shopUpgrade"));
            else std::snprintf(text, sizeof(text), "%s %lu", app.word("shopUpgrade"), static_cast<unsigned long>(then_level % 100u / 10u));
            app.text.draw(v, text, x, y - 40.0f, 52.0f, ui::kDark, ui::kCentre, 230.0f);
        }
        if (!sells(r)) return;
        const int64_t gold = coins(r);
        const int32_t stones = rubies(r);
        const bool both = gold && stones, shut = closed(r);
        if (gold) price(app, v, "A", ui::coin_picture, app.coins(gold), gold > app.account.money && !shut, x, y - (both ? 101.5f : 134.5f), r.owned, shut);
        if (stones) price(app, v, "Y", "ruby", stones, stones > app.account.bonus && !shut, x, y - (both ? 167.5f : 134.5f), r.owned, shut);
    }
    void price(const App &app, const ui::View &v, const char *key, const char *coin, int64_t cost, bool poor, float x, float y, bool upgrade, bool shut) const {
        char text[24];
        std::snprintf(text, sizeof(text), "%lld", static_cast<long long>(cost));
        constexpr float kCoin = 36.0f, kGapCoin = 6.0f, kGapCap = 10.0f, kCapSize = ui::kInCap;
        const float alpha = shut ? 0.5f : 1.0f;
        float num_size = 60.0f, num_w = app.numbers.width(text, num_size);
        constexpr float kMaxNum = 242.0f - 58.0f - kCoin - kGapCoin - kGapCap - kCapSize;
        if (num_w > kMaxNum) { num_size *= kMaxNum / num_w; num_w = kMaxNum; }
        const float total = kCoin + kGapCoin + num_w + kGapCap + kCapSize, left = x - total * 0.5f;
        ui::button(v, app, "", x, y, upgrade ? DialogSpec::Button::kBeigeButton : DialogSpec::Button::kGreenButton, false, 242.0f, alpha);
        app.common.draw(v, coin, left + kCoin * 0.5f, y, 0.8f, alpha);
        app.numbers.draw(v, text, left + kCoin + kGapCoin, y, num_size, ui::faded(poor ? kPoor : ui::kDark, alpha), ui::kLeft);
        ui::cap(v, app, key, left + total - kCapSize * 0.5f, y, alpha, kCapSize);
    }

};

/* The profile (docs/SHOP_LAYOUT.md, 6): the perk tree and the Moves of the fighter who stands on the left. The page of the achievements
 * is not there yet: its button is pale, as that of an empty page (the seals before the first one is won). */
class ProfileScreen {
    static constexpr unsigned kMost = 64;
    static constexpr float kStep = 135.0f;                  /* rows of 100 with 35 between */
    ui::Atlas back, parts;
    ui::Paper paper;
    Sf2PerkRow rows[kMost]{};
    unsigned count = 0, chosen = 0, side = 0, frame = 0;
    float at = 0.0f;
    mutable ui::Still still;

    /* The second page (0x4a5d8678): the Moves the fighter really has with what he wears and knows, by their Rank, with the keys of the pack. */
    static constexpr unsigned kMostKeys = 5, kShow = 150;
    static constexpr float kMoveStep = 134.0f;
    struct Strike { const char *name, *icon, *words; int32_t rank; uint8_t keys[kMostKeys]; uint8_t count; };
    std::vector<Strike> strikes;
    /* The fourth page (0x4a5d7208): what the bosses left, things of the Type Seal. */
    static constexpr unsigned kFeatPage = 2u, kSealPage = 3u;
    FeatPage feats;                                         /* achievements.h */
    std::vector<uint32_t> seals;                            /* their rows in list.xml, in its order */
    unsigned seal = 0;
    float seal_at = 0.0f;
    void read_seals(const App &app) {
        seals.clear();
        const Sf2Tree &t = app.items.tree;
        for (uint32_t n = sf2_tree_child(&t, sf2_tree_child(&t, 0, "Items"), "Item"); n != SF2_TREE_NONE; n = sf2_tree_next(&t, n, "Item")) {
            if (std::strcmp(sf2_tree_attribute_or(&t, n, "Type", ""), "Seal")) continue;
            const Sf2AccountItem *row = sf2_account_item(const_cast<Sf2Account *>(&app.account), sf2_tree_attribute_or(&t, n, "Name", ""), 0);
            if (row && row->count > 0) seals.push_back(n);
        }
        seal = 0;
        seal_at = 0.0f;
    }

    unsigned page = 0, strike = 0, show = 0;                /* show: frames of a Move that is shown, 0: none */
    float strike_at = 0.0f;
    bool dressed = false;

    static void add_keys(Strike &s, const Sf2KeyList &list, bool ways) {
        for (uint32_t i = 0; i < list.count; ++i) {
            const uint32_t key = list.values[i];
            bool there = false;
            for (unsigned k = 0; k < s.count; ++k) there |= s.keys[k] == key;
            if (key && key < 15u && (key < 9u) == ways && !there && s.count < kMostKeys) s.keys[s.count++] = static_cast<uint8_t>(key);
        }
    }
    void read_strikes(const App &app, const FightScreen &fight) {
        strikes.clear();
        const Sf2Tree &t = app.moves.tree;
        const Sf2MoveSetMoves &mine = fight.arena.session.fighters[0].set.moves;
        for (uint32_t k = 0; k < mine.count; ++k) {
            const Sf2MoveProducerMove &move = *mine.items[k]->move;
            char name[64];
            if (!move.names.count) continue;
            std::snprintf(name, sizeof(name), "%.*s", static_cast<int>(move.names.items[0].length), move.names.items[0].data);
            const uint32_t row = sf2_tree_find(&t, 0, "Move", "Name", name);
            if (row == SF2_TREE_NONE) continue;
            Strike s{sf2_tree_attribute_or(&t, row, "Name", ""), sf2_tree_attribute_or(&t, row, "Icon", ""), sf2_tree_attribute(&t, row, "Keys"),
                     sf2_tree_integer(&t, row, "Rank", 0), {}, 0};
            const Sf2MoveCondition *found = nullptr;
            if (!s.words && sf2_move_keys_find(move.conditions, move.condition_count, &found) == SF2_ANIM_OK && found && found->keys)
                for (const bool ways : {true, false}) { add_keys(s, found->keys->direct.hold, ways); add_keys(s, found->keys->direct.tap, ways); }
            strikes.push_back(s);
        }
        std::stable_sort(strikes.begin(), strikes.end(), [](const Strike &a, const Strike &b) { return a.rank < b.rank; });
        if (strike >= strikes.size()) strike = 0;
        strike_at = static_cast<float>(strike);
    }

    void read(const App &app) { count = sf2_perk_rows(&app.progress.tree, &app.account, rows, kMost); }
    bool chooses(unsigned i) const { for (unsigned o = 0; o < rows[i].count; ++o) if (rows[i].options[o].state == SF2_PERK_OPEN) return true; return false; }
    void to_open() {                                        /* the row that waits, else the last one that was passed */
        chosen = 0;
        for (unsigned i = 0; i < count; ++i) if (chooses(i) || rows[i].options[0].state != SF2_PERK_CLOSED) chosen = i;
        side = 0;
        for (unsigned o = rows[chosen].count; o-- > 0;) if (rows[chosen].options[o].state == SF2_PERK_OPEN || rows[chosen].options[o].state == SF2_PERK_LEARNED) side = o;
    }
    const char *picture(const App &app, const char *name) const {
        const uint32_t row = sf2_tree_find(&app.perks.tree, 0, "Perk", "Name", name);
        return row == SF2_TREE_NONE ? "" : sf2_tree_attribute_or(&app.perks.tree, row, "Image", "");
    }

public:
    bool enter(App &app) {
        read(app);
        read_seals(app);
        to_open();
        page = strike = show = 0;
        dressed = false;
        at = static_cast<float>(chosen);
        (void)still.make();
        return back.load("romfs:/ui/shop_back.sf2") && parts.load("romfs:/ui/profile.sf2") && feats.enter(app) && paper.load();
    }
    void leave() { still.drop(); back.destroy(); parts.destroy(); paper.destroy(); feats.leave(); std::vector<Strike>().swap(strikes); std::vector<uint32_t>().swap(seals); }
    /* The fighter in his own things (0x4a4a4ab0). While a Move is shown its keys are pressed as a player would: first the way, then the strike. */
    bool dress(App &app, FightScreen &fight) {
        if (show && --show == 0u) dressed = false;          /* back to the stance and to the place */
        if (dressed) {
            bool keys[kKeys] = {};
            if (const unsigned past = kShow - show; show && strike < strikes.size() && past >= 10u && past < 22u)
                for (unsigned i = 0; i < strikes[strike].count; ++i) if (strikes[strike].keys[i] < 9u || past >= 13u) keys[strikes[strike].keys[i]] = true;
            fight.stand_still(keys);
            return !fight.arena.error;
        }
        char given[SF2_SLOTS][SF2_NAME]{};
        dressed = true;
        if (!fight.stand(app, given)) {                     /* a weapon the port cannot show yet */
            GameFiles::forgive();
            std::snprintf(given[SF2_SLOT_WEAPON], SF2_NAME, "Fists");
            if (!fight.stand(app, given)) return false;
        }
        read_strikes(app, fight);
        return true;
    }
    bool update(App &app, const ui::Input &in) {
        ++frame;
        if (show) return false;                             /* the list is off until the Move is over */
        if (in.down & (KEY_L | KEY_R)) {                    /* round the pages that have something */
            const unsigned there = seals.empty() ? 3u : 4u;
            page = (page + (in.down & KEY_R ? 1u : there - 1u)) % there;
            if (page == kFeatPage) feats.show();
        }
        if (page == kFeatPage) { feats.update(app, in); return in.back(); }
        if (page == kSealPage) {
            const float way = static_cast<float>(seal) - seal_at;
            seal_at += std::fabs(way) < 0.02f ? way : way * 0.25f;
            if (const int step = -in.updown()) seal = static_cast<unsigned>(std::clamp(static_cast<int>(seal) + step, 0, static_cast<int>(seals.size()) - 1));
            return in.back();
        }
        if (page) {
            const float way = static_cast<float>(strike) - strike_at;
            strike_at += std::fabs(way) < 0.02f ? way : way * 0.25f;
            if (const int step = -in.updown(); step && !strikes.empty()) strike = static_cast<unsigned>(std::clamp(static_cast<int>(strike) + step, 0, static_cast<int>(strikes.size()) - 1));
            if (in.yes() && strike < strikes.size() && strikes[strike].count) show = kShow;
            return in.back();
        }
        const float rest = static_cast<float>(chosen) - at;
        at += std::fabs(rest) < 0.02f ? rest : rest * 0.25f;
        if (!count) return in.back();
        if (const int step = -in.updown()) { chosen = static_cast<unsigned>(std::clamp(static_cast<int>(chosen) + step, 0, static_cast<int>(count) - 1)); side = std::min(side, static_cast<unsigned>(rows[chosen].count) - 1u); }
        if (const int step = in.across()) side = static_cast<unsigned>(std::clamp(static_cast<int>(side) + step, 0, static_cast<int>(rows[chosen].count) - 1));
        if (in.yes() && sf2_perk_learn(&app.progress.tree, &app.account, rows[chosen].level, rows[chosen].options[side].name)) {
            app.play("learn");
            app.dirty = true;
            read(app);
            dressed = false;                                /* a perk may open a Move */
            for (unsigned i = chosen + 1u; i < count; ++i) if (chooses(i)) { chosen = i; side = 0; break; }       /* the next row opens */
        }
        return in.back();
    }

    /* As the shop: what stands still is in a texture, part by part; the blinking frame of the tree lives in the part of the roll. */
    void draw(const App &app, float eye, const FightScreen &fight) const {
        const ui::View v = ui::deep(ui::kScreen, eye, -0.3f);
        constexpr float u = ui::kUnit, kBand = 118.0f;
        const auto behind = [&] {
            back.draw(ui::deep(ui::kScreen, eye, 1.0f), "full", 640.0f, 384.0f, ui::cover(eye));
            ui::shade(90u << 24);
        };
        const auto rolls = [&](bool left_only) {
            for (const float y : {679.0f, 131.0f}) {
                if (!left_only) app.common.fill(v, "Roll_center", 640.0f, y, 340.0f, 37.0f);
                app.common.draw(v, "Roll_left", 432.0f, y);
                if (!left_only) app.common.draw(v, "Roll_right", 848.0f, y);
            }
        };
        const uint32_t state = ui::Look::of([&] {
            ui::Look::all(eye, page, app.account.money, app.account.bonus, app.account.level, app.account.experience, app.account.perk_count, app.text.serial, show != 0u, seals.size(), app.rewards_waiting, app.perks_waiting);
        });
        still.part(0, 0.0f, 0.0f, 400.0f, 240.0f, state, [&] {
            behind();
            ui::box(ui::kScreen, 640.0f, 59.0f, 1300.0f, kBand, 0xff000000u);
            if (!show) {
                static constexpr const char *kTabs[4] = {"tab_Progress", "tab_Strikes", "tab_Achiev", "tab_Seal"};
                for (unsigned i = 0; i < 4u; ++i) {
                    char name[32];
                    std::snprintf(name, sizeof(name), "%s_%s", kTabs[i], i == page ? "Active" : "Inactive");
                    parts.draw(v, name, 410.5f + 153.0f * static_cast<float>(i), 59.0f, 1.0f, i < kSealPage || !seals.empty() ? 1.0f : 0.5f);
                    draw_notice(app, v, 410.5f + 153.0f * static_cast<float>(i), 59.0f, i == kFeatPage ? app.rewards_waiting : !i ? app.perks_waiting : 0u);
                }
                ui::cap(v, app, "L", 280.0f, 59.0f);
                ui::cap(v, app, "R", 1000.0f, 59.0f);
                for (const float y : {679.0f, 131.0f}) app.common.draw(v, "Roll_right", 848.0f, y);
            }
            draw_top_panel(app, eye);
        });
        if (show) {
            still.show();
            fight.draw_standing(350.0f, 239.0f, std::round(eye * 0.4f));
            return;
        }
        const uint32_t row = state ^ ui::Look::of([&] { ui::Look::all(chosen, side, strike, seal, feats.chosen_row()); });
        still.part(1, v.px(826.0f), v.py(626.0f), v.px(1142.0f), v.py(184.0f), row, [&] {
            behind();
            parts.draw(v, "Info_Panel", 984.0f, 405.0f);
            if (page == kSealPage) about_seal(app, v);
            else if (page == kFeatPage) feats.draw_about(app, v);
            else if (page) about_strike(app, v);
            else if (count) about(app, v);
        });
        const unsigned beat = page && page != kFeatPage ? 0u : frame / 4u;      /* the light of the frame: 15 steps a second are enough */
        const uint32_t place = ui::Look::of([&] { ui::Look::word(row); ui::Look::all(at, strike_at, seal_at, feats.place(), beat); });
        still.part(2, v.px(386.0f), v.py(700.0f), v.px(857.0f), v.py(110.0f), place, [&] {
            behind();
            parts.draw(v, "Info_Panel", 984.0f, 405.0f);
            ui::box(ui::kScreen, 640.0f, 59.0f, 1300.0f, kBand, 0xff000000u);
            paper.fill(v, "Roll_MAP", 640.0f, 405.0f, 382.0f, 548.0f);
            paper.fill(v, "Paper_left", 422.0f, 405.0f, 58.0f, 548.0f);
            paper.fill(v, "Paper_right", 858.0f, 405.0f, 58.0f, 548.0f);
            {
                const ui::Clip window(v, 440.0f, 149.5f, 840.0f, 660.5f);
                if (page == kSealPage) list_seals(v, app);
                else if (page == kFeatPage) feats.draw_list(app, v, parts, frame);
                else if (page) list_strikes(app, v);
                else tree(app, v);
            }
            parts.draw(v, parts.find("Roll_Shadow"), 640.0f, 405.0f, 1.0f, 514.0f / 474.0f);
            rolls(false);
            draw_top_panel(app, eye);
        });
        still.show();
        const ui::Clip free(ui::kScreen, 0.0f, kBand, v.px(451.0f) / u, 672.0f);
        if (page) fight.draw_standing(350.0f, 239.0f, std::round(eye * 0.4f));     /* the perks: the panel stands where he would (console photo 0651) */
        if (!page) {
            parts.draw(v, parts.find("Info_Panel"), 296.0f, 405.0f, -1.0f, 1.0f);
            learned(app, v);
        }
        paper.fill(v, "Paper_left", 422.0f, 405.0f, 58.0f, 548.0f);
        rolls(true);
    }

private:
    /* Ways, a plus, strikes (0x4a5e31b0): every arrow is icon_left turned. */
    float keys_width(const Strike &s) const {
        bool way = false, hit = false;
        for (unsigned i = 0; i < s.count; ++i) (s.keys[i] < 9u ? way : hit) = true;
        return 55.0f * static_cast<float>(s.count + (way && hit));
    }
    void draw_keys(const ui::View &v, const Strike &s, float left, float y, float alpha) const {
        float x = left + 27.5f;
        for (unsigned i = 0; i < s.count; ++i) {
            if (i && s.keys[i] >= 9u && s.keys[i - 1u] < 9u) { parts.draw(v, "icon_plus", x, y, 1.0f, alpha); x += 55.0f; }
            if (s.keys[i] < 9u) parts.draw(v, parts.find("icon_left"), x, y, 1.0f, 1.0f, alpha, static_cast<float>((s.keys[i] * 45u + 45u) % 360u) * 0.017453293f);
            else parts.draw(v, s.keys[i] == 14u ? "icon_kick" : "icon_punch", x, y, 1.0f, alpha);
            x += 55.0f;
        }
    }
    void list_seals(const ui::View &v, const App &app) const {
        constexpr float kSealStep = 340.0f;                 /* 512 * 0.65 and what is between; the order on the screen of the original is not read */
        for (unsigned i = 0; i < seals.size(); ++i) {
            const float away = (static_cast<float>(i) - seal_at) * kSealStep;
            if (std::fabs(away) > 440.0f) continue;
            parts.draw(v, sf2_tree_attribute_or(&app.items.tree, seals[i], "Image", ""), 640.0f, 405.0f - away, 1.0f, std::clamp(1.0f - std::fabs(away) / 400.0f, 0.2f, 1.0f));
        }
    }
    void about_seal(const App &app, const ui::View &v) const {
        constexpr float x = 984.0f, y = 405.0f;
        if (seal >= seals.size()) return;
        app.text.draw(v, app.word(sf2_tree_attribute_or(&app.items.tree, seals[seal], "Name", "")), x + 4.0f, y + 141.5f, 65.0f, ui::kDark, ui::kCentre, 244.0f);
        char words[512];
        const_cast<App &>(app).phrase(sf2_tree_attribute_or(&app.items.tree, seals[seal], "Text", ""), words, sizeof(words));
        ui::Paragraph p;
        p.set(app.text, words, 44.2f, 240.0f);
        p.draw(v, app.text, x + 4.0f, y - 10.0f, 44.2f, 44.0f, ui::kDark);
    }
    void list_strikes(const App &app, const ui::View &v) const {
        for (unsigned i = 0; i < strikes.size(); ++i) {
            const float away = (static_cast<float>(i) - strike_at) * kMoveStep, y = 405.0f - away;
            if (std::fabs(away) > 340.0f) continue;
            const Strike &s = strikes[i];
            const float fade = std::clamp(1.0f - 0.5f * std::fabs(away) / 272.0f, 0.5f, 1.0f);
            if (i == strike) ui::box(v, 640.0f, y, 398.0f, 118.0f, 0x30000000u);
            parts.draw(v, "perkback", 520.0f, y, 1.0f, fade);
            parts.draw(v, s.icon, 520.0f, y, 1.0f, fade);
            if (s.words) app.text.draw(v, app.word(s.words), 580.0f, y + 27.0f, 44.0f, ui::faded(ui::kBrown, fade), ui::kLeft, 240.0f);
            else draw_keys(v, s, 575.0f, y + 27.0f, fade);
            app.text.draw(v, app.word(s.name), 580.0f, y - 27.0f, 50.0f, ui::faded(ui::kDark, fade), ui::kLeft, 240.0f);
        }
    }
    void about_strike(const App &app, const ui::View &v) const {
        constexpr float x = 984.0f, y = 405.0f;
        if (strike >= strikes.size()) return;
        const Strike &s = strikes[strike];
        app.text.draw(v, app.word(s.name), x + 4.0f, y + 141.5f, 65.0f, ui::kDark, ui::kCentre, 244.0f);
        if (s.words) app.text.draw(v, app.word(s.words), x + 4.0f, y + 20.0f, 50.0f, ui::kBrown, ui::kCentre, 244.0f);
        else draw_keys(v, s, x + 4.0f - keys_width(s) * 0.5f, y + 20.0f, 1.0f);
        if (s.count) ui::button(v, app, app.word("profile_BtnShow"), x, y - 147.0f, DialogSpec::Button::kBeigeButton, false, 242.0f);
    }
    void icon(const App &app, const ui::View &v, const char *name, float x, float y, float alpha, uint32_t step) const {
        parts.draw(v, "perkback", x, y, 1.0f, alpha);
        parts.draw(v, picture(app, name), x, y, 1.0f, alpha);
        if (step && sf2_perk_description(&app.progress.tree, name, 1u)) {
            char level[8];
            std::snprintf(level, sizeof(level), "level%lu", static_cast<unsigned long>(std::min<uint32_t>(9u, step)));
            parts.draw(v, level, x + 30.5f, y - 30.5f, 1.0f, alpha);
        }
    }
    void learned(const App &app, const ui::View &v) const {
        const unsigned n = app.account.perk_count;
        if (!n) {
            ui::Paragraph p;
            p.set(app.text, app.word("ProfileNoPerks"), 52.0f, 230.0f);
            p.draw(v, app.text, 290.0f, 405.0f, 52.0f, 60.0f, ui::kDark);
        }
        const unsigned from = n > 8u ? (n - 7u) / 2u * 2u : 0u; /* four rows are seen: the last ones */
        for (unsigned i = from; i < n; ++i)
            icon(app, v, app.account.perks[i].name, 296.0f + ((i & 1u) ? 51.5f : -51.5f), 555.0f - 100.0f * static_cast<float>((i - from) / 2u), 1.0f, app.account.perks[i].level);
    }
    void tree(const App &app, const ui::View &v) const {
        const float blink = 0.75f + 0.25f * std::sin(static_cast<float>(frame) * 0.1f);      /* 127 .. 255 of PerkOpacity */
        for (unsigned i = 0; i < count; ++i) {
            const float away = (static_cast<float>(i) - at) * kStep, y = 405.0f - away;
            if (std::fabs(away) > 340.0f) continue;
            const Sf2PerkRow &r = rows[i];
            const float fade = std::clamp(1.0f - 0.5f * std::fabs(away) / 272.0f, 0.5f, 1.0f);
            /* One stands in the middle, two at +-95, more share the width of the roll. */
            const float gap = r.count > 2u ? 98.0f : 190.0f, scale = r.count > 2u ? 0.9f : 1.0f;
            if (i + 1u < count) ui::box(v, 640.0f, y - kStep * 0.5f, 5.0f, 40.0f, ui::faded(ui::kDark, fade * 0.7f));
            if (r.count == 2u) {
                ui::box(v, 640.0f, y, 94.0f, 5.0f, ui::faded(ui::kDark, fade * 0.7f));
                parts.draw(v, "perkcircle", 640.0f, y, 1.0f, fade);
            }
            for (unsigned o = 0; o < r.count; ++o) {
                const auto &option = r.options[o];
                const float x = 640.0f + (static_cast<float>(o) - static_cast<float>(r.count - 1u) * 0.5f) * gap;
                if (option.state == SF2_PERK_CLOSED) parts.draw(v, "icons_kick_blocked", x, y, scale, fade);
                else {
                    icon(app, v, option.name, x, y, fade * (option.state == SF2_PERK_OPEN ? blink : 1.0f), option.upgrade || option.state == SF2_PERK_LEARNED ? option.step : 0u);
                    if (option.state == SF2_PERK_PASSED) parts.draw(v, "icons_kick_off", x, y, scale, fade);
                }
                if (i == chosen && o == side) parts.draw(v, "icons_kick_glow", x, y, scale, blink);
            }
            char level[8];
            std::snprintf(level, sizeof(level), "%lu", static_cast<unsigned long>(r.level));
            app.numbers.draw(v, level, 472.0f, y, 44.0f, ui::faded(r.level <= app.account.level ? ui::kDark : ui::kBrown, fade));
        }
    }
    /* 0x4a5d32d4: the panel on the right tells about the chosen one. */
    void about(const App &app, const ui::View &v) const {
        constexpr float x = 984.0f, y = 405.0f;
        const auto &option = rows[chosen].options[side];
        if (option.state == SF2_PERK_CLOSED) {
            ui::Paragraph p;                                /* the level it opens at stands in its row */
            p.set(app.text, app.word("profileSelectSkill"), 52.0f, 240.0f);
            p.draw(v, app.text, x + 4.0f, y, 52.0f, 60.0f, ui::kDark);
            return;
        }
        app.text.draw(v, app.word(option.name), x + 4.0f, y + 141.5f, 65.0f, ui::kDark, ui::kCentre, 244.0f);
        if (const char *key = sf2_perk_description(&app.progress.tree, option.name, option.step)) {
            char words[512];
            const_cast<App &>(app).phrase(key, words, sizeof(words));
            constexpr float kTop = y + 102.0f, kBottom = y - 108.0f, kHeight = kTop - kBottom;
            float size = 44.0f, step = 42.0f;
            ui::Paragraph p;
            p.set(app.text, words, size, 244.0f);
            while (p.count > 1u && static_cast<float>(p.count) * step > kHeight && size > 26.0f) {
                size -= 2.0f;
                step = size * 0.92f;
                p.set(app.text, words, size, 244.0f);
            }
            const float block = static_cast<float>(p.count) * step;
            const float mid = kTop - block * 0.5f - (kHeight > block ? (kHeight - block) * 0.15f : 0.0f);
            p.draw(v, app.text, x + 4.0f, mid, size, step, ui::kDark);
        }
        if (option.state == SF2_PERK_OPEN) ui::button(v, app, app.word("profile_BtnImprove"), x, y - 147.0f, DialogSpec::Button::kBeigeButton, false, 242.0f);
        else if (option.state == SF2_PERK_LEARNED) app.text.draw(v, app.word("profile_LblImprove"), x, y - 147.0f, 65.0f, ui::kDark, ui::kCentre, 244.0f);
    }

};
