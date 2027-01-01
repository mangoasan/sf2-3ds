#pragma once

/* The game itself: the screens, what the quests ask for, the tutorial. Included by main.cpp. */
namespace {

/* The lessons before act 1 are code in the original, not quests (0x4a52425c, 0x4a529158; docs/QUESTS.md, 7). The steps keep the
 * words the save of the original has. */
struct Tutorial {
    enum Step : uint32_t { kBegin, kMove, kBag, kTalk, kDisciple, kToShop, kBuy, kBought, kToMap, kFirst, kLynx, kEnd };
    Step step = kEnd;
    unsigned counter = 0, strikes = 0;
    bool told = false;

    static const char *saved(Step s) {
        static const char *const names[] = {"MOVE", "MOVE", "ATTACK", "FIGHT", "FIGHT", "SHOP", "SHOP", "MAP", "MAP", "MAP", "MAP", "END"};
        return names[s];
    }
    void read(const char *word) {
        step = !std::strcmp(word, "MOVE") || !std::strcmp(word, "ATTACK") ? kBegin : !std::strcmp(word, "FIGHT") ? kTalk :
            !std::strcmp(word, "SHOP") ? kToShop : !std::strcmp(word, "MAP") ? kToMap : kEnd;
        counter = strikes = 0;
        told = false;
    }
    void go(App &app, Step to) {
        step = to;
        counter = strikes = 0;
        told = false;
        std::snprintf(app.account.tutorial, sizeof(app.account.tutorial), "%s", saved(to));
        app.dirty = true;
    }
    bool active() const { return step != kEnd; }
};

/* Any button of the console, and a touch. */
constexpr u32 kAnyButton = KEY_A | KEY_B | KEY_X | KEY_Y | KEY_L | KEY_R | KEY_START | KEY_SELECT | KEY_DUP | KEY_DDOWN | KEY_DLEFT | KEY_DRIGHT | KEY_TOUCH;
inline float ms_since(uint64_t tick) { return static_cast<float>(static_cast<double>(svcGetSystemTick() - tick) / CPU_TICKS_PER_MSEC); }

class Game {
public:
    App &app;
    FightScreen &fight;
    MapScreen map;
    ShopScreen shop;
    ProfileScreen profile;
    VersusScreen versus;
    DialogView dialog;
    MenuRoll roll;
    SettingsView settings;
    PauseView pause;
    WheelScreen wheel;
    CreditsScreen credits;
    bool crediting = false;                                 /* ShowCredits of a quest: they go by, or are about to */
    SetWindow set_window;
    SenseiLine sensei;
    ActView act;
    FilmPlayer film;
    FeatPopup popup;                                        /* achievements.h */
    ui::Atlas logo, title, dojo_buttons;
    ui::Paper roll_paper;
    Tutorial tutorial;
    uint32_t scene_changes = 0, fights = 0, frame = 0, logo_frames = 0;
    bool failed = false;

private:
    static constexpr unsigned kEndWait = 60;                /* of the results before a button counts */
    static constexpr unsigned kSongFade = 8, kSongWait = 7; /* 0.12-0.13 s on SHADOW FIGHT 2 (6-original-fight-start.mov) */
    static constexpr float kShortest = 250.0f;              /* ms: a picture between two scenes that goes sooner would only flicker */
    ui::Atlas between;                                      /* SHADOW FIGHT 2 on its background, the picture of every change of the scene (0x4a520304) */
    bool falling = false, loading = false;                  /* a change is asked for; its picture is on the screen */
    bool fight_song_ready = false;                          /* the battle song was started on the SHADOW FIGHT 2 screen */
    unsigned loading_frames = 0;
    uint64_t loading_since = 0;
    bool own_dialog = false;                                /* of the tutorial, not of a quest */
    bool shop_dialog = false;                               /* of a purchase */
    bool wheel_dialog = false;                              /* the way out of the wheel */
    bool dojo_restart = false;
    char story_film[24] = "";                               /* ShowVideo of a quest; "": the film of the start */
    Scene behind_film = Scene::Map;                         /* where it goes on */

    void say(const char *title_key, const char *image, const char *const lines[], unsigned count, const char *button, DialogSpec::Button::Colour colour = DialogSpec::Button::kBeigeButton) {
        DialogSpec d;
        std::snprintf(d.title, sizeof(d.title), "%s", app.word(title_key));
        std::snprintf(d.image, sizeof(d.image), "%s", image);
        for (unsigned i = 0; i < count; ++i) {
            std::snprintf(d.lines[i], sizeof(d.lines[0]), "%s", app.word(lines[i]));
            std::snprintf(d.more[i], sizeof(d.more[0]), "%s", app.word("dlgStoryBtnMore"));
        }
        d.count = count;
        d.buttons[SF2_BUTTON_RIGHT].there = true;
        d.buttons[SF2_BUTTON_RIGHT].colour = colour;
        std::snprintf(d.buttons[SF2_BUTTON_RIGHT].text, sizeof(d.buttons[0].text), "%s", app.word(button));
        own_dialog = dialog.show(app, d);
    }

    bool window() const { return dialog.open || settings.open || pause.open || act.open || set_window.open; }
    bool quiet() const { return window() || roll.open || falling || loading; }

    const char *fight_music(const char *name) const {
        uint32_t battle = SF2_TREE_NONE;
        const uint32_t node = sf2_stage_fight(&app.stages.tree, name, &battle);
        const char *m = node == SF2_TREE_NONE ? nullptr : sf2_tree_attribute(&app.stages.tree, node, "Music");
        if ((!m || !*m) && battle != SF2_TREE_NONE) m = sf2_tree_attribute(&app.stages.tree, battle, "Music");
        return m && *m ? m : "menu";
    }

    /* ---- changes of the scene */
public:
    void change(Scene to) {
        app.wanted = to;
        if (falling) return;
        falling = true;
        roll.close();
        if (!dialog.open) dialog.close();                   /* a held roll does not go along to another screen */
        if (to == Scene::Versus) { app.fade_song("", kSongFade); fight_song_ready = false; }
        if (app.scene == Scene::Fight && to != Scene::Fight) app.fade_song("menu", 20u);       /* 0x4a4143f0: from its beginning */
    }
    /* The player wants another screen: ChangeTab tells the quests first, and they may keep it. */
    void ask_change(Scene to) {
        if (to == app.scene) return;
        if (sf2_quests_change(&app.quests, scene_name(app.scene), scene_name(to))) change(to);
        roll.close();
    }

private:
    void leave(Scene s) {
        roll_paper.destroy();
        switch (s) {
        case Scene::Logo: logo.destroy(); title.destroy(); break;
        case Scene::Film: film.stop(); break;
        case Scene::Map: map.leave(); break;
        case Scene::Shop: shop.leave(); fight.close(app); break;
        case Scene::Profile: profile.leave(); fight.close(app); break;
        case Scene::Versus: versus.leave(); break;
        case Scene::Dojo: dojo_buttons.destroy(); fight.close(app); break;
        case Scene::Wheel: wheel.leave(); break;
        case Scene::Credits: credits.leave(); break;
        case Scene::Fight: versus.leave(); popup.end(app, fight, false); popup.close(); fight.close(app); break;
        default: break;
        }
        if (pause.open) pause.close();
        if (settings.open) settings.close();
        if (set_window.open) set_window.close();
        roll.reset();
    }

    /* The file of a fight of stages.xml: battle/<zone>_<battle>_<number>.sf2. */
    static void battle_file(const char *name, char out[SF2_NAME]) {
        std::snprintf(out, SF2_NAME, "%s", name);
        for (char *c = out; *c; ++c) if (*c == '|') *c = '_';
    }

    /* SessionSettings of the original: Disciple is who stands in the dojo, the punching bag or the disciple (0x4a287558, 0x4a2905a0);
     * ShowDojoDisciple lets the player change them (0x4a290614). Not during the lessons. */
    bool set(const char *name) const { const char *v = sf2_account_variable(&app.account, name); return v && !std::strcmp(v, "1"); }
    bool may_change() const { return !tutorial.active() && set("ShowDojoDisciple"); }
    bool disciple() const { return may_change() && set("Disciple"); }

    bool enter(Scene s) {
        ui::frame_sync();
        bool ok = true;
        if ((s == Scene::Shop || s == Scene::Profile) && std::exchange(break_next, false)) { GameFiles::fail("the check", "asked for it"); return false; }
        if (!tutorial.active()) sensei.destroy();
        else if (!sensei.load()) return false;
        switch (s) {
        case Scene::Logo:
            ok = logo.load("romfs:/ui/logo.sf2");
            logo_frames = 0;
            break;
        case Scene::Film:
            app.play_song("");
            ok = film.start(*story_film ? story_film : "intro", app.music, app.account.music && app.sound.kind() == SoundOutput::kDsp);
            break;
        case Scene::Dojo:
            fight.arena.brain = false;
            ok = fight.open(app, disciple() ? "dojo" : "bag") && dojo_buttons.load("romfs:/ui/dojo.sf2", true);
            break;
        case Scene::Map: ok = map.enter(app); app.play_song("menu"); break;
        case Scene::Shop: ok = shop.enter(app); app.play_song("menu"); break;
        case Scene::Profile: ok = profile.enter(app); app.play_song("menu"); break;
        case Scene::Fight: {
            char file[SF2_NAME];
            battle_file(app.fight, file);
            fight.arena.brain = true;
            std::memcpy(fight.drawn, shown, sizeof(shown));
            std::memset(shown, 0, sizeof(shown));
            fight.waits = false;
            fight.shows_next = std::exchange(row_before_each, false);
            drops_drawn = false;
            ok = fight.open(app, file);
            if (ok) popup.begin(app, fight);
            ++fights;
            break;
        }
        case Scene::Wheel: ok = wheel.enter(app, wheel_fight()); app.play_song("menu"); break;
        case Scene::Credits: ok = credits.enter(app); app.fade_song("fight5_ninja_in_the_night", 60u); break;       /* 0x4a319774 */
        case Scene::Versus:
            ok = versus.enter(app, app.fight, fight.folder_of(app.fight));
            std::memset(shown, 0, sizeof(shown));
            if (ok) { std::memcpy(shown, versus.drawn, sizeof(shown)); shown[0] = versus.variant; }
            row_before_each = ok && versus.every;
            if (ok) app.play_song(versus.tune);             /* with the row of the opponents; it goes on through the whole fight */
            break;
        default: break;
        }
        if (ok && (s == Scene::Dojo || s == Scene::Shop || s == Scene::Profile)) ok = roll_paper.load();
        return ok;
    }

    void apply_change() {
        const Scene from = app.scene, to = app.wanted;
        leave(from);
        app.scene = to;
        app.wanted = Scene::None;
        ++scene_changes;
        /* The original sends the disciple after a purchase for real money (SetDojoDiscipleFlag). Here he comes with the second act. */
        if (to == Scene::Map && std::strcmp(app.account.zone, "ZONE_1") && !sf2_account_variable(&app.account, "DiscipleFlag")) sf2_account_set(&app.account, "DiscipleFlag", "1");
        if (!enter(to)) {
            if (to == Scene::Wheel) {                       /* no room for its pictures: the story goes on without it */
                GameFiles::note("the wheel", *GameFiles::reason ? GameFiles::reason : "it does not open");
                GameFiles::forgive();
                leave(to);
                end_wheel();
                app.scene = Scene::None;
                return;
            }
            if (to == Scene::Film && *story_film) {         /* no room or no file: the story goes on without it */
                GameFiles::note(story_film, *GameFiles::reason ? GameFiles::reason : "the film does not start");
                GameFiles::forgive();
                leave(to);
                app.scene = Scene::None;
                change(behind_film);
                return;
            }
            if (to == Scene::Versus) { leave(to); app.wanted = Scene::Fight; }      /* a Survival has no such screen */
            else if (to == Scene::Fight && !failed) {            /* a fight whose files are not made yet: back to the map, and say so */
                leave(to);
                app.scene = Scene::Map;
                if (!enter(Scene::Map)) failed = true;
                unavailable = true;
                GameFiles::note(app.fight, *GameFiles::reason ? GameFiles::reason : "the fight does not open");
                if (tutorial.step == Tutorial::kLynx) tutorial.go(app, Tutorial::kFirst);
                GameFiles::forgive();
            } else if ((to == Scene::Shop || to == Scene::Profile) && !failed && !tutorial.active()) {      /* no room for its pictures: the map, with the reason */
                char why[200];
                std::snprintf(why, sizeof(why), "%s, %s", GameFiles::missing, GameFiles::reason);
                leave(to);
                app.scene = Scene::Map;
                give_up(to == Scene::Shop ? "shop" : "profile", why);
                app.wanted = Scene::None;
                falling = false;
                if (!enter(Scene::Map)) failed = true;
            } else failed = true;
        }
        /* An asked scene is here: the quest goes on. */
        if (app.quests.ask == SF2_ASK_SCENE || app.quests.ask == SF2_ASK_SHOP) sf2_quests_answer(&app.quests, 0);
        if (crediting && app.scene != Scene::Credits) {
            crediting = false;
            if (app.quests.ask == SF2_ASK_CREDITS) sf2_quests_answer(&app.quests, 0);
        }
        if (*story_film && app.scene != Scene::Film) {
            *story_film = 0;
            if (app.quests.ask == SF2_ASK_VIDEO) sf2_quests_answer(&app.quests, 0);
        }
        if (app.dirty) app.store();
    }
    bool unavailable = false, break_next = false;
    /* Something of the game has broken: a line in the log, the map, and a window that says why (update), instead of a game that stands. */
    char stopped[200] = "";
    void give_up(const char *where, const char *why) {
        GameFiles::note(where, why);
        std::snprintf(stopped, sizeof(stopped), "%s: %s", where, why);
        for (char *c = stopped; *c; ++c) if (*c == '\n') *c = ' ';
        GameFiles::forgive();
        unavailable = true;
        change(Scene::Map);
    }
    uint32_t shown[VersusScreen::kMost]{};
    static_assert(VersusScreen::kMost == FightScreen::kOpponents);
    bool row_before_each = false;

    /* 0x4a709568: what the fight that is over drops, drawn once: a page of its results shows it, finish_fight gives it. The shadow energy only
     * behind <ShowForge> of the quests (0x4a27822c gives it, 0x4a367ab8 shows it when 0x4a285a30 says so); that quest sets _ForgeEnabled too. */
    bool drops_drawn = false;
    void draw_drops() {
        if (std::exchange(drops_drawn, true) || asked) return;
        auto &drops = fight.arena.drops;
        const uint32_t node = sf2_stage_fight(&app.stages.tree, app.fight, nullptr);
        if (node == SF2_TREE_NONE) return;
        const int eclipse = sf2_quests_eclipse(&app.account);
        const uint32_t number = fight.reward_number(fight.won());
        uint32_t luck = static_cast<uint32_t>(svcGetSystemTick()) ^ app.account.seed;
        sf2_forge_drops(&app.stages.tree, &app.progress.tree, node, number, app.account.level, eclipse, &luck, drops.energy);
        if (!sf2_forge_open(&app.account)) for (unsigned m = 0; m < SF2_FORGE_MATERIALS; ++m) drops.energy[m] = 0;
        drops.resisted = sf2_resistance(&app.account, SF2_RESISTANCE);
        drops.resists = std::min<int32_t>(SF2_RESISTANCE_MOST, drops.resisted + sf2_resistance_reward(&app.stages.tree, node, number));
        const Sf2Tree &t = app.stages.tree;
        const uint32_t all = sf2_tree_child(&t, node, "Rewards");
        uint32_t r = all == SF2_TREE_NONE ? all : sf2_tree_child(&t, all, "Reward");
        for (uint32_t i = number, next; r != SF2_TREE_NONE && i && (next = sf2_tree_next(&t, r, "Reward")) != SF2_TREE_NONE; --i) r = next;
        for (const uint32_t from : {r, r == SF2_TREE_NONE ? r : sf2_tree_child(&t, r, eclipse ? "EclipseModeReward" : "NormalModeReward")})
            for (uint32_t i = from == SF2_TREE_NONE ? from : sf2_tree_child(&t, from, "Item"); i != SF2_TREE_NONE; i = sf2_tree_next(&t, i, "Item")) {
                const uint32_t row = sf2_tree_integer(&t, i, "Drop", 0) ? sf2_item_row(&app.items.tree, sf2_tree_attribute_or(&t, i, "Name", "")) : SF2_TREE_NONE;
                if (row == SF2_TREE_NONE || drops.image[0]) continue;       /* the first one (0x4a3684e4) */
                const char *image = sf2_tree_attribute_or(&app.items.tree, row, "Image", ""), *type = sf2_tree_attribute_or(&app.items.tree, row, "Type", "");
                char path[64];
                std::snprintf(path, sizeof(path), "romfs:/ui/shop_items_%u_%s.sf2", special::act_of(t, app.fight), type);
                if (!GameFiles::there(path) || !fight.dropped.load(path) || !fight.dropped.find(image)) { GameFiles::forgive(); fight.dropped.destroy(); continue; }
                std::snprintf(drops.image, sizeof(drops.image), "%s", image);
                drops.sheet = &fight.dropped;
            }
    }

    /* ---- the end of a fight: 0x4a6c48e0 */
    bool asked = false;                                     /* by a check: the story does not see this fight */
    void finish_fight(const char *result) {
        popup.end(app, fight, !asked);                      /* a fight of a check leaves nothing */
        if (asked) { asked = false; change(Scene::Map); return; }
        char name[SF2_NAME];
        std::snprintf(name, sizeof(name), "%s", app.fight);
        uint32_t level_up = 0;
        const bool won = !std::strcmp(result, "Win"), gave_up = !std::strcmp(result, "Surrender");
        const uint32_t node = sf2_stage_fight(&app.stages.tree, name, nullptr);
        if (!gave_up && node != SF2_TREE_NONE) {
            Sf2AccountFight *row = sf2_account_fight(&app.account, name, 1);
            if (row) {
                won ? ++row->wins : ++row->losses;
                row->level = app.account.level;
                if (won) row->time = static_cast<int64_t>(osGetTime() / 1000u);
            }
            Sf2StageReward reward;
            const int eclipse = sf2_quests_eclipse(&app.account);     /* ToggleEclipseMode: the <EclipseModeReward> counts (0x4a27e7c4) */
            (void)sf2_stage_reward_mode(&app.stages.tree, node, fight.reward_number(won), app.account.level, eclipse, &reward);
            /* The money of the prize with its bonuses is what the results showed. */
            int64_t prize = 0;
            for (uint32_t i = 0; i < SF2_RESULT_TOTAL; ++i) prize += fight.arena.prize.gold[i];
            app.account.money += prize;
            const int32_t rubies = fight.rubies(app, won);   /* the Bonus of 1.9.38, in Special Edition the rubies of 3.0.9: once, here */
            app.account.bonus += rubies;
            (void)sf2_stage_give_items_mode(&app.stages.tree, &app.items.tree, &app.account, node, fight.reward_number(won), eclipse);
            draw_drops();                                   /* a check closes the results before that */
            for (unsigned m = 0; m < SF2_FORGE_MATERIALS; ++m) if (fight.arena.drops.energy[m] > 0) sf2_forge_add(&app.account, m, fight.arena.drops.energy[m]);
            sf2_currency_add(&app.account, SF2_TICKET, fight.arena.drops.energy[SF2_DROP_TICKET]);
            sf2_resistance_add(&app.account, SF2_RESISTANCE, sf2_resistance_reward(&app.stages.tree, node, fight.reward_number(won)));
            level_up = sf2_account_experience(&app.account, &app.progress.tree, reward.experience);
        }
        if (tutorial.step == Tutorial::kDisciple) {
            if (won) tutorial.go(app, Tutorial::kToShop);
            change(Scene::Dojo);
            app.store();
            return;
        }
        if (tutorial.step == Tutorial::kLynx) tutorial.go(app, Tutorial::kEnd);      /* docs/QUESTS.md, open question 2 */
        app.quests.set_item[0] = 0;
        end_run(name, won);
        if (Sf2Lottery l; won && node != SF2_TREE_NONE && sf2_lottery_open(&l, &app.stages.tree, &app.items.tree, &app.progress.tree, &app.account, node, fight.reward_number(won), &app.account.seed)) {
            WheelScreen::forget(app);                       /* the wheel first, then the quests: with the power off it opens again from the map */
            sf2_account_set(&app.account, WheelScreen::kVariable, name);
            app.store();
            change(Scene::Wheel);
            return;
        }
        sf2_quests_fight_end(&app.quests, name, result, level_up);
        app.store();
        change(Scene::Map);
    }
    /* ---- the Ascension (sf2/ascension.h) */
    static constexpr const char *kRun = "PortAscensionFight";       /* the fight that has begun: closed in the middle, it is lost (0x4a2735a4) */
    void end_run(const char *name, bool won) {
        if (const char *begun = sf2_account_variable(&app.account, kRun); begun && *begun) sf2_account_set(&app.account, kRun, "");
        if (!sf2_ascension_end(&app.stages.tree, &app.account, name, won)) return;
        std::snprintf(app.quests.fight, sizeof(app.quests.fight), "%s", name);
        (void)sf2_quests_event(&app.quests, "AscensionReset");
    }
    const char *wheel_fight() const { const char *v = sf2_account_variable(&app.account, WheelScreen::kVariable); return v ? v : ""; }
    void end_wheel() {
        char name[SF2_NAME];
        std::snprintf(name, sizeof(name), "%s", wheel_fight());
        std::snprintf(app.quests.set_item, sizeof(app.quests.set_item), "%s", wheel.thing);
        WheelScreen::forget(app);
        if (*name) sf2_quests_fight_end(&app.quests, name, "Win", 0u);
        app.store();
        change(Scene::Map);
    }
    /* 0x4a62e38c: the perk of a set begins or stops to work with what he wears; the quests say so once (SuperEnchantmentActivation). */
    void watch_set() {
        const char *said = sf2_account_variable(&app.account, "SuperEnchantmentActive");
        const bool works = sf2_item_set_works(&app.items.tree, &app.account, nullptr, "PERK_MONK_SET_WHIRL") != 0;
        if (works == (said && !std::strcmp(said, "1")) || sf2_quests_busy(&app.quests)) return;
        (void)sf2_quests_event(&app.quests, works ? "ActivatePerk" : "DeactivatePerk");
    }

    void start_fight(const char *name) {
        std::snprintf(app.fight, sizeof(app.fight), "%s", name);
        app.quests.pending_fight[0] = 0;
        uint32_t battle = SF2_TREE_NONE;
        if (sf2_stage_fight(&app.stages.tree, name, &battle) != SF2_TREE_NONE && !std::strcmp(sf2_tree_attribute_or(&app.stages.tree, battle, "Type", ""), "ASCENSION")) {
            sf2_account_set(&app.account, kRun, name);
            app.store();
        }
        change(Scene::Versus);
    }

    /* ---- the lessons */
    void teach(const bool moved, const uint32_t strikes) {
        static const char *const begin[] = {"tutorial_begin_1", "tutorial_begin_2"}, *const talk[] = {"tutorial_training_fight"}, *const knives[] = {"tutorial_buy_knives"},
            *const lynx[] = {"tutorial_boss_hello", "tutorial_boss_hello2"};
        if (quiet()) return;
        switch (tutorial.step) {
        case Tutorial::kBegin:
            if (app.scene != Scene::Dojo) return;
            if (!tutorial.told) { say("characterSensei", "character_sensei", begin, 2, "dlgStoryBtnOk"); tutorial.told = true; }
            else tutorial.go(app, Tutorial::kMove);
            break;
        case Tutorial::kMove:
            tutorial.counter += moved;
            if (tutorial.counter > 90u) tutorial.go(app, Tutorial::kBag);
            break;
        case Tutorial::kBag:
            if (!tutorial.told) { tutorial.strikes = strikes; tutorial.told = true; }
            if (strikes - tutorial.strikes >= 5u) tutorial.go(app, Tutorial::kTalk);
            break;
        case Tutorial::kTalk:
            if (app.scene != Scene::Dojo) return;
            if (!tutorial.told) { say("characterSensei", "character_sensei", talk, 1, "dlgStoryBtnFight"); tutorial.told = true; }
            else { tutorial.go(app, Tutorial::kDisciple); start_fight("Punchbag|Bosses|1"); }
            break;
        case Tutorial::kToShop:
            if (app.scene == Scene::Shop) { tutorial.go(app, Tutorial::kBuy); shop.show(app, "Weapon", "WEAPON_KNIVES"); }
            break;
        case Tutorial::kBuy: {
            const Sf2AccountItem *mine = sf2_account_item(&app.account, "WEAPON_KNIVES", 0);
            if (mine && mine->count > 0) tutorial.go(app, Tutorial::kBought);
            break;
        }
        case Tutorial::kBought:
            if (++tutorial.counter < 120u) return;
            if (!tutorial.told) { say("characterSensei", "character_sensei", knives, 1, "dlgStoryBtnOk"); tutorial.told = true; }
            else tutorial.go(app, Tutorial::kToMap);
            break;
        case Tutorial::kToMap:
            if (app.scene == Scene::Map) tutorial.go(app, Tutorial::kFirst);
            break;
        default: break;
        }
        (void)lynx;
    }
    /* The line the tutorial writes over a screen. */
    const char *lesson() const {
        switch (tutorial.step) {
        case Tutorial::kMove: return app.scene == Scene::Dojo ? "tutorial_move" : "";
        case Tutorial::kBag: return app.scene == Scene::Dojo ? "tutorial_punchbag" : "";
        case Tutorial::kToShop: return app.scene == Scene::Dojo || app.scene == Scene::Map ? "tutorial_shop" : "";
        case Tutorial::kToMap: return app.scene != Scene::Map ? "tutorial_map" : "";
        default: return "";
        }
    }
    bool tutorial_first_fight(const char *name) {
        static const char *const lynx[] = {"tutorial_boss_hello", "tutorial_boss_hello2"};
        if (tutorial.step != Tutorial::kFirst || std::strcmp(name, "ZONE_1|BOSS_LYNX|1")) return false;
        tutorial.go(app, Tutorial::kLynx);
        say("NAME_LYNX", "boss_lynx", lynx, 2, "dlgStoryBtnFight");
        return true;
    }

    /* ---- the quests */
    void serve_quests() {
        if (falling || loading || act.open || own_dialog) return;
        Sf2Quests &q = app.quests;
        const bool fighting = app.scene == Scene::Fight || app.scene == Scene::Versus || app.scene == Scene::Logo || app.scene == Scene::Film || app.scene == Scene::None;
        const uint32_t finished = q.finished;
        if (q.ask == SF2_ASK_NOTHING || q.ask == SF2_ASK_FRAMES) sf2_quests_step(&q, fighting);
        if (q.finished != finished) app.dirty = true;       /* it leaves the queue of the save too, or it would speak again after a new start */
        const Sf2Tree *t = q.ask == SF2_ASK_NOTHING ? nullptr : q.files[q.ask_file];
        switch (q.ask) {
        case SF2_ASK_DIALOG:
            if (dialog.open) break;
            settings.open ? settings.close() : void();
            roll.close();
            if (DialogSpec d; app.describe(*t, q.ask_node, d), !dialog.show(app, d)) failed = true;
            break;
        case SF2_ASK_ACT:
            if (!act.show(app, sf2_tree_attribute_or(t, q.ask_node, "Text", ""))) failed = true;
            break;
        case SF2_ASK_SCENE: {
            const Scene to = !std::strcmp(q.ask_text, "Map") ? Scene::Map : !std::strcmp(q.ask_text, "Shop") ? Scene::Shop :
                !std::strcmp(q.ask_text, "Profile") ? Scene::Profile : Scene::Dojo;
            if (to == app.scene) sf2_quests_answer(&q, 0);
            else change(to);
            break;
        }
        case SF2_ASK_VIDEO:                                 /* 0x4a2ebec0: over the scene there is, which comes back behind it */
            if (app.scene == Scene::Film) break;            /* it plays: the answer comes when it is over (apply_change) */
            std::snprintf(story_film, sizeof(story_film), "%.*s", int(std::strcspn(q.ask_text, ".")), q.ask_text);
            if (!*story_film) { sf2_quests_answer(&q, 0); break; }
            behind_film = app.scene;
            change(Scene::Film);
            break;
        case SF2_ASK_CREDITS:
            if (crediting) break;
            crediting = true;
            behind_film = app.scene;
            change(Scene::Credits);
            break;
        case SF2_ASK_SHOP:
            std::snprintf(app.shop_tab, sizeof(app.shop_tab), "%.15s", q.ask_text);
            std::snprintf(app.shop_item, sizeof(app.shop_item), "%s", q.ask_more);
            if (app.scene == Scene::Shop) { shop.show(app, app.shop_tab, app.shop_item); sf2_quests_answer(&q, 0); }
            else change(Scene::Shop);
            break;
        case SF2_ASK_FORGE:                                 /* the shop is open: OpenShop stands before it */
            if (app.scene != Scene::Shop) { sf2_quests_answer(&q, 0); break; }
            if (falling || loading) break;
            shop.open_forge(app, q.ask_text, !*q.ask_text);
            sf2_quests_answer(&q, 0);
            break;
        case SF2_ASK_TICKETS:
            if (dialog.open) break;
            roll.close();
            if (DialogSpec d; TicketWindow::describe(app, *t, q.ask_node, d), !dialog.show(app, d)) failed = true;
            break;
        case SF2_ASK_SET:
            if (!set_window.open && !set_window.show(app, q.ask_text)) sf2_quests_answer(&q, 0);
            break;
        case SF2_ASK_BUTTON:                                /* 0x4a2c67a0: without the button on the map it ends at once */
            if (app.scene != Scene::Map || !app.map_button(q.ask_text)) sf2_quests_answer(&q, 0);
            break;
        default: break;
        }
        if (q.ask == SF2_ASK_NOTHING && !sf2_quests_busy(&q) && q.pending_fight[0] && app.scene != Scene::Fight) start_fight(q.pending_fight);
    }
    void answer_dialog(int button) {
        if (own_dialog) dialog.close();
        else dialog.hold();                                 /* a following Dialog of the quest changes only the words (windows.h) */
        if (own_dialog) {
            own_dialog = false;
            if (shop_dialog) { shop_dialog = false; shop.decide(app, button == SF2_BUTTON_RIGHT); return; }
            if (wheel_dialog) { wheel_dialog = false; if (button == SF2_BUTTON_RIGHT) end_wheel(); return; }
            if (tutorial.step == Tutorial::kLynx) start_fight("ZONE_1|BOSS_LYNX|1");
            return;
        }
        Sf2Quests &q = app.quests;
        if (q.ask == SF2_ASK_TICKETS && button == SF2_BUTTON_RIGHT && TicketWindow::buys(app)) {        /* the window stays, with his new tickets */
            app.account.bonus -= TicketWindow::kPrice;
            sf2_currency_add(&app.account, SF2_TICKET, TicketWindow::kPack);
            app.play("buy");
            app.store();
            return;
        }
        const Sf2Tree &t = *q.files[q.ask_file];
        /* The box is told with the button: its <On> or <Off> first. Only variables stand there. */
        if (const uint32_t box = sf2_tree_child(&t, q.ask_node, "CheckBox"); box != SF2_TREE_NONE)
            if (const uint32_t side = sf2_tree_child(&t, box, dialog.checked ? "On" : "Off"); side != SF2_TREE_NONE)
                for (uint32_t v = sf2_tree_child(&t, side, "SetVariable"); v != SF2_TREE_NONE; v = sf2_tree_next(&t, v, "SetVariable"))
                    sf2_account_set(&app.account, sf2_tree_attribute_or(&t, v, "Name", ""), sf2_tree_attribute_or(&t, v, "Value", ""));
        sf2_quests_answer(&q, button);
        app.dirty = true;
    }

public:
    Game(App &a, FightScreen &f) : app(a), fight(f) {}

    void start() {
        tutorial.read(app.account.tutorial);
        if (!between.load(app.lang().between_file)) failed = true;
        change(Scene::Logo);
    }

    void pick(int item) {
        static const Scene scenes[4] = {Scene::Dojo, Scene::Map, Scene::Shop, Scene::Profile};
        if (item == 4) { roll.close(); if (!settings.show()) failed = true; }
        else if (item >= 0) ask_change(scenes[item]);
    }

    void update(const ui::Input &in) {
        if (++frame % 16u == 0u && app.scene != Scene::Fight) {
            count_notices(app);
            if (!quiet() && !tutorial.active() && (app.scene == Scene::Shop || app.scene == Scene::Profile || app.scene == Scene::Map)) watch_set();
            if (app.scene == Scene::Map && !quiet() && *wheel_fight()) { change(Scene::Wheel); return; }
        }
        if ((in.down & KEY_SELECT && !(in.held & KEY_START)) || BottomScreen::numbers_touched(in)) app.performance.shown = !app.performance.shown;
        if (failed) return;
        dialog.tick();
        app.tick_song();
        if (loading && !falling) {                          /* the scene is here; its picture may have been too short */
            if (ms_since(loading_since) < kShortest) return;
            loading = false;
        }
        if (falling) {
            /* The scene before goes at once, without a fade (the recording of the original). VS stands until the arena is here. */
            if (!loading && app.scene != Scene::None && !(app.scene == Scene::Versus && app.wanted == Scene::Fight)) {
                loading = true;
                loading_since = svcGetSystemTick();
                loading_frames = 0;
                return;
            }
            if (loading) ++loading_frames;
            if (app.song_fading) return;                    /* the song of the menus goes silent under the picture */
            if (app.wanted == Scene::Versus && !fight_song_ready) {
                if (loading && loading_frames < kSongWait) return;
                app.play_song(fight_music(app.fight));
                fight_song_ready = true;
                return;                                     /* let the battle tune begin on SHADOW FIGHT 2 before loading */
            }
            apply_change();
            falling = app.wanted != Scene::None;
            return;
        }
        sensei.update(*lesson() && !window() && !roll.seen());
        if (act.open) {
            if (act.update(app)) sf2_quests_answer(&app.quests, 0);
            return;
        }
        if (dialog.open) {
            if (const int button = dialog.update(in); button >= 0) answer_dialog(button);
            return;
        }
        if (set_window.open) {
            if (in.yes() || in.back()) { set_window.close(); if (app.quests.ask == SF2_ASK_SET) sf2_quests_answer(&app.quests, 0); }
            return;
        }
        if (settings.open) {
            const SettingsView::Result sr = settings.update(app, in);
            if (settings.language_changed) {
                settings.language_changed = false;
                if (!between.load(app.lang().between_file)) failed = true;
            }
            switch (sr) {
            case SettingsView::kClosed: settings.close(); app.store(); break;
            case SettingsView::kReset:
                settings.close();
                {
                    char language[8];
                    std::snprintf(language, sizeof(language), "%s", app.language);
                    if (!app.begin(false)) failed = true;
                    std::snprintf(app.account.language, sizeof(app.account.language), "%s", language);
                    app.account.film = 1u;
                }
                begin_session();
                tutorial.read(app.account.tutorial);
                app.store();
                change(Scene::Dojo);
                dojo_restart = true;
                break;
            default: break;
            }
            return;
        }
        switch (app.scene) {
        case Scene::Logo:
            /* The first second the picture of Nekki, then the name of the game; the tables are here already. */
            if (++logo_frames == 60u) { if (!title.load(app.lang().title_file, true)) failed = true; }
            if (logo_frames >= 60u && logo_frames > 150u) change(Scene::Film);       /* ShowIntro 1: at every start (0x4a664f40) */
            else if (logo_frames > 60u && (in.down & kAnyButton)) logo_frames = 150u;
            break;
        case Scene::Film:
            if (!film.update() || (in.down & kAnyButton)) change(*story_film ? behind_film : Scene::Dojo);
            break;
        case Scene::Credits: if (!credits.update(in)) change(behind_film); break;
        case Scene::Dojo: case Scene::Fight: update_fight(in); break;
        case Scene::Versus: if (!versus.update(in)) change(Scene::Fight); break;
        case Scene::Wheel:
            if (wheel.update(app, in)) {
                DialogSpec d;
                wheel.farewell(app, d);
                wheel_dialog = own_dialog = dialog.show(app, d);
                if (!own_dialog) end_wheel();
            }
            return;                                         /* the quests wait for the map */
        case Scene::Map: case Scene::Shop: case Scene::Profile: update_menu(in); break;
        default: break;
        }
        if (sf2_app_request[0] == '+') {                        /* a check of the story: the player has won, the results are closed at once */
            auto &a = fight.arena;
            if (app.scene == Scene::Versus) change(Scene::Fight);
            else if (app.scene != Scene::Fight) sf2_app_request[0] = 0;
            else if (a.ready && !window()) {
                if (fight.waits) { versus.leave(); fight.go_on(app); }
                else if (!fight.over()) a.win();
                else if (a.rounds.over_frames > 1u) {
                    sf2_app_request[0] = 0;
                    sf2_fight_results_finish(&a.results);
                    finish_fight("Win");
                }
            }
        }
        if (sf2_app_request[0] == '#') {                        /* a check of give_up: a fight that breaks */
            sf2_app_request[0] = 0;
            if (app.scene == Scene::Fight && fight.arena.ready) fight.arena.error = 999u;
            else break_next = true;                             /* the shop or the profile that opens next has no room */
        }
        if (sf2_app_request[0] == '%') {                        /* a check of the ring of the magic: "%50" is half a charge, "%100" a ready one */
            auto &s = fight.arena.session;
            unsigned part = 0;
            for (unsigned i = 1; i < 4u && sf2_app_request[i] >= '0' && sf2_app_request[i] <= '9'; ++i) part = part * 10u + static_cast<unsigned>(sf2_app_request[i] - '0');
            sf2_app_request[0] = 0;
            if (app.scene == Scene::Fight && fight.arena.ready) {
                s.hurt[0].magic = part < 100u ? static_cast<float>(part) / 100.0f : 0.0f;
                s.live[0]->move.model.producer.owner->model.bullets[0] = part >= 100u;
            }
        }
        if (sf2_app_request[0] == '!') {
            /* A check of the story must not wait for the skill of its bot: it stands until the fight is over. Who has fallen stays so. */
            if (app.scene != Scene::Fight || fight.over()) sf2_app_request[0] = 0;
            else if (fight.arena.ready) {
                auto &s = fight.arena.session;
                for (const unsigned i : {0u, 1u}) {
                    const float want = i ? 0.01f : 1.0f;
                    if (s.hurt[i].health <= 0.0f || (i ? s.hurt[i].health <= want : s.hurt[i].health >= want)) continue;
                    s.hurt[i].health = want;
                    sf2_fight_set_health(&s.live[i]->move.model.producer.owner->model, want);
                }
            }
        }
        if (sf2_app_request[0] && app.scene == Scene::Map && !quiet()) {
            char name[SF2_NAME];
            for (unsigned i = 0; i < SF2_NAME; ++i) name[i] = sf2_app_request[i];
            name[SF2_NAME - 1u] = 0;
            sf2_app_request[0] = 0;
            start_fight(name);
            asked = true;
            return;
        }
        if (unavailable && !quiet()) {
            unavailable = false;
            DialogSpec d;
            d.type = DialogSpec::kNoAvatar;
            std::snprintf(d.title, sizeof(d.title), "%s", app.fight);
            if (*stopped) {
                std::snprintf(d.title, sizeof(d.title), "%s", app.port_word(PortText::kError));
                std::snprintf(d.lines[0], sizeof(d.lines[0]), "%s %s", app.port_word(PortText::kLogNotice), stopped);
                stopped[0] = 0;
            } else if (const uint32_t e = fight.arena.error; fight.step == 5u && (e == 30u || e == 101u || e == 104u)) {
                std::snprintf(d.lines[0], sizeof(d.lines[0]), "(%lu: %lu, %lu, %lu) %s", static_cast<unsigned long>(e), static_cast<unsigned long>(mallinfo().arena / 1024), static_cast<unsigned long>(__ctru_heap_size / 1024u),
                              static_cast<unsigned long>(linearSpaceFree() / 1024u), app.port_word(PortText::kNoMemory));
            } else std::snprintf(d.lines[0], sizeof(d.lines[0]), "(%lu: %lu, %lu) %s", static_cast<unsigned long>(fight.step), static_cast<unsigned long>(fight.arena.error),
                          static_cast<unsigned long>(fight.assets.error), app.port_word(PortText::kNotReady));
            d.count = 1;
            d.buttons[SF2_BUTTON_RIGHT].there = true;
            std::snprintf(d.buttons[SF2_BUTTON_RIGHT].text, sizeof(d.buttons[0].text), "%s", app.word("dlgStoryBtnOk"));
            own_dialog = dialog.show(app, d);
        }
        if (failed || *GameFiles::reason) { failed = true; return; }
        serve_quests();
        if (app.dirty && !falling && app.scene != Scene::Fight && frame % 60u == 0u) app.store();
    }

    /* ApplicationStart and SessionStart, with the quests that were waiting. */
    void begin_session() {
        if (const char *begun = sf2_account_variable(&app.account, kRun); begun && *begun) {
            char name[SF2_NAME];
            std::snprintf(name, sizeof(name), "%s", begun);
            end_run(name, false);
            app.dirty = true;
        }
        sf2_quests_event(&app.quests, "ApplicationStart");
        sf2_quests_event(&app.quests, "SessionStart");
    }

private:
    void update_menu(const ui::Input &in) {
        const bool was_open = roll.open;
        if ((in.down & KEY_START) && !falling) roll.toggle(app.scene);
        pick(roll.update(in));
        if (window() || falling) return;
        if (!was_open) pick(MenuRoll::touched(in));
        if (window() || falling || roll.open || was_open) return;
        const bool busy = sf2_quests_busy(&app.quests) && app.quests.ask != SF2_ASK_NOTHING;
        if (app.scene == Scene::Map) {
            if (const char *button = map.pressed_button(app, in); button && (!busy || app.quests.ask == SF2_ASK_BUTTON)) {
                char name[SF2_NAME];
                std::snprintf(name, sizeof(name), "%s", button);
                if (app.quests.ask == SF2_ASK_BUTTON) sf2_quests_answer(&app.quests, 0);    /* the hand of the tutorial goes away */
                (void)sf2_quests_map_button(&app.quests, name);                         /* MapButtonPress, _$ButtonName */
            } else if (map.update(app, in, busy)) {
                char name[SF2_NAME];
                map.fight_name(app, name);
                if (*name && !tutorial_first_fight(name)) (void)sf2_quests_enter(&app.quests, name);
                else if (!*name && map.film_again(app)) (void)sf2_quests_event(&app.quests, "VideoButtonPress");
            } else if (in.back()) ask_change(Scene::Dojo);
        } else if (app.scene == Scene::Shop) {
            if (shop.update(app, in)) ask_change(Scene::Dojo);
            else if (!shop.dress(app, fight)) { cannot_stand("shop"); return; }
            else if (DialogSpec d; shop.asks(app, d)) { shop_dialog = own_dialog = dialog.show(app, d); if (!own_dialog) failed = true; return; }
        } else if (profile.update(app, in)) ask_change(Scene::Dojo);
        else if (!profile.dress(app, fight)) { cannot_stand("profile"); return; }
        teach(false, 0);
    }
    /* The screen of the error says why: the number of FightArena::fail and of the files (fight_view.h). */
    void cannot_stand(const char *where) {
        static char why[64];                           /* GameFiles keeps the pointer for the screen */
        std::snprintf(why, sizeof(why), "the fighter cannot stand here (%lu, %lu)", static_cast<unsigned long>(fight.arena.error), static_cast<unsigned long>(fight.assets.error));
        if (!tutorial.active()) { give_up(where, why); return; }
        GameFiles::fail(where, why);
        failed = true;
    }

    void update_fight(const ui::Input &in) {
        const bool dojo = app.scene == Scene::Dojo;
        if (pause.open) {
            const auto r = pause.update(app, in, pause_aside());
            if (r == PauseView::kNothing) return;
            pause.close();
            app.sound.pause(false);
            app.music.pause(false);
            if (r == PauseView::kHome) {
                if (tutorial.step == Tutorial::kDisciple) { tutorial.go(app, Tutorial::kTalk); change(Scene::Dojo); return; }
                if (tutorial.step == Tutorial::kLynx) { tutorial.go(app, Tutorial::kFirst); change(Scene::Map); return; }
                finish_fight("Surrender");
            }
            return;
        }
        if (fight.waits) {                                      /* between two opponents (0x4a4138cc calls 0x4a40c1a8 again) */
            if (!versus.open() && !versus.enter_next(app, app.fight, fight.folder_of(app.fight), fight.enemy, fight.drawn)) { fight.go_on(app); return; }
            if (versus.update(in)) return;
            versus.leave();
            fight.go_on(app);
            return;
        }
        const bool was_open = roll.open;
        if ((in.down & KEY_START) || (!dojo && BottomScreen::pause_touched(in, pause_aside()))) {
            if (dojo) roll.toggle(app.scene);
            else if (!fight.over()) {
                if (pause.show()) { app.sound.pause(true); app.music.pause(true); }
                else failed = true;
                return;
            }
        }
        if (dojo) {
            pick(roll.update(in));
            if (window() || falling) return;
            if (!was_open) pick(MenuRoll::touched(in));
            if (window() || falling) return;
        }
        if (dojo && may_change() && !roll.open && !was_open && (in.down & KEY_R)) {     /* 0x4a4fd390, action 10: the fight begins anew */
            sf2_account_set(&app.account, "Disciple", disciple() ? "0" : "1");
            app.dirty = true;
            change(Scene::Dojo);
            return;
        }
        if (dojo && fight.over() && fight.arena.rounds.over_frames > 60u && !fight.restart(app)) { failed = true; return; }     /* the dojo has no end */
        bool keys[2][kKeys] = {};
        if (!roll.open && !was_open) read_keys(in.held, keys[0]);
        if (dojo) fight.skip_label();
        if (!roll.seen() || !dojo) fight.advance(app, keys, false);
        if (!dojo) popup.update(app, fight);
        if (fight.arena.error) {                            /* the code, the file of the opponent and both Moves: enough to find the place */
            static char why[160];
            char moves[2][32];
            for (unsigned i = 0; i < 2; ++i) fight.arena.move_name(i, moves[i], sizeof(moves[i]));
            std::snprintf(why, sizeof(why), "the fight stopped: %lu\ne%lu v%lu, frame %lu, %s %s\n%s / %s", static_cast<unsigned long>(fight.arena.error), static_cast<unsigned long>(fight.enemy),
                          static_cast<unsigned long>(fight.variant), static_cast<unsigned long>(fight.arena.frames), fight.assets.wearer.of(SF2_SLOT_WEAPON, "SubType"),
                          fight.arena.battle && fight.arena.battle->loadout ? fight.arena.battle->loadout : "", moves[0], moves[1]);
            if (!dojo && tutorial.step == Tutorial::kLynx) tutorial.go(app, Tutorial::kFirst);
            if (!tutorial.active() || !dojo) { give_up(fight.id, why); return; }
            GameFiles::fail(fight.id, why);
            failed = true;
            return;
        }
        bool moved = false;
        for (unsigned k = 1; k < 9u; ++k) moved |= keys[0][k];
        teach(moved, fight.arena.touches.count);
        if (!dojo && fight.over() && fight.arena.rounds.over_frames && !drops_drawn) draw_drops();
        if (dojo || !fight.over() || fight.arena.rounds.over_frames <= kEndWait) return;
        /* 0x4a36a568: the first press shows the whole prize, the next one closes the dialog. */
        if (!(in.down & (KEY_A | KEY_TOUCH))) return;
        if (auto &drops = fight.arena.drops; drops.open) {
            if (!drops.finished) { drops.finished = true; return; }
        } else if (!fight.arena.results.finished) { sf2_fight_results_finish(&fight.arena.results); return; }
        else if (drops.begin()) return;                         /* the money, then the page of what has dropped (hud_results.h) */
        finish_fight(fight.won() ? "Win" : "Loss");
    }

public:
    /* Something moves in every frame: the loop does not ask whether the picture has changed. */
    bool moving() const {
        if (failed || app.scene == Scene::Film || app.scene == Scene::Credits) return true;
        if (loading || window()) return false;
        return app.scene == Scene::Fight || app.scene == Scene::Dojo || app.scene == Scene::Versus || app.scene == Scene::Wheel || app.scene == Scene::Shop || app.scene == Scene::Profile || (app.scene == Scene::Map && map.flying());
    }
    void draw_top(float eye, uint32_t &capsules, uint32_t &triangles) {
        if (failed) { draw_failure(); return; }
        if (loading && app.scene != Scene::Logo) { between.draw(ui::kScreen, "full", 640.0f, 384.0f); return; }
        if (act.open) { act.draw(app, eye); return; }
        switch (app.scene) {
        case Scene::Logo:
            if (title.loaded()) title.draw(ui::kScreen, "full", 640.0f, 384.0f);
            else { ui::shade(0xff11b0eeu); logo.draw(ui::kScreen, "loadingGame", 640.0f, 384.0f); }
            break;
        case Scene::Film: film.draw(); break;
        case Scene::Credits: credits.draw(app, eye); break;
        case Scene::Dojo: case Scene::Fight:
            if (versus.open()) { versus.draw(app, eye); break; }
            if (fight.arena.ready) fight.draw(app, eye, false, capsules, triangles, app.scene == Scene::Dojo);
            if (app.scene == Scene::Fight) popup.draw(app);
            if (app.scene == Scene::Dojo) {
                draw_top_panel(app, eye);
                if (may_change()) {                         /* the picture is the one who would come (0x4a4fcaf0) */
                    const ui::View v = ui::deep(ui::kScreen, eye, -0.3f);
                    dojo_buttons.draw(v, disciple() ? "btn_punching_bag" : "btn_disciple", 1195.0f, 617.0f);
                    ui::cap(v, app, "R", 1195.0f, 530.0f);
                }
            }
            break;
        case Scene::Map:
            map.draw(app, eye);
            break;
        case Scene::Versus: versus.draw(app, eye); break;
        case Scene::Shop: shop.draw(app, eye, fight); break;
        case Scene::Wheel: wheel.draw(app, eye); break;
        case Scene::Profile: profile.draw(app, eye, fight); break;
        default: break;
        }
        if (const char *key = lesson(); *key && !window() && !roll.seen()) sensei.draw(app, app.scene == Scene::Map ? map.roll_paper() : roll_paper, key, eye);
        if (roll.seen()) roll.draw(app, app.scene == Scene::Map ? map.roll_paper() : roll_paper, app.scene, eye);
        if (settings.open) settings.draw(app, eye);
        if (pause.open) pause.draw(app, eye);
        if (dialog.open || dialog.held) dialog.draw(app, eye);
        if (set_window.open) set_window.draw(app, eye);
    }

    bool shows_magic() const { return fight.arena.magic.there && fight.magic.loaded(); }
    bool shows_mine() const { return fight.arena.thrown.there && fight.thrown.loaded(); }
    bool pause_aside() const { return shows_magic() != shows_mine(); }
    /* The bottom screen of a fight is drawn 15 times a second; while the ring of the magic runs, 30. */
    bool ring_moves() const { return app.scene == Scene::Fight && ((shows_magic() && fight.arena.magic.moves()) || (shows_mine() && fight.arena.thrown.moves())); }
    void draw_bottom() {
        if (failed) { draw_failure(); return; }
        ui::rectangle(0, 0, 320, 240, 0xff030710u, 0xff030710u);
        if (act.open || app.scene == Scene::Logo || app.scene == Scene::Film || app.scene == Scene::Credits || app.scene == Scene::None || app.scene == Scene::Versus || app.scene == Scene::Wheel) return;
        const bool fighting = app.scene == Scene::Fight;
        if (fighting && versus.open()) return;
        if (fighting) BottomScreen::draw_fight(app, pause.open, fight.magic, fight.arena.magic, fight.thrown, fight.arena.thrown);
        else MenuRoll::draw_bar(app, app.scene == Scene::Map ? map.roll_paper() : roll_paper, app.scene, window() || falling || loading);
        BottomScreen::draw_numbers(app, !fighting);
    }

private:
    /* With the font of the console: the files of the game may be what is missing. */
    static void draw_failure() {
        static C2D_TextBuf buffer = C2D_TextBufNew(512);
        static char line[320];
        C2D_TextBufClear(buffer);
        std::snprintf(line, sizeof(line), "Shadow Fight 2\n\n%s\n%s\n\nPlace extracted data in:\nsdmc:/3ds/sf2/data/\n\nSTART + SELECT: exit",
                      *GameFiles::reason ? GameFiles::reason : "the game stopped", GameFiles::missing);
        C2D_Text text;
        C2D_DrawRectSolid(0, 0, 0, 400, 240, 0xff100c08u);
        C2D_TextParse(&text, buffer, line);
        C2D_DrawText(&text, C2D_WithColor, 20.0f, 36.0f, 0.0f, 0.5f, 0.5f, 0xffffffffu);
    }

public:
    void telemetry(volatile AppTelemetry &t) const {
        const auto copy = [](volatile char *out, const char *in, size_t size) {
            size_t i = 0;
            for (; in[i] && i + 1u < size; ++i) out[i] = in[i];
            for (; i < size; ++i) out[i] = 0;
        };
        t.magic = 0x41324653u;                              /* SF2A */
        t.version = 1u;
        t.scene = static_cast<uint32_t>(app.scene);
        t.wanted = falling || loading ? 1u : 0u;
        t.window = dialog.open ? 1u : settings.open ? 2u : pause.open ? 3u : act.open ? 4u : roll.open ? 5u : set_window.open ? 6u : 0u;
        t.frame = frame;
        t.film_frame = film.next;
        t.film_late = film.late;
        t.battles = map.battles();
        t.chosen = map.chosen_number();
        t.level = app.account.level;
        t.fights = fights;
        t.quests_started = app.quests.started;
        t.quest_queue = app.quests.queued;
        t.unknown = app.unknown_count;
        t.dialogs = dialog.shown;
        t.save_state = app.save.state;
        t.save_writes = app.save.writes;
        t.save_failures = app.save.failures;
        t.linear_free = linearSpaceFree();
        t.video_free = vramSpaceFree();
        t.outside = fight.location.outside;
        t.heap_used = static_cast<uint32_t>(mallinfo().uordblks);
        t.scene_changes = scene_changes;
        t.tutorial = tutorial.step;
        t.failed = failed ? 1u : 0u;
        t.money = static_cast<int32_t>(app.account.money);
        t.bonus = static_cast<int32_t>(app.account.bonus);
        t.experience = static_cast<int32_t>(app.account.experience);
        t.shop_row = shop.row();
        t.shop_state = shop.state();
        t.film_ms = film.worst_ms;
        const bool live = fight.arena.ready && (app.scene == Scene::Fight || app.scene == Scene::Dojo);
        if (live) {
            const auto &s = fight.arena.session;
            const auto &a = s.fighters[0].runtime, &b = s.fighters[1].runtime;
            t.player_x = static_cast<int32_t>(a.nodes[a.primary_node].position.x);
            t.enemy_x = static_cast<int32_t>(b.nodes[b.primary_node].position.x);
            t.player_health = s.hurt[0].health;
            t.enemy_health = s.hurt[1].health;
            t.stage = s.fight.round_stage;
            t.wins = s.round.wins[0];
            t.losses = s.round.wins[1];
        }
        t.touches = fight.arena.touches.count;
        t.over = live && fight.over() ? 1u + fight.arena.rounds.winner : 0u;
        copy(t.focus, app.account.focus, sizeof(t.focus));
        copy(t.fight, app.fight, sizeof(t.fight));
        copy(t.dialog, dialog.open ? dialog.spec.lines[0] : "", sizeof(t.dialog));
        copy(t.language, app.language, sizeof(t.language));
        copy(t.last_unknown, app.last_unknown, sizeof(t.last_unknown));
        copy(t.song, app.song, sizeof(t.song));
        copy(t.sound, app.last_sound, sizeof(t.sound));
        t.song_place = app.music.playing() ? app.music.position() : 0u;
        t.sounds = app.sounds_played;
        for (unsigned i = 0; i < 2; ++i) t.cries[i] = app.sound.cries[i];
        t.starved = app.music.starved;
        t.shakes = fight.arena.shakes;
        t.page = live && fight.arena.rounds.over_frames ? fight.arena.drops.open ? 1u : 2u : 0u;
        t.bombs = live ? fight.arena.touches.bombs : 0u;
        t.perks[0] = live ? fight.arena.perks_given : 0u;
        t.perks[1] = live ? fight.arena.perks_met : 0u;
        t.ring = app.scene == Scene::Fight && shows_magic() ? fight.arena.magic.percent() : -1.0f;
        t.charge = live ? fight.arena.session.hurt[0].magic : 0.0f;
        t.magics = live ? static_cast<uint32_t>(fight.arena.session.live[0]->move.model.producer.owner->model.bullets[0]) : 0u;
        t.song_level = app.music.playing() ? app.music.level : 0.0f;
    }

    void destroy() {
        if (app.dirty) app.store();
        dialog.close();
        leave(app.scene);
        between.destroy();
        logo.destroy();
        title.destroy();
        sensei.destroy();
    }
};
} // namespace
