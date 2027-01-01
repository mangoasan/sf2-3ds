#pragma once
#include "sf2/ascension.h"
#include "windows.h"

/* The wheel of the Ascension: LotteryDialog, 0x4a385948 and around it (docs/ASCENSION_PLAN.md). Units of the 768 assets from the centre.
 *
 *   the scroll   Scroll_<type>.png, its pointer above the middle; the cells run along it, 200 wide and 20 apart (0x4a383c8c), 845 of them to be seen
 *   a cell       the picture 40 higher than the middle, scaled by its ViewType (0x4a38971c); a number of the size 72 under it (0x4a389a54), under a
 *                thing its enchantments (0x4a389374)
 *   a spin       4 to 7 whole turns and on to the drawn slot, 300 frames with the sound spin1; then the prize grows by 0.3 in 60 frames (<ScalePrize>)
 *
 * The prize belongs to the player before the wheel turns (the save is written then), so nothing is lost with the power. The way the turning slows
 * down is of the port [inference]: 0x4a16b7c8 was not read. The rubies are not sold here: without enough of them there is only the way out. */
class WheelScreen {
    ui::Atlas back, art;
    Sf2Lottery wheel{};
    Sf2LotteryPrize prize{};
    float at = 0.0f, from = 0.0f, to = 0.0f;                /* the cell under the pointer, in cells from the first */
    unsigned frame = 0;
    char fight[SF2_NAME] = "";
    static constexpr float kStep = 220.0f, kSee = 422.5f;
    static constexpr unsigned kSpin = 300, kScale = 60;

    void remember(App &app) const {
        char text[SF2_VALUE];
        std::snprintf(text, sizeof(text), "%lu", static_cast<unsigned long>(wheel.spins));
        sf2_account_set(&app.account, "PortLotterySpins", text);
    }
    static float scale_of(const char *view) {               /* 0x4a38971c */
        return !std::strcmp(view, "Weapon") ? 0.65f : !std::strcmp(view, "Ranged") ? 0.7f : !std::strcmp(view, "Magic") ? 0.8f :
            !std::strcmp(view, "Armor") || !std::strcmp(view, "Helm") ? 0.6f : !std::strcmp(view, "RealMoneyItem") ? 1.05f : 1.0f;
    }

    static float turn_of(const char *view) {                /* the same; degrees clockwise there */
        return (!std::strcmp(view, "Weapon") || !std::strcmp(view, "Ranged") ? -60.0f : !std::strcmp(view, "Consumable") ? -90.0f : 0.0f) * 3.14159265f / 180.0f;
    }

public:
    enum Stage : unsigned { kReady, kTurning, kWon } stage = kReady;
    static constexpr const char *kVariable = "PortLottery";

    uint32_t spins() const { return wheel.spins; }
    const char *of() const { return fight; }
    /* The thing the wheel has given, "" for none: _$SetItem of the quests. */
    char thing[SF2_NAME] = "";

    bool enter(App &app, const char *name) {
        const Sf2Tree &t = app.stages.tree;
        const uint32_t node = sf2_stage_fight(&t, name, nullptr);
        std::snprintf(fight, sizeof(fight), "%s", name);
        thing[0] = 0;
        prize = {};
        stage = kReady;
        frame = 0;
        at = 0.0f;
        app.account.seed ^= static_cast<uint32_t>(svcGetSystemTick());
        if (node == SF2_TREE_NONE || !sf2_lottery_open(&wheel, &t, &app.items.tree, &app.progress.tree, &app.account, node, 1u, &app.account.seed)) return false;
        const char *spun = sf2_account_variable(&app.account, "PortLotterySpins");
        wheel.spins = spun ? static_cast<uint32_t>(std::strtoul(spun, nullptr, 10)) : 0u;
        if (const char *won = sf2_account_variable(&app.account, "PortLotteryThing"); won) std::snprintf(thing, sizeof(thing), "%s", won);
        const char *type = sf2_tree_attribute_or(&t, wheel.node, "Type", "Bronze");
        return art.load(!std::strcmp(type, "Gold") ? "romfs:/ui/lottery_gold.sf2" : !std::strcmp(type, "Silver") ? "romfs:/ui/lottery_silver.sf2" : "romfs:/ui/lottery_bronze.sf2") &&
            back.load("romfs:/ui/profile_back.sf2", true);
    }
    void leave() { art.destroy(); back.destroy(); }
    /* The fight is behind him: the wheel will not open again. */
    static void forget(App &app) {
        for (const char *name : {kVariable, "PortLotterySpins", "PortLotteryThing"}) sf2_account_set(&app.account, name, "");
    }

    bool affordable(const App &app) const { return wheel.count && app.account.bonus >= sf2_lottery_price(wheel.spins); }

    /* true: the player wants to go. */
    bool update(App &app, const ui::Input &in) {
        ++frame;
        if (stage == kTurning) {
            const float t = static_cast<float>(frame) / static_cast<float>(kSpin), rest = 1.0f - std::min(t, 1.0f);
            at = from + (to - from) * (1.0f - rest * rest * rest);
            if (frame < kSpin) return false;
            at = static_cast<float>(prize.slot);
            stage = kWon;
            frame = 0;
            app.play(prize.kind == SF2_PRIZE_ITEM ? "armor" : "buy");
            return false;
        }
        if (in.back() && wheel.spins) return true;
        if (!in.yes()) return false;
        if (stage == kWon && frame < kScale) return false;
        const uint32_t before = wheel.count ? static_cast<uint32_t>(at) % wheel.count : 0u;
        app.account.seed ^= static_cast<uint32_t>(svcGetSystemTick());
        if (!sf2_lottery_spin(&wheel, &app.account, &app.account.seed, &prize)) return false;
        if (prize.kind == SF2_PRIZE_ITEM) {
            std::snprintf(thing, sizeof(thing), "%s", prize.name);
            sf2_account_set(&app.account, "PortLotteryThing", thing);
        }
        remember(app);
        app.store();
        from = static_cast<float>(before);
        to = static_cast<float>((4u + app.account.seed / 7u % 4u) * wheel.count + prize.slot);
        stage = kTurning;
        frame = 0;
        app.play("spin1");
        return false;
    }

    /* lottery_text with its two buttons (0x4a385948). */
    void farewell(const App &app, DialogSpec &d) const {
        d = DialogSpec{};
        d.type = DialogSpec::kMultiline;
        std::snprintf(d.title, sizeof(d.title), "%s", app.word("tutorial_ascention_intro_title"));
        std::snprintf(d.image, sizeof(d.image), "character_puppeteer");
        std::snprintf(d.lines[0], sizeof(d.lines[0]), "%s", app.word("lottery_text"));
        d.count = 1;
        d.buttons[SF2_BUTTON_LEFT].there = d.buttons[SF2_BUTTON_RIGHT].there = true;
        std::snprintf(d.buttons[SF2_BUTTON_LEFT].text, sizeof(d.buttons[0].text), "%s", app.word("dlgLotteryContinue"));
        std::snprintf(d.buttons[SF2_BUTTON_RIGHT].text, sizeof(d.buttons[0].text), "%s", app.word("dlgLotteryClose"));
    }

    void cell(const App &app, const ui::View &v, uint32_t slot, float x, float grown) const {
        const Sf2Tree &t = app.stages.tree;
        const char *view = sf2_tree_attribute_or(&t, wheel.slots[slot], "ViewType", "");
        const float size = scale_of(view) * grown;
        const uint32_t item = sf2_tree_child(&t, wheel.slots[slot], "Item");
        art.draw(v, art.find(sf2_tree_attribute_or(&t, wheel.slots[slot], "Image", "")), x, 13.0f + 40.0f * grown, size, size, 1.0f, turn_of(view));
        if (item == SF2_TREE_NONE) {
            char number[24];
            std::snprintf(number, sizeof(number), "%lld", static_cast<long long>(sf2_tree_child(&app.stages.tree, wheel.slots[slot], "Money") != SF2_TREE_NONE ? app.coins(wheel.amounts[slot]) : wheel.amounts[slot]));
            app.numbers.draw(v, number, x, 13.0f - 67.0f * grown, 72.0f * grown, ui::kDark, ui::kCentre, 190.0f);
        } else {
            ui::Paragraph name;
            name.set(app.text, app.word(sf2_tree_attribute_or(&t, item, "Name", "")), 44.0f, 200.0f);
            name.draw(v, app.text, x, 13.0f - 95.0f, 44.0f, 40.0f, ui::kDark);
        }
    }
    void draw(const App &app, float eye) const {
        const ui::View v = ui::deep(ui::kMiddle, eye, -0.3f);
        back.draw(ui::deep(ui::kScreen, eye, 1.0f), "full", 640.0f, 384.0f, ui::cover(eye));
        app.title.draw(v, app.word("Ascension_TITLE"), 0.0f, 318.0f, 95.0f, ui::kSand);
        art.draw(v, "scroll", 0.0f, 13.0f);
        if (wheel.count) {
            const ui::Clip window(v, -kSee, -384.0f, kSee, 384.0f);
            const float base = std::floor(at), part = at - base;
            for (int i = -2; i <= 3; ++i) {
                const float x = (static_cast<float>(i) - part) * kStep;
                if (std::fabs(x) > kSee + 100.0f) continue;
                const int n = static_cast<int>(wheel.count), slot = ((static_cast<int>(base) + i) % n + n) % n;
                const float grown = stage == kWon && !i ? 1.0f + 0.3f * std::sin(std::min(1.0f, static_cast<float>(frame) / kScale) * 3.14159265f) : 1.0f;
                cell(app, v, static_cast<uint32_t>(slot), x, grown);
            }
        }
        art.draw(v, "shadow", 0.0f, 16.0f);
        art.draw(v, "pointer", 0.0f, 163.0f);
        char text[96];
        std::snprintf(text, sizeof(text), "\xee\x80\x81 %lld", static_cast<long long>(app.account.bonus));
        app.text.draw(v, text, 0.0f, -330.0f, 62.0f, ui::kBeige);
        if (stage == kTurning) return;
        const int32_t price = sf2_lottery_price(wheel.spins);
        if (price) {                                        /* dlgSpinMoreButton: {image0} {1} */
            char more[64];
            std::snprintf(more, sizeof(more), "%s", app.word("dlgSpinMoreButton"));
            if (char *hole = std::strchr(more, '{')) *hole = 0;
            std::snprintf(text, sizeof(text), "%s\xee\x80\x81 %ld", more, static_cast<long>(price));
        } else std::snprintf(text, sizeof(text), "%s", app.word("dlgSpinFirstButton"));
        const bool can = affordable(app);
        ui::button_cap(v, app, text, "A", wheel.spins ? 190.0f : 0.0f, -245.0f, DialogSpec::Button::kGreenButton, false, 420.0f, can ? 1.0f : 0.4f);
        if (wheel.spins) ui::button_cap(v, app, app.word("dlgLotteryClose"), "B", -230.0f, -245.0f, DialogSpec::Button::kRedButton, false, 320.0f);
    }
};

/* DialogCheckTickets (0x4a2b7540 -> 0x4a32cca8): FIGHT with its price in tickets, or the pack of tickets for rubies when he has too few (Pack_Tickets of
 * list.xml: 10 for 80), and the way out. The text is that of 0x4a32b808: FULL_DESCRIPTION_ of the rule that is drawn for the fight, then how many he has.
 * Under it dlg_label_total with his tickets; the price stands on the button. */
struct TicketWindow {
    static constexpr int32_t kPack = 10, kPrice = 80;
    static uint32_t fight(const App &app) {
        const char *name = sf2_account_variable(&app.account, "CurrentAscensionFight");
        return name ? sf2_stage_fight(&app.stages.tree, name, nullptr) : SF2_TREE_NONE;
    }
    static bool enough(const App &app) { return sf2_currency(&app.account, SF2_TICKET) >= sf2_ascension_cost(&app.stages.tree, fight(app)); }
    static bool buys(const App &app) { return !enough(app) && app.account.bonus >= kPrice; }
    static void describe(App &app, const Sf2Tree &t, uint32_t node, DialogSpec &d) {
        d = DialogSpec{};
        d.type = DialogSpec::kMultiline;
        app.phrase(sf2_tree_attribute_or(&t, node, "Title", ""), d.title, sizeof(d.title));
        std::snprintf(d.image, sizeof(d.image), "%s", sf2_tree_attribute_or(&t, node, "Image", ""));
        const char *const name = sf2_account_variable(&app.account, "CurrentAscensionFight");
        uint32_t battle = SF2_TREE_NONE;
        const uint32_t row = name ? sf2_stage_fight(&app.stages.tree, name, &battle) : SF2_TREE_NONE;
        const char *const rule = row == SF2_TREE_NONE ? "" : sf2_stage_description_mode(&app.stages.tree, battle, row, app.quests.rule_seed, static_cast<uint32_t>(sf2_quests_eclipse(&app.account)));
        /* Without enough tickets there is no fight yet: the way to them stands in its place, and the rule comes with the tickets. */
        if (*rule && enough(app)) {
            char key[96];
            std::snprintf(key, sizeof(key), "FULL_DESCRIPTION_%s", rule);
            std::snprintf(d.lines[d.count++], sizeof(d.lines[0]), "%s", app.word(key));
        }
        std::snprintf(d.lines[d.count++], sizeof(d.lines[0]), "%s \xee\x80\x88 %lld", app.word("dlg_label_total"), static_cast<long long>(sf2_currency(&app.account, SF2_TICKET)));
        auto &yes = d.buttons[SF2_BUTTON_RIGHT], &no = d.buttons[SF2_BUTTON_LEFT];
        no.there = true;
        no.colour = DialogSpec::Button::kRedButton;
        std::snprintf(no.text, sizeof(no.text), "%s", app.word("dlgStoryBtnLeave"));
        if (enough(app)) {
            yes.there = true;
            std::snprintf(yes.text, sizeof(yes.text), "%s \xee\x80\x88 %ld", app.word("startFight"), static_cast<long>(sf2_ascension_cost(&app.stages.tree, fight(app))));
            return;
        }
        std::snprintf(d.lines[d.count++], sizeof(d.lines[0]), "%s", app.word("AscDuelTickets"));
        if (!buys(app)) return;
        yes.there = true;
        yes.colour = DialogSpec::Button::kGreenButton;
        std::snprintf(yes.text, sizeof(yes.text), "\xee\x80\x88 %ld = \xee\x80\x81 %ld", static_cast<long>(kPack), static_cast<long>(kPrice));
    }
};

/* The set of things: the window SetUi of ShowSetTutorial. Its words and pictures are of <ItemSet>; the five pictures stand in a row here [port], those
 * he does not have yet are pale. A closes it. */
class SetWindow {
    ui::Paper paper;
    ui::Atlas art;
    uint32_t set = SF2_TREE_NONE;

public:
    bool open = false;
    bool show(const App &app, const char *thing) {
        const Sf2Tree &t = app.items.tree;
        const uint32_t sets = sf2_tree_child(&t, 0u, "ItemSets");
        set = SF2_TREE_NONE;
        for (uint32_t s = sets == SF2_TREE_NONE ? sets : sf2_tree_child(&t, sets, "ItemSet"); s != SF2_TREE_NONE && set == SF2_TREE_NONE; s = sf2_tree_next(&t, s, "ItemSet"))
            if (sf2_tree_find(&t, s, "Item", "Name", thing) != SF2_TREE_NONE) set = s;
        if (set == SF2_TREE_NONE) return false;
        if (!paper.load() || !art.load("romfs:/ui/item_set.sf2")) { GameFiles::forgive(); close(); return false; }
        return open = true;
    }
    void close() { open = false; art.destroy(); paper.destroy(); }
    void draw(const App &app, float eye) const {
        const Sf2Tree &t = app.items.tree;
        const ui::View v = ui::deep(ui::kMiddle, eye, -0.5f);
        const auto word = [&](const char *key) { return app.word(sf2_tree_attribute_or(&t, set, key, "")); };
        ui::shade(0x7f000000u);
        paper.fill(v, "Background_Center", 0.0f, 0.0f, 1102.0f, 768.0f);
        if (const auto *p = paper.find("Background_left")) paper.draw(v, p, -550.0f - p->canvas_w * 0.5f, 0.0f);
        if (const auto *p = paper.find("Background_right")) paper.draw(v, p, 550.0f + p->canvas_w * 0.5f, 0.0f);
        app.title.draw(v, word("Title"), 0.0f, 285.0f, 95.0f, ui::kBrown, ui::kCentre, 1000.0f);
        unsigned i = 0;
        for (uint32_t n = sf2_tree_child(&t, set, "Item"); n != SF2_TREE_NONE && i < 5u; n = sf2_tree_next(&t, n, "Item"), ++i) {
            const char *name = sf2_tree_attribute_or(&t, n, "Name", "");
            bool mine = false;
            for (uint32_t k = 0; k < app.account.item_count; ++k) mine |= app.account.items[k].count > 0 && !std::strcmp(app.account.items[k].name, name);
            const float x = (static_cast<float>(i) - 2.0f) * 212.0f;
            art.draw(v, name, x, 130.0f, 1.0f, mine ? 1.0f : 0.35f);
            app.text.draw(v, app.word(name), x, 25.0f, 44.0f, ui::faded(ui::kDark, mine ? 1.0f : 0.5f), ui::kCentre, 206.0f);
        }
        char text[400];
        const char *w = word("Text");                       /* {image0}: the perk */
        size_t n = 0;
        while (*w && n + 5u < sizeof(text)) {
            if (!std::strncmp(w, "{image0}", 8)) { std::memcpy(text + n, "\xee\x80\x89", 3); n += 3; w += 8; }
            else text[n++] = *w++;
        }
        text[n] = 0;
        ui::Paragraph p;
        p.set(app.text, text, 50.0f, 1040.0f);
        p.draw(v, app.text, 0.0f, -60.0f, 50.0f, 42.0f, ui::kDark);
        p.set(app.text, word("Brief"), 50.0f, 1040.0f);
        p.draw(v, app.text, 0.0f, -175.0f, 50.0f, 42.0f, ui::kDark);
        ui::button_cap(v, app, app.word("dlgStoryBtnOk"), "A", 0.0f, -300.0f, DialogSpec::Button::kBeigeButton, false);
    }
};
