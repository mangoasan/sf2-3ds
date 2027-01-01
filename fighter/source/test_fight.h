#pragma once

/* One fight after another without the game around them, for the check of the fights: the telemetry, the buttons and the panel are
 * those tools/check-fighter-preview.py works with. Included by main.cpp. */
namespace {
constexpr uint32_t kMagic = 0x46324653u; /* 'SF2F' */
constexpr uint32_t kVersion = 12u;

/* The whole loop: what the player sees. The vertical blank is 59.83 Hz. */
struct Pace {
    uint64_t last = 0, window = 0;
    uint32_t window_loops = 0, loops = 0, slow = 0;
    float period = 0.0f, period_max = 0.0f, wait = 0.0f, draw = 0.0f, draw_max = 0.0f, per_second = 0.0f, top = 0.0f, bottom = 0.0f;
    static float ms(uint64_t ticks) { return static_cast<float>(static_cast<double>(ticks) / CPU_TICKS_PER_MSEC); }
    void start(uint64_t now) {
        if (last) {
            period = ms(now - last);
            period_max = std::max(period_max, period);
            if (period > 1.5f * 1000.0f / 59.83f) ++slow;
            ++loops;
        }
        last = now;
        if (!window) window = now;
        ++window_loops;
        if (now - window >= static_cast<uint64_t>(SYSCLOCK_ARM11)) {
            per_second = static_cast<float>(static_cast<double>(window_loops - 1u) * SYSCLOCK_ARM11 / static_cast<double>(now - window));
            window = now;
            window_loops = 1;
        }
    }
    void reset() { period_max = 0.0f; draw_max = 0.0f; slow = 0; }
};

class TestFight {
    static constexpr unsigned kMost = 64;
    App &app;
    FightScreen &screen;
    char ids[kMost][SF2_NAME]{};
    uint32_t battle_count = 0, battle = 0, recreate_count = 0;
    bool paused = false;
    u32 held_mask = 0;
    bool keys[2][kKeys] = {};
    C2D_TextBuf still_buffer = nullptr, panel_buffer = nullptr;
    C2D_Text title{}, help{};
    /* The system font keeps its glyphs on many sheets: every change of sheet ends a GPU draw. Sorted glyphs change sheet once per
     * sheet. The lines of the bottom screen are read again 15 times a second and drawn then. */
    struct PanelLine { C2D_Text parsed; float x, y, scale; u32 color; } panel[12]{};
    unsigned panel_count = 0;

    void text(const char *label, float x, float y, float scale, u32 color) {
        if (panel_count == sizeof(panel) / sizeof(panel[0])) return;
        PanelLine &out = panel[panel_count];
        if (!C2D_TextParse(&out.parsed, panel_buffer, label)) return;
        C2D_TextOptimize(&out.parsed);
        out.x = x;
        out.y = y;
        out.scale = scale;
        out.color = color;
        ++panel_count;
    }

public:
    bool overlay = false;

    TestFight(App &a, FightScreen &f) : app(a), screen(f) {}

    bool start() {
        TreeFile list;
        if (!list.load("romfs:/battles.sf2")) return false;
        for (uint32_t b = sf2_tree_child(&list.tree, 0, "Battle"); b != SF2_TREE_NONE && battle_count < kMost; b = sf2_tree_next(&list.tree, b, "Battle"))
            if (sf2_tree_attribute(&list.tree, b, "Test")) std::snprintf(ids[battle_count++], SF2_NAME, "%s", sf2_tree_attribute_or(&list.tree, b, "Id", ""));
        still_buffer = C2D_TextBufNew(512);
        panel_buffer = C2D_TextBufNew(1024);
        C2D_TextParse(&title, still_buffer, "SF2 1.9.38 / THE OPPONENT FIGHTS BACK");
        C2D_TextParse(&help, still_buffer,
                      "Circle / D-pad: move, jump, crouch\n"
                      "A: punch  B: kick  X: magic  Y: ranged\n"
                      "R: switch fighter (paused: one frame)\n"
                      "Touch: opponent AI on / off   L: skeleton\n"
                      "Start: pause  Select: restart  both: exit\n"
                      "Touch here: next battle     Here: perk moves");
        C2D_TextOptimize(&title);
        C2D_TextOptimize(&help);
        sf2_fighter_telemetry.magic = kMagic;
        sf2_fighter_telemetry.version = kVersion;
        /* Startup self-check: create, destroy, create again. */
        screen.of_act = false;
        if (!battle_count || !screen.open(app, ids[0]) || !screen.restart(app)) return false;
        app.play("gong");
        recreate_count = 1u;
        return true;
    }

    void update(const ui::Input &in, Pace &pace) {
        Arena &arena = screen.arena;
        const u32 pressed = in.down, held = in.held;
        const auto rebuild = [&]() { const bool ok = screen.restart(app); if (ok) app.play("gong"); return ok; };
        if (pressed & KEY_START) {
            paused = !paused;
            app.sound.pause(paused);
            app.music.pause(paused);
        }
        if (pressed & KEY_L) overlay = !overlay;
        /* 0x4a36a568: the first press shows the whole prize, the next one closes the dialog. */
        const bool press = arena.ready && arena.rounds.over_frames > kEndFrames && (pressed & KEY_A);
        const bool again = press && arena.results.finished;
        if (press && !again) sf2_fight_results_finish(&arena.results);
        if (((pressed & KEY_SELECT) || again) && screen.assets.pack && rebuild()) {
            ++recreate_count;
            pace.reset();
        }
        const unsigned before = arena.controlled;
        if (!paused && (pressed & KEY_R)) arena.controlled ^= 1u;
        const bool below = !paused && in.touched && in.touch_y >= kLessonTop;
        const bool lesson = below && in.touch_x >= 160.0f, next = below && !lesson;
        const bool touched = !paused && in.touched && !below;
        if (next && screen.assets.pack) {
            battle = (battle + 1u) % battle_count;
            if (screen.open(app, ids[battle])) {
                app.play("gong");
                ++recreate_count;
                pace = Pace{};
            }
        }
        if (touched) arena.brain = !arena.brain;
        if (lesson) {                           /* the Moves belong to the loadout: a new fight */
            arena.taught = !arena.taught;
            if (screen.assets.pack && rebuild()) ++recreate_count;
        }
        if (arena.ready && (touched || before != arena.controlled)) arena.share_brains();
        std::memset(keys, 0, sizeof(keys));
        read_keys(held, keys[arena.controlled]);
        held_mask = 0;
        for (unsigned key = 1; key < kKeys; ++key) held_mask |= keys[arena.controlled][key] ? 1u << key : 0u;
        if (arena.ready && (!paused || (pressed & KEY_R))) screen.advance(app, keys, paused);
    }

    void telemetry(float slider) {
        Arena &arena = screen.arena;
        const Assets &assets = screen.assets;
        const FightScene &location = screen.location;
        const unsigned controlled = arena.controlled;
        auto &t = sf2_fighter_telemetry;
        t.ready = arena.ready ? 1u : 0u;
        t.fighter_count = 2u;
        uint32_t crc = 0xffffffffu, nodes = 0, edges = 0, capsules = 0, triangles = 0, retained = 0, attack_edges = 0;
        if (arena.ready) {
            for (const auto &f : arena.session.fighters) {
                for (uint32_t i = 0; i < f.runtime.node_count; i += 7u)
                    crc = crc_update(crc, &f.runtime.nodes[i].position, sizeof(Sf2Vec3));
                nodes += f.runtime.node_count;
                edges += f.runtime.edge_count;
                capsules += f.runtime.capsule_count;
                triangles += f.runtime.triangle_count;
                retained += f.runtime.pixel_sprite_retained;
                attack_edges += f.model.animation.loop.attacking_count;
            }
            const auto &r0 = arena.session.fighters[0].runtime, &r1 = arena.session.fighters[1].runtime;
            t.p0_x = static_cast<int32_t>(r0.nodes[r0.primary_node].position.x);
            t.p1_x = static_cast<int32_t>(r1.nodes[r1.primary_node].position.x);
            t.random_state = arena.session.manager.random_state;
            t.p0_facing = arena.session.live[0]->animation.loop.wall.facing;
            t.p1_facing = arena.session.live[1]->animation.loop.wall.facing;
            t.p0_health = arena.session.hurt[0].health;
            t.p1_health = arena.session.hurt[1].health;
            t.falling = (arena.session.live[0]->state.gates.physics_active ? 1u : 0u) |
                (arena.session.live[1]->state.gates.physics_active ? 2u : 0u);
        }
        t.node_count_sum = nodes;
        t.edge_count_sum = edges;
        t.capsule_count_sum = capsules;
        t.triangle_count_sum = triangles;
        t.frames = arena.frames;
        t.recreate_count = recreate_count;
        t.sprite_creates = arena.sprites[0].creates + arena.sprites[1].creates;
        t.sprite_releases = arena.sprites[0].releases + arena.sprites[1].releases;
        t.sprite_retained_sum = retained;
        t.paused = paused ? 1u : 0u;
        t.controlled = controlled;
        t.held_keys = held_mask;
        t.p0_move = arena.move_number(0);
        t.p1_move = arena.move_number(1);
        t.moves_started = arena.started;
        t.sounds = arena.sounds.count;
        t.touches = arena.touches.count;
        t.last_touch = arena.touches.last_number;
        t.hits = arena.touches.hits;
        t.guarded = arena.touches.guarded;
        t.last_damage = arena.touches.damage;
        t.stage = arena.session.fight.round_stage;
        t.round = arena.session.round.number;
        t.wins0 = arena.session.round.wins[0];
        t.wins1 = arena.session.round.wins[1];
        t.seconds = arena.session.round.seconds;
        t.label = arena.session.round.label_shown ? arena.session.round.label : 0u;
        t.slow = arena.session.round.slow;
        t.over = arena.rounds.over ? 1u + arena.rounds.winner : 0u;
        t.start0 = arena.battle->rules->start[0].x;
        t.start1 = arena.battle->rules->start[1].x;
        t.battle = battle;
        t.battles = battle_count;
        t.labels = arena.rounds.labels;
        t.slow_frames = arena.rounds.slow_frames;
        t.brain = arena.brain ? 1u : 0u;
        t.decisions = arena.session.ai.decisions;
        t.sparing = arena.sparing;
        t.active_attack_edges = attack_edges;
        t.flashes = arena.touches.flashes;
        t.leaves = location.living();
        t.taught = arena.taught ? 1u : 0u;
        t.pose_crc = ~crc;
        t.heap_used = static_cast<uint32_t>(mallinfo().uordblks);
        t.heap_after_destroy = screen.heap_after_destroy;
        t.error = assets.error ? assets.error : arena.error;
        t.pack_bytes = static_cast<uint32_t>(assets.file.size());
        t.block_bytes = static_cast<uint32_t>(arena.block_size);
        t.linear_free = linearSpaceFree();
        t.slider = slider;
        t.fight_ms = screen.cost.one;
        t.fight_ms_max = screen.cost.worst;

    }

    void draw_bottom(const Pace &pace, float cpu_ms, float gpu_ms, float gpu_max, float slider, bool is_wide) {
        const Arena &arena = screen.arena;
        auto &t = sf2_fighter_telemetry;
        const unsigned controlled = arena.controlled;
        const u32 paper = C2D_Color32(232, 236, 240, 255);
        const u32 muted = C2D_Color32(158, 177, 195, 255);
            C2D_TextBufClear(panel_buffer);
            panel_count = 0;
            const u32 ok_col = arena.ready ? C2D_Color32(117, 221, 159, 255) : C2D_Color32(255, 107, 107, 255);
            char line[160], name[2][56];
            arena.move_name(0, name[0], sizeof(name[0]));
            arena.move_name(1, name[1], sizeof(name[1]));
            const char *const other = arena.brain ? "AI " : "-- ";
            std::snprintf(line, sizeof(line), "%sShadow%s: %s", controlled ? other : "> ", arena.taught ? " +perks" : "", name[0]);
            text(line, 10.0f, 28.0f, 0.42f, ok_col);
            std::snprintf(line, sizeof(line), "%s%s: %s", controlled ? "> " : other, arena.names[1], name[1]);
            text(line, 10.0f, 44.0f, 0.42f, ok_col);
            static const char *const directions[9] = {"-", "up", "up-right", "right", "down-right", "down", "down-left", "left", "up-left"};
            unsigned direction = 0;
            for (unsigned key = 1; key < 9; ++key) if (keys[controlled][key]) direction = key;
            std::snprintf(line, sizeof(line), "Keys: %s %s%s%s%s / %s: %s", directions[direction], keys[controlled][13] ? "PUNCH " : "",
                          keys[controlled][14] ? "KICK " : "", keys[controlled][16] ? "MAGIC " : "",
                          keys[controlled][15] ? "RANGED " : "", app.sound.name(), arena.sounds.last);
            text(line, 10.0f, 64.0f, 0.35f, muted);
            std::snprintf(line, sizeof(line), "%s frame %lu / Moves %lu / sounds %lu / error %lu", paused ? "PAUSED" : "Running",
                          static_cast<unsigned long>(arena.frames), static_cast<unsigned long>(arena.started),
                          static_cast<unsigned long>(arena.sounds.count), static_cast<unsigned long>(t.error));
            text(line, 10.0f, 80.0f, 0.35f, muted);
            std::snprintf(line, sizeof(line), "Fight %.2f ms (max %.2f) / CPU %.2f / GPU %.2f (max %.2f)", screen.cost.one, screen.cost.worst, cpu_ms, gpu_ms, gpu_max);
            text(line, 10.0f, 92.0f, 0.35f, muted);
            std::snprintf(line, sizeof(line), "%.1f/s frame %.1f max %.1f slow %lu draw %.1f+%.1f max %.1f wait %.1f",
                          pace.per_second, pace.period, pace.period_max, static_cast<unsigned long>(pace.slow), pace.top, pace.bottom,
                          pace.draw_max, pace.wait);
            text(line, 10.0f, 103.0f, 0.35f, pace.per_second < 57.0f && pace.loops > 60u ? C2D_Color32(255, 190, 90, 255) : muted);
            std::snprintf(line, sizeof(line), "Heap %lu KiB: Moves %lu, fight %lu / %s %.0f%%",
                          static_cast<unsigned long>(t.heap_used / 1024u), static_cast<unsigned long>(t.pack_bytes / 1024u),
                          static_cast<unsigned long>(t.block_bytes / 1024u), is_wide ? "800 columns, 3D" : "3D", slider * 100.0f);
            text(line, 10.0f, 115.0f, 0.35f, muted);
            std::snprintf(line, sizeof(line), "Hit %lu: %s / %s", static_cast<unsigned long>(arena.touches.hits), arena.touches.last,
                          arena.touches.result);
            text(line, 10.0f, 128.0f, 0.36f, ok_col);
            static const char *const stages[4] = {"wait", "stances", "FIGHT", "end"};
            const bool over = arena.ready && arena.rounds.over;
            std::snprintf(line, sizeof(line), "Round %lu, %s%s / health %.0f%% : %.0f%%%s", static_cast<unsigned long>(t.round),
                          stages[t.stage & 3u], t.slow ? " SLOW" : "", arena.ready ? 100.0f * arena.session.hurt[0].health : 0.0f,
                          arena.ready ? 100.0f * arena.session.hurt[1].health : 0.0f, over ? "  A: again" : "");
            text(line, 10.0f, 142.0f, 0.40f, over ? C2D_Color32(255, 190, 90, 255) : ok_col);
        C2D_DrawText(&title, C2D_WithColor, 10.0f, 8.0f, 0.0f, 0.42f, 0.42f, paper);
        for (unsigned i = 0; i < panel_count; ++i)
            C2D_DrawText(&panel[i].parsed, C2D_WithColor, panel[i].x, panel[i].y, 0.0f, panel[i].scale, panel[i].scale, panel[i].color);
        C2D_DrawText(&help, C2D_WithColor, 10.0f, 160.0f, 0.0f, 0.36f, 0.36f, paper);
    }
};
} // namespace
