#pragma once
#include "app.h"
#include "fight_view.h"
#include "fighter_skin.h"
#include "sf2/reward.h"
#include "windows.h"

/* What an update of the fight costs, in milliseconds; the means of the last second. For the numbers under SELECT. */
struct FightCost {
    float one = 0.0f, worst = 0.0f, per_picture = 0.0f;     /* an update; the longest since the fight began; updates for a picture */
    float body = 0.0f, moves = 0.0f, place = 0.0f, figures = 0.0f;      /* physics; Moves, hits and the opponent; location and effects; the outlines */

    void reset() { *this = FightCost{}; }
    void update(uint64_t ticks) {
        all += ticks;
        ++updates;
        worst = std::max(worst, ms(ticks));
    }
    void picture(uint32_t bodies, uint64_t (&spent)[3]) {
        body_ticks += bodies;
        for (unsigned i = 0; i < 3u; ++i) { parts[i] += spent[i]; spent[i] = 0; }
        if (++pictures < 60u) return;
        const float each = 1.0f / static_cast<float>(std::max(1u, updates));
        one = ms(all) * each;
        body = ms(body_ticks) * each;
        moves = ms(parts[0] - std::min(parts[0], body_ticks)) * each;
        place = ms(parts[1]) * each;
        figures = ms(parts[2]) * each;
        per_picture = static_cast<float>(updates) / static_cast<float>(pictures);
        all = body_ticks = 0;
        for (auto &p : parts) p = 0;
        updates = pictures = 0;
    }

private:
    uint64_t all = 0, body_ticks = 0, parts[3] = {};
    unsigned updates = 0, pictures = 0;
    static float ms(uint64_t ticks) { return static_cast<float>(static_cast<double>(ticks) / CPU_TICKS_PER_MSEC); }
};

/* A battle from its files: the arena, the HUD, the results. The dojo is the same with a fight that has no end. */
class FightScreen {
    TableFile<BattleSpec> battle_file;
    TableFile<SceneSpec> scene_file;
    static constexpr const char *kWordKeys[5] = {"goldPrize", "goldPerfect", "goldFirstStrike", "goldCombo", "goldShock"};
    static constexpr const char *kStyleKeys[6] = {"goldTurtleStyle", "goldHardStyle", "goldBrutalStyle", "goldAgressiveStyle", "goldCrazyStyle", "goldFantasticStyle"};

public:
    Hud hud;
    FightScene location;
    HitSparks sparks;
    MagicButton magic, thrown{"romfs:/ui/throw.sf2", "btn_throw_normal", "btn_throw_action", "ranged_full"};     /* on the bottom screen */
    ui::Atlas dropped;                                      /* the picture of a thing that has dropped */
    Assets assets;
    Arena arena;
    bool kit_ready = false;                                 /* what every battle shares */
    char id[SF2_NAME] = "";
    uint32_t heap_after_destroy = 0;
    /* The original counts 60 frames of the fight a second (0x4a416f4c), whatever the picture does. Here a vertical blank is an update: owed is what
     * has passed and was not calculated yet. Two updates for one picture pay a late picture back, never more; behind a long stop (loading, HOME)
     * nothing is owed. Whether a picture waits for the next blank is decided in main.cpp: a late one does not, or every late picture
     * would cost a whole blank and the two updates it brings would make the next one late too. */
    struct Beat {
        uint32_t last = 0;
        int32_t owed = 0;
        void forget() { last = 0; owed = 0; }
        unsigned steps(uint32_t blank, bool single) {
            const uint32_t passed = last ? blank - last : 1u;
            last = blank;
            if (single || passed > 8u) { owed = 0; return 1u; }
            owed += static_cast<int32_t>(passed);
            const unsigned now = owed < 0 ? 0u : owed > 1 ? 2u : 1u;        /* one ahead at most: the blank may come before or behind this place */
            owed = std::min<int32_t>(owed - static_cast<int32_t>(now), 4);
            return now;
        }
    } beat;
    FightCost cost;
    uint32_t loads = 0;                                     /* how often this screen has loaded: that time is not one of a slow picture */

    /* Pictures of the HUD and the Moves: they are here while a fight or the dojo is open. The pack of the Moves belongs to the zone of the
     * fight and to the weapon of the player (move_pack.h); stay: the open one is kept when it has both. */
    MovePacks packs;
    const char *folder_of(const char *fight) {              /* whatever the player holds: the portraits are the same in all of them */
        char zone[16];
        MovePacks::zone_of(fight, zone);
        return packs.folder(zone, "", "", "");
    }
    bool load_kit(const App &app, bool stay = false) {
        assets.wearer.items = &app.items.tree;
        assets.wearer.progress = &app.progress.tree;
        assets.wearer.account = &app.account;
        assets.wearer.fight_perks = of_act ? &app.fight_perks.tree : nullptr;
        if (of_act) {
            char zone[16];
            MovePacks::zone_of(id, zone);
            const char *bombs[Wearer::kMostBombs];
            const char *folder = packs.folder(zone, assets.wearer.of(SF2_SLOT_WEAPON, "SubType"), assets.wearer.of(SF2_SLOT_RANGED, "SubType"), assets.wearer.of(SF2_SLOT_MAGIC, "SubType"),
                kit_ready && stay ? assets.folder : nullptr, assets.wearer.worn_bombs(bombs) || Wearer::has_bomb(assets.lot) || std::strstr(id, "_INTERMISSION"));     /* its opponents have the things of every act */
            if (std::strcmp(folder, assets.folder)) {
                if (kit_ready) assets.unload();
                std::snprintf(assets.folder, sizeof(assets.folder), "%s", folder);
                if (kit_ready && !assets.load(of_act)) return kit_ready = false;
            }
        }
        if (!kit_ready) kit_ready = FigureMesh::load() && hud.load() && sparks.load() && assets.load(of_act);
        return kit_ready;
    }
    bool of_act = true;                                     /* false: the fights of the test */
    void drop_kit() {
        hud.destroy();
        sparks.destroy();
        assets.unload();
        kit_ready = false;
    }

    /* The old battle leaves first: there is room for one location. */
    void close(App &) { release(); }
    void release() {
        skin.take_off();
        arena.destroy();
        standing = false;
        ui::frame_sync();
        hud.faces.destroy();
        arena.rule_views.destroy();
        magic.destroy();
        thrown.destroy();
        dropped.destroy();
        location.destroy();
        battle_file.unload();
        scene_file.unload();
        arena.battle = nullptr;
        id[0] = 0;
    }
    bool open(App &app, const char *battle) {
        close(app);
        assets.shop_mode = false;
        std::snprintf(id, sizeof(id), "%s", battle);
        enemy = 1;
        beaten = 0;
        arena.battle = nullptr;
        uint32_t random = app.quests.rule_seed;             /* what the words before the fight were drawn with */
        arena.stages = &app.stages.tree;
        arena.stage_fight = of_act && !is_dojo() ? app.fight : "";
        arena.drawn = random;                               /* the rules of the fight draw the same ones as the things it gives */
        arena.eclipse = static_cast<uint32_t>(sf2_quests_eclipse(&app.account));      /* ToggleEclipseMode: the rules of its mode */
        arena.resisted[0] = arena.resisted[1] = 1.0f;
        if (uint32_t battle, row = sf2_stage_fight(&app.stages.tree, arena.stage_fight, &battle); row != SF2_TREE_NONE) sf2_resistance_factors(&app.stages.tree, battle, row, &app.account, arena.resisted);
        (void)sf2_fight_player_equip_owned(&app.stages.tree, &app.items.tree, of_act && !is_dojo() ? app.fight : "", 0u, &random, assets.wearer.given, &assets.wearer.own, arena.eclipse, &app.account);
        assets.lot = {arena.stages, arena.stage_fight, arena.drawn, arena.eclipse, 0u};
        assets.pupil.on = !std::strcmp(id, "dojo");         /* the disciple; the shop and the profile stand alone (stand) */
        step = 1u;                                          /* which part did not open: said by the dialog of a fight that is not here */
        if (!load_kit(app)) return false;
        step = 2u;
        if (!load_enemy(app)) return false;
        step = 3u;
        if (!scene_file.load(battle_file->location, "LOCA", kTableVersion)) return false;
        if (assets.pupil.on) arena.brain = !assets.tables.empty();      /* he thinks with the table of his weapon */
        arena.sounds.output = app.sound_ready ? &app.sound : nullptr;
        arena.location = &location;
        step = 4u;
        if (!location.load(*scene_file)) return false;
        step = 5u;
        /* The pictures of the bottom screen before the fight: behind it they cut the linear memory in two, and the helpers of the second Shogun need 7.7 MB in one piece. */
        if (assets.has_magic() && !is_dojo() && !magic.load()) GameFiles::forgive();                    /* only a picture is missing */
        if (has_cooldown_ranged() && !thrown.load()) GameFiles::forgive();
        if (!restart(app)) return false;
        if (!arena.magic.there) magic.destroy();            /* a rule has taken it away */
        if (arena.battle_rules.removed_buttons & SF2_BATTLE_BUTTON_RANGED) thrown.destroy();
        step = 0u;
        return true;
    }
    uint32_t step = 0;                                      /* 1 kit, 2 opponent, 3 file of the location, 4 its pictures, 5 the fight itself */
    /* The player alone, in the shop and in the profile (0x4a4a4ab0): the fight of the dojo without its pictures and sounds. given: what he
     * shows instead of his own things, "" for a slot: his own. */
    bool standing = false;
    uint32_t shop_move_id = 0;
    bool stand(App &app, const char given[SF2_SLOTS][SF2_NAME]) {
        arena.brain = false;
        assets.pupil.on = false;
        assets.lot = Assets::Lot{};
        assets.shop_mode = true;
        shop_move_id = 0;
        hides_weapon = calm = false;
        const bool again = standing && arena.ready;
        if (again) begin_blend();                           /* the old figure, kept over the new start */
        skin.take_off();
        arena.destroy();                                    /* before the clips it plays */
        std::memcpy(assets.wearer.given, given, sizeof(assets.wearer.given));
        assets.wearer.own = 0;
        char before[sizeof(assets.folder)];
        std::snprintf(before, sizeof(before), "%s", assets.folder);
        if (standing && (!load_kit(app, true) || (std::strcmp(before, assets.folder) && !load_variant(1u)))) return false;
        if (standing) arena.battle = battle_file.get();
        if (!standing) {
            release();
            assets.shop_mode = true;
            std::snprintf(id, sizeof(id), "dojo");
            enemy = 1;
            beaten = 0;
            if (!load_kit(app, true) || !load_variant(1u) || !scene_file.load(battle_file->location, "LOCA", kTableVersion) || !location.load(*scene_file, false)) return false;
            arena.battle = battle_file.get();
            arena.location = &location;
            standing = true;
        }
        arena.sounds.output = app.sound_ready ? &app.sound : nullptr;
        arena.voices[0] = "Male";
        if (!assets.choose(*battle_file) || !create(app, nullptr)) return false;
        skip_label();                                       /* enter StanceIdle at once so a shop try-on move is not overwritten */
        /* A new fighter stands in the pose of his model until his first frames: those pass unseen, the screen showed him straight for a
         * frame (console video 0660). */
        for (unsigned i = 0; i < 2u && arena.ready && !arena.error; ++i) { const bool nothing[2][kKeys] = {}; arena.advance(nothing); }
        if (arena.ready) skin.step(arena.session.fighters[0].runtime);
        if (!again) blend_left = 0;
        return !arena.error;
    }
    /* Play an original shop try-on Move (ShopArmor, ShopHelm, Shop*SuperSlash); for Fists (no Shop Move in moves.xml) play Punch. */
    void anchor_standing() {
        if (!standing || !arena.ready || !battle_file.get()) return;
        const Sf2Vec3 &from = battle_file->rules->start[0];
        auto &f0 = arena.session.fighters[0];
        const float dx = from.x - f0.runtime.nodes[arena.pivot].position.x;
        if (std::fabs(dx) <= 1.0f) return;
        (void)sf2_model_scene_translate(&f0.runtime, {dx, 0.0f, 0.0f});
        (void)sf2_model_scene_solve(&f0.runtime, &f0.model.physics);
        (void)sf2_model_scene_update_com(&f0.runtime);
        (void)sf2_model_scene_update_macros(&f0.runtime);
        (void)sf2_model_scene_sync_previous(&f0.runtime);
        skin.shift(dx);
    }
    bool play_shop(const char *kind) {
        if (!standing || !arena.ready || !arena.session.pack || !kind || !*kind) return false;
        /* kind: the entry of a weapon put on (*StartStance-Left, stage PeacefulRestore), "TryOn/<SubType>" for one tried on (Shop*SuperSlash),
         * Armor, Helm (tools/sf2_weapons.py shop_moves). */
        const char *move_name = assets.shop_move(kind);
        if (!move_name && !std::strncmp(kind, "TryOn/", 6)) move_name = assets.shop_move(kind += 6);
        if (!move_name && !std::strcmp(kind, "Fists")) move_name = "Punch";
        if (!move_name) return false;
        const uint32_t id = sf2_fight_pack_find(arena.session.pack, move_name);
        if (!id) return false;
        const bool clothes = !std::strcmp(kind, "Armor") || !std::strcmp(kind, "Helm");
        /* ShopArmor and ShopHelm hold <Interval Name="Uninterrupt"/> over the whole Move (moves.xml): another thing tried on while one of
         * them plays does not begin it anew, only the clothes change (console video 0658). The weapon stays off his back until it ends. */
        if (clothes && shop_move_id && arena.move_number(0) == shop_move_id && !arena.session.fighters[0].model.animation.loop.player.ended) {
            if (!hides_weapon) std::memcpy(kept_given, assets.wearer.given, sizeof(kept_given));
            char bare[SF2_SLOTS][SF2_NAME];
            std::memcpy(bare, kept_given, sizeof(bare));
            std::snprintf(bare[SF2_SLOT_WEAPON], SF2_NAME, "Fists");
            hides_weapon = put_on(bare);
            if (!hides_weapon) (void)put_on(kept_given);
            return true;
        }
        if (clothes) begin_blend();                         /* ShopArmor and ShopHelm start without interpolation (NoInterpolationFrames) */
        else { blend_left = 0; blending = false; }          /* weapon strikes & equip stances start crisp on frame 1 using native MidFrames */
        anchor_standing();
        if (!pend(id)) return false;
        shop_move_id = id;
        clothes_move = clothes;
        /* <Shop><Override> of internalSettings.xml: ShopArmor and ShopHelm are shown with Fists, no weapon on the back (console video 0648).
         * Only the picture changes, the Moves stay; when the Move is over the weapon comes back (stand_still). */
        if (clothes) {
            char bare[SF2_SLOTS][SF2_NAME];
            if (!hides_weapon) std::memcpy(kept_given, assets.wearer.given, sizeof(kept_given));
            std::memcpy(bare, kept_given, sizeof(bare));
            std::snprintf(bare[SF2_SLOT_WEAPON], SF2_NAME, "Fists");
            hides_weapon = put_on(bare);
            if (!hides_weapon) (void)put_on(kept_given);
        }
        return true;
    }
    /* The next Move of the fighter. A Move of the shop (ShopArmor, ShopHelm, ShopIdle, Shop*SuperSlash) is not of his loadout: its nodes are
     * found here first, without them the frame of the fight ends with SF2_ANIM_RANGE (console photo crash-shop: "the fighter cannot
     * stand here" after the armor, the helm, or on the tab Armor). */
    bool pend(uint32_t id) {
        if (!id || !arena.session.pack || id > arena.session.pack->move_count) return false;
        auto &f0 = arena.session.fighters[0];
        const Sf2MoveRegistryMove *one = arena.session.pack->registry[id - 1u];
        Sf2MoveSet single{};
        single.moves = {&one, 1u, 1u};
        const Sf2MoveNodeScenes scenes = {&f0.names, &arena.session.fighters[1].names, nullptr};
        if (sf2_move_set_resolve_nodes(&single, &scenes, nullptr) != SF2_ANIM_OK) return false;
        return sf2_fight_model_set_pending(&arena.session.fight, arena.session.live[0], id, 1u, 0u, -1) == SF2_ANIM_OK;
    }
    bool hides_weapon = false;
    bool clothes_move = false;                              /* the shop Move that plays is ShopArmor or ShopHelm */
    char kept_given[SF2_SLOTS][SF2_NAME]{};
    /* Other clothes, the same weapon: he goes on without a start. */
    FighterSkin skin;
    mutable Figures figures;
    bool change_clothes(const char given[SF2_SLOTS][SF2_NAME]) {
        hides_weapon = false;                               /* the shop dresses him anew: nothing to give back later */
        if (calm) return hide_weapon(given) || put_on(given);
        return put_on(given);
    }
    /* The tabs Armor and Helm (Switch video IMG_0667, <Shop><Override> Fists): he stands calm, hands down (ShopIdle), no weapon in his hands;
     * back on the tab Weapon he takes it again and goes over into his stance. Only the picture and the Move of the shop change. */
    bool calm = false;
    bool hide_weapon(const char given[SF2_SLOTS][SF2_NAME]) {
        char bare[SF2_SLOTS][SF2_NAME];
        std::memcpy(kept_given, given, sizeof(kept_given));
        std::memcpy(bare, given, sizeof(bare));
        std::snprintf(bare[SF2_SLOT_WEAPON], SF2_NAME, "Fists");
        hides_weapon = put_on(bare);
        return hides_weapon;
    }
    void be_calm(bool on) {
        if (!standing || !arena.ready || !arena.session.pack || on == calm) return;
        calm = on;
        if (shop_move_id) return;                           /* a Move of the shop plays: its end takes him over (stand_still) */
        begin_blend();
        if (on) { if (!hides_weapon) (void)hide_weapon(assets.wearer.given); }
        else if (hides_weapon) { hides_weapon = false; (void)put_on(kept_given); }
        const uint32_t idle = on ? sf2_fight_pack_find(arena.session.pack, "ShopIdle") : 0u;
        const uint32_t next = idle ? idle : arena.session.pack->stance;
        if (next && arena.move_number(0) != next) (void)pend(next);
    }
    bool put_on(const char given[SF2_SLOTS][SF2_NAME]) {
        if (!standing || !arena.ready) return false;
        std::memcpy(assets.wearer.given, given, sizeof(assets.wearer.given));
        assets.wearer.own = 0;
        const Wearer &w = assets.wearer;
        const char *const worn[4] = {w.of(SF2_SLOT_SKELETON, "Model"), w.of(SF2_SLOT_WEAPON, "Model"), w.of(SF2_SLOT_ARMOR, "Model"), w.of(SF2_SLOT_HELM, "Model")};
        return skin.put_on(worn, arena.session.fighters[0]);
    }
    void stand_still() { const bool nothing[kKeys] = {}; stand_still(nothing); }
    void stand_still(const bool held[kKeys]) {
        bool keys[2][kKeys] = {};
        std::memcpy(keys[0], held, sizeof(keys[0]));
        if (!standing || !arena.ready) return;
        const uint32_t before = arena.move_number(0);
        arena.advance(keys);
        if (arena.ready && shop_move_id) {
            const auto &p0 = arena.session.fighters[0].model.animation.loop.player;
            const uint32_t now_id = arena.move_number(0);
            const bool finished = (before == shop_move_id && now_id != shop_move_id) ||
                                  (now_id == shop_move_id && (p0.ended || !p0.playing));
            if (finished) {
                begin_blend();                                  /* back to the stance and to his spot without a jump */
                shop_move_id = 0;
                if (hides_weapon && !calm) { hides_weapon = false; (void)put_on(kept_given); }
                if (calm && !hides_weapon) (void)hide_weapon(assets.wearer.given);
                anchor_standing();                              /* return to the centre of the spot once the try-on move finishes */
                /* ShopArmor and ShopHelm go over into the calm pose ShopIdle (hands down, Screen ShopArmor/ShopHelm of moves.xml), which
                 * interpolates; the stance starts without interpolation (StanceShop: NoInterpolationFrames) and jerked him back (Switch
                 * video IMG_0667: after the armor he stays calm). A weapon goes back to its stance. */
                const uint32_t idle = clothes_move || calm ? sf2_fight_pack_find(arena.session.pack, "ShopIdle") : 0u;
                const uint32_t next = idle ? idle : arena.session.pack->stance;
                if (now_id != next && next) (void)pend(next);
                (void)arena.show();
            }
        }
        if (arena.ready) skin.step(arena.session.fighters[0].runtime);
        blend_step();
    }
    /* A smooth change of the picture in the shop (console videos 0658, 0660, 0661): where the Move jumps (ShopArmor and ShopHelm begin
     * without interpolation, the end of a try-on Move puts him back on his spot, another weapon makes him anew) the figure that was drawn
     * goes over into the new one in kBlend frames. Only the drawing changes; the Moves, their frames and the fight are the original ones. */
    static constexpr unsigned kBlend = 8;
    Visuals blend_from, blended;
    unsigned blend_left = 0;
    bool blending = false;
    const Visuals &drawn_visuals() const { return skin.on ? skin.visuals : arena.visuals[0]; }
    void begin_blend() {
        if (!standing || !arena.ready) return;
        blend_from = blending ? blended : drawn_visuals();      /* in the middle of one: from what is on the screen */
        blend_left = kBlend;
    }
    static float mix(float a, float b, float t) { return a + (b - a) * t; }
    static Sf2Vec3 mix(const Sf2Vec3 &a, const Sf2Vec3 &b, float t) { return {mix(a.x, b.x, t), mix(a.y, b.y, t), mix(a.z, b.z, t)}; }
    /* Once in a frame, after the fighter moved: the figure of this frame, mixed with the old one while blend_left lasts. */
    void blend_step() {
        blending = false;
        if (!blend_left) return;
        const Visuals &now = drawn_visuals();
        --blend_left;
        if (now.capsules.size() != blend_from.capsules.size() || now.triangles.size() != blend_from.triangles.size()) { blend_left = 0; return; }
        const float u = 1.0f - static_cast<float>(blend_left) / static_cast<float>(kBlend), t = u * u * (3.0f - 2.0f * u);     /* smoothstep */
        blended.capsules.resize(now.capsules.size());
        blended.triangles.resize(now.triangles.size());
        for (size_t i = 0; i < now.capsules.size(); ++i) {
            const Sf2ModelCapsuleVisual &a = blend_from.capsules[i], &b = now.capsules[i];
            Sf2ModelCapsuleVisual &c = blended.capsules[i];
            c.p1 = mix(a.p1, b.p1, t);
            c.p2 = mix(a.p2, b.p2, t);
            c.midpoint = mix(a.midpoint, b.midpoint, t);
            c.length = mix(a.length, b.length, t);
            c.diameter = mix(a.diameter, b.diameter, t);
            const float turn = std::fmod(b.angle_deg - a.angle_deg + 540.0f, 360.0f) - 180.0f;
            c.angle_deg = a.angle_deg + turn * t;
        }
        for (size_t i = 0; i < now.triangles.size(); ++i)
            blended.triangles[i] = {mix(blend_from.triangles[i].x, now.triangles[i].x, t), mix(blend_from.triangles[i].y, now.triangles[i].y, t)};
        blending = true;
    }
    /* The place of NPivot at the start of the fight goes to (x, y) of the menu, 1.3 units of it for one of the fight. */
    void draw_standing(float x, float y, float shift) const {
        if (!standing || !arena.ready) return;
        if (ui::Look::counting) { ui::Look::word(arena.frames); ui::Look::all(x, y, shift); return; }
        constexpr float kScale = 1.3f * ui::kUnit;
        const Sf2Vec3 &from = battle_file->rules->start[0];
        const float left = x * ui::kUnit + shift, low = 240.0f - y * ui::kUnit;
        if (!ui::Screen::eye) {
            FigureMesh::clear();
            figures.make(0, skin.on ? skin.shape() : arena.session.fighters[0].runtime, blending ? blended : drawn_visuals(), kScale);
        }
        FigureMesh::draw(figures.of[0], kScale, kScale, left - from.x * kScale, low - from.y * kScale, 0xff000000u, ui::Screen::wide);
    }
    uint32_t variant = 1;                                   /* which Warrior of a Group stands here */
    static constexpr unsigned kOpponents = 8;
    uint32_t drawn[kOpponents]{};                           /* the Warriors the screen before the fight has shown, by the number of the opponent; 0: none */
    bool shows_next = false;                                /* somebody shows the row of the opponents before the next one (versus_screen.h) */
    FightCarry carry;
    bool waits = false;                                     /* for that row; go_on() ends it */
    void go_on(App &app) {
        waits = false;
        if (!next_enemy(app) && !arena.error) arena.fail(94u);
    }
    uint32_t enemy = 1, beaten = 0;                         /* number of the opponent; how many the player has beaten in a Survival */
    bool survival() const { return battle_file.get() && battle_file->enemies > 1u && battle_file->rules->rounds <= 1u; }

private:
    /* battle/<id>.sf2, or <id>.e<n>.v<n>.sf2 (tools/sf2_act_files.py). A Group draws one of its Warriors (0x4a26bd10). */
    bool load_variant(uint32_t variant) {
        char path[128];
        if (enemy == 1u && variant == 1u) std::snprintf(path, sizeof(path), "romfs:/battle/%s%s.sf2", assets.folder, id);
        else std::snprintf(path, sizeof(path), "romfs:/battle/%s%s.e%lu.v%lu.sf2", assets.folder, id, static_cast<unsigned long>(enemy), static_cast<unsigned long>(variant));
        std::snprintf(assets.opponent, sizeof(assets.opponent), "%.*s", static_cast<int>(std::strlen(path + 14) - 4u - std::strlen(assets.folder)), path + 14 + std::strlen(assets.folder));     /* after romfs:/battle/ and the folder, without .sf2 */
        battle_file.unload();
        this->variant = variant;
        return battle_file.load(path, "BTTL", kTableVersion);
    }
    bool load_enemy(App &app) {
        if (!load_variant(1u)) return false;
        if (const uint32_t n = battle_file->variants; n > 1u)
            if (const uint32_t one = enemy <= kOpponents && drawn[enemy - 1u] && drawn[enemy - 1u] <= n ? drawn[enemy - 1u] : 1u + static_cast<uint32_t>(svcGetSystemTick() >> 4) % n; one > 1u && !load_variant(one)) return false;
        arena.battle = battle_file.get();
        for (unsigned i = 0; i < 2; ++i) arena.names[i] = app.word(battle_file->names[i]);
        arena.voices[1] = app.voice_of(battle_file->faces[1]);      /* of the one who comes now, also inside of a fight (0x4a4138cc) */
        ui::frame_sync();
        hud.faces.destroy();
        char own[80];
        app.player_face(own, sizeof(own));
        return (is_dojo() || hud.faces.load(*battle_file, own)) && assets.choose(*battle_file);      /* no HUD in the dojo, and the bag has no portrait */
    }
    /* What the fight gives: the Reward for the level of the player; in a Survival for the number of the beaten. */
    void read_rewards(const App &app) {
        for (unsigned i = 0; i < 2; ++i) { arena.rewards[i] = battle_file->rewards[i]; arena.experience[i] = 0; }
        if (!of_act) return;
        const uint32_t node = sf2_stage_fight(&app.stages.tree, app.fight, nullptr);
        for (unsigned i = 0; node != SF2_TREE_NONE && i < 2; ++i) {
            Sf2StageReward r;
            if (sf2_stage_reward_mode(&app.stages.tree, node, reward_number(i), app.account.level, sf2_quests_eclipse(&app.account), &r)) { arena.rewards[i] = {r.money, r.prize_base}; arena.experience[i] = r.experience; }
        }
        if (node != SF2_TREE_NONE && special::edition(app.account)) {     /* special.h: the results show and the purse gets the larger prize */
            const unsigned act = special::act_of(app.stages.tree, app.fight);
            for (auto &r : arena.rewards) r.money = special::coins(r.money, act);
        }
        arena.coin_unit = sf2_account_unit(&app.account);
    }
    bool create(App &app, const FightCarry *carry) {
        read_rewards(app);
        end_rubies = -1;
        hud.icons.reset();
        arena.more = enemy < battle_file->enemies;
        arena.training = is_dojo();
        immortal = special::flag(app.account, special::kImmortal);
        weak = special::flag(app.account, special::kWeak);
        return arena.create(assets, carry);
    }
    /* 0x4a4138cc: the wins of the old opponent go to the new one; in a Survival those of the player begin again. */
    /* The old opponent leaves; what goes over to the next one stays here. */
    void end_enemy() {
        carry = FightCarry{};
        const bool run = survival();
        carry.number = arena.session.round.number + (run ? 1u : 0u);
        for (unsigned i = 0; i < 2; ++i) carry.wins[i] = run ? 0u : arena.session.round.wins[i];
        carry.health = arena.session.hurt[0].health;
        carry.score = arena.touches.scores[0];
        carry.score.combo = std::max(carry.score.combo, arena.touches.messages[0].best_combo);
        carry.perfect = arena.rounds.perfect;
        for (unsigned i = 0; i < 2; ++i) {
            carry.charge[i] = arena.session.hurt[i].magic;
            carry.magics[i] = arena.session.live[i]->move.model.producer.owner->model.bullets[0];
        }
        arena.destroy();
        ++enemy;
        beaten += run;
    }
    bool has_cooldown_ranged() const {
        if (is_dojo()) return false;
        if (!std::strcmp(assets.wearer.of(SF2_SLOT_RANGED, "SubType"), "Mine")) return true;
        const uint32_t row = sf2_item_row(assets.wearer.items, assets.wearer.item_of(SF2_SLOT_RANGED));
        const uint32_t list = row == SF2_TREE_NONE ? row : sf2_tree_child(assets.wearer.items, row, "Perks");
        for (uint32_t p = list == SF2_TREE_NONE ? list : sf2_tree_child(assets.wearer.items, list, "Perk"); p != SF2_TREE_NONE; p = sf2_tree_next(assets.wearer.items, p, "Perk"))
            if (!std::strcmp(sf2_tree_attribute_or(assets.wearer.items, p, "Name", ""), "PERK_MINE_PLAYER")) return true;
        return false;
    }
    bool next_enemy(App &app) {
        beat.forget();
        ++loads;
        if (survival() && !arm_for_round(app)) return false;
        if (!load_enemy(app)) return false;
        if (has_cooldown_ranged()) { if (!thrown.load()) GameFiles::forgive(); }
        else { thrown.destroy(); arena.thrown.begin(false, false); }
        return create(app, &carry);
    }
    /* A RandomRule of EachRound: another weapon against every opponent. The same one, or no such rule: nothing is loaded. */
    bool arm_for_round(App &app) {
        char given[SF2_SLOTS][SF2_NAME];
        uint32_t random = arena.drawn, own = 0;
        (void)sf2_fight_player_equip_owned(&app.stages.tree, &app.items.tree, app.fight, enemy - 1u, &random, given, &own, arena.eclipse, &app.account);
        assets.lot.round = enemy - 1u;
        if (!std::memcmp(given, assets.wearer.given, sizeof(given))) return true;
        std::memcpy(assets.wearer.given, given, sizeof(given));
        assets.wearer.own = own;
        return load_kit(app);
    }

public:
    uint32_t reward_number(unsigned victory) const { return survival() ? beaten + victory : victory; }
    /* The rubies of the end of the fight: the Bonus of the Reward of 1.9.38, in Special Edition those of 3.0.9 (special.h). */
    int32_t rubies(const App &app, bool won) const {
        if (!of_act) return 0;
        const uint32_t node = sf2_stage_fight(&app.stages.tree, app.fight, nullptr);
        if (node == SF2_TREE_NONE) return 0;
        Sf2StageReward reward;
        const int32_t bonus = sf2_stage_reward_mode(&app.stages.tree, node, reward_number(won), app.account.level, sf2_quests_eclipse(&app.account), &reward) ? reward.bonus : 0;
        if (!special::edition(app.account)) return bonus;
        return special::rubies(app.stages.tree, node, reward_number(won), won, app.account.level, bonus);
    }
    bool restart(App &app) {
        arena.destroy();
        heap_after_destroy = static_cast<uint32_t>(mallinfo().uordblks);
        if (enemy != 1u) { enemy = 1; beaten = 0; if (!arm_for_round(app) || !load_enemy(app)) return false; }
        beaten = 0;
        char tune[40];
        tune_of(battle_file->music, tune);
        /* 0x4a41509c starts the tune with the row of the opponents: here it plays since that screen and goes on. */
        if (!of_act && !std::strcmp(app.song, tune)) app.music.restart();
        else app.play_song(tune);
        cost.reset();
        beat.forget();
        ++loads;
        return create(app, nullptr);
    }
    static void tune_of(const char *file, char out[40]) {   /* romfs:/music/<name>.sf2 */
        const char *slash = file ? std::strrchr(file, '/') : nullptr;
        std::snprintf(out, 40, "%.*s", slash ? static_cast<int>(std::strlen(slash + 1) - 4u) : 0, slash ? slash + 1 : "");
    }

    bool immortal = false, weak = false;                    /* cheats, read when a fight or its next opponent begins */
    bool is_dojo() const { return !std::strcmp(id, "dojo") || !std::strcmp(id, "bag"); }
    void advance(App &app, const bool keys[2][kKeys], bool single) {
        const unsigned steps = beat.steps(C3D_FrameCounter(0), single);
        sf2_fight_meter.clock = [] { return static_cast<uint32_t>(svcGetSystemTick()); };
        const uint32_t body = sf2_fight_meter.body;
        for (unsigned step = 0; step < steps; ++step) {
            const uint64_t begun = svcGetSystemTick();
            arena.advance(keys, step + 1u == steps);
            cost.update(svcGetSystemTick() - begun);
            if (arena.ready) hud.icons.update(arena.session);
            if (!is_dojo() && arena.ready && arena.session.round.running && !arena.rounds.over) {   /* the cheats of the settings (special.h) */
                const auto keep = [&](unsigned i, float health) {
                    arena.session.hurt[i].health = health;
                    sf2_fight_set_health(&arena.session.live[i]->move.model.producer.owner->model, health);
                };
                if (immortal && arena.session.hurt[0].health < 1.0f) keep(0u, 1.0f);
                if (weak && arena.session.hurt[1].health > 0.01f) keep(1u, 0.01f);
            }
            if (!is_dojo() || !arena.ready) continue;       /* 0x4a40ab44: a fight of type 0 takes no health */
            for (unsigned i = 0; i < 2; ++i) {
                arena.session.hurt[i].health = 1.0f;
                sf2_fight_set_health(&arena.session.live[i]->move.model.producer.owner->model, 1.0f);
            }
            if (auto &r = arena.session.round; r.clock && r.rules) {     /* 0x4a4162c4: type 0 never ends a round, the time is not over */
                r.ticks = r.rules->seconds * 60 + 1;
                r.seconds = r.ticks / 60;
            }
        }
        cost.picture(sf2_fight_meter.body - body, arena.spent);
        if (!arena.ready || !arena.next) return;
        if (shows_next && enemy < battle_file->enemies && battle_file->rules->rounds <= 1u) waits = true;
        end_enemy();                                        /* before the row: its portraits have no room beside the figures of the arena on the Old 3DS */
        if (!waits) go_on(app);
    }

    bool over() const { return arena.ready && arena.rounds.over; }
    bool won() const { return over() && !arena.rounds.winner; }

    /* 0x4a414fb0: the fight of the dojo (type 0) begins at once, without ROUND and FIGHT. The frames of both labels pass here unseen. */
    void skip_label() {
        const bool nothing[2][kKeys] = {};
        for (unsigned i = 0; i < 400u && arena.ready && arena.session.round.label_shown; ++i) arena.advance(nothing);
    }

    /* bare: without the HUD, as in the dojo. */
    void draw(const App &app, float eye, bool overlay, uint32_t &capsules, uint32_t &triangles, bool bare = false) {
        if (ui::Look::counting) { ui::Look::word(arena.frames); ui::Look::all(eye); return; }        /* nothing here moves without the fight */
        const char *words[7];
        for (unsigned i = 0; i < 5; ++i) words[i] = app.word(kWordKeys[i]);
        words[5] = app.word(kStyleKeys[std::min<uint32_t>(5u, static_cast<uint32_t>(arena.touches.styles[0].best))]);
        words[6] = app.word("challenge_immunity");
        draw_arena_and_fighters(arena, location, sparks, figures, eye, overlay, capsules, triangles);
        if (!bare) draw_round(arena, hud, app.common, app.title, app.title, words);
        if (!bare && arena.rounds.over_frames && !arena.drops.open) {     /* show earned rubies under the total (both 1.9.38 bosses and Special Edition) */
            if (end_rubies < 0) end_rubies = rubies(app, won());
            Sf2FightResultRow total;
            sf2_fight_results_row(&arena.results, SF2_RESULT_TOTAL, &total);
            if (end_rubies > 0 && total.number_visible) {
                char text[24];
                std::snprintf(text, sizeof(text), "+%ld \xee\x80\x81", static_cast<long>(end_rubies));
                app.title.draw(ui::View{200.0f, 120.0f, kHudUnit}, text, SF2_RESULT_RIGHT + 40.0f, total.y - 100.0f, 80.0f, C2D_Color32(0x87, 0xee, 0xfa, 255), ui::kRight);
            }
        }
    }
    int32_t end_rubies = -1;                                /* the rubies the results show, worked out once */
};
