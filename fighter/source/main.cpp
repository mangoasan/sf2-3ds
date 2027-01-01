#include <3ds.h>
#include <citro2d.h>
#include "app.h"
#include "fight_screen.h"
#include "map_screen.h"
#include "shop_screen.h"
#include "versus_screen.h"
#include "windows.h"

/* Shadow Fight 2 1.9.38 on the 3DS: the screens of the game and the loop around them. One screen is in memory at a time; the loop
 * changes them in the dark between two pictures. Quests (sf2/quest.h) say what happens between the fights. With a file
 * sdmc:/3ds/sf2/test.txt the program starts at once in what it names, "fight" for the check of the fights
 * (tools/check-fighter-preview.py); then the player's progress is neither read nor written. */

struct FighterTelemetry {
    uint32_t magic, version, ready, fighter_count;
    uint32_t node_count_sum, edge_count_sum, capsule_count_sum, triangle_count_sum;
    uint32_t frames, recreate_count, sprite_creates, sprite_releases;
    uint32_t sprite_retained_sum, paused, controlled, held_keys;
    uint32_t p0_move, p1_move, moves_started, sounds;
    uint32_t active_attack_edges, pose_crc, random_state, heap_used, heap_after_destroy, error;
    uint32_t pack_bytes, block_bytes, linear_free;
    float slider, cpu_ms, gpu_ms, fight_ms, fight_ms_max;
    uint32_t rendered_capsules, rendered_triangles;
    int32_t p0_x, p1_x;
    uint32_t touches, last_touch;       /* attacker << 16 | target edge number */
    int32_t p0_facing, p1_facing;
    float p0_health, p1_health, last_damage;
    uint32_t hits, guarded, falling;    /* falling: bit per fighter */
    uint32_t stage, round, wins0, wins1;
    int32_t seconds;
    uint32_t label, slow, over;         /* label: shown one; over: 1 + winner */
    float start0, start1;               /* kRules, for the check of the build */
    uint32_t labels, slow_frames;       /* labels: bit per label ever shown */
    uint32_t brain, decisions, sparing; /* brain: the other fighter decides by itself */
    /* The whole loop, measured from one start to the next: period, the wait in
     * C3D_FrameBegin, the CPU time of drawing, the command buffer used. */
    float frame_ms, frame_ms_max, wait_ms, draw_ms, draw_ms_max, cmdbuf_usage, loops_per_second, top_ms, bottom_ms;
    uint32_t loops, slow_loops;         /* slow_loops: periods longer than 1.5 vertical blanks */
    uint32_t sound_backend;             /* SoundOutput::Backend: 0 none, 1 DSP, 2 CSND */
    uint32_t sound_played, sound_missing, sound_active, music;
    uint32_t columns, top_buffer;       /* of the top screen: 400 or 800; where its picture is */
    uint32_t flashes, leaves, taught;   /* hit flashes shown, living leaves, the six perk Moves of the player */
    uint32_t battle, battles;           /* the battle of kBattles that is fought, their number */
    uint32_t narrow;                    /* written by the check: 400 columns also with 3D off (Azahar shows no more) */
};
static_assert(sizeof(FighterTelemetry) == 348, "fighter RPC telemetry layout");

extern "C" {
volatile FighterTelemetry sf2_fighter_telemetry = {};
}

/* The menus, for the check of the build (tools/check-game-app.py). */
struct AppTelemetry {
    uint32_t magic, version, scene, wanted, window, frame, film_frame, film_late;
    uint32_t battles, chosen, level, fights, quests_started, quest_queue, unknown, dialogs;
    uint32_t save_state, save_writes, save_failures, linear_free, heap_used, scene_changes, tutorial, failed;
    int32_t money, bonus, experience, shop_row;
    float film_ms, frame_ms, slowest_ms, draw_ms;
    char focus[56], fight[56], dialog[64], language[8], last_unknown[64];
    int32_t player_x, enemy_x;                              /* of the open fight or the dojo */
    float player_health, enemy_health;
    uint32_t stage, over, touches, wins, losses, shop_state;        /* shop_state: ShopScreen::state() */
    char song[24], sound[24];                               /* that plays now; the last one a name was played for */
    uint32_t song_place, sounds;                            /* samples of the song that were heard; sounds played by name */
    float song_level, cpu_ms, layers;                       /* layers: how many times the menus have covered the top screen in this picture */
    uint32_t pictures;                                      /* of the top screen that were drawn */
    uint32_t cries[2], starved, shakes;                             /* sounds m_* and f_* of the Moves; how often the music had to wait for the card */
    float ring, charge;                                     /* percent of the ring of the magic, -1: none is shown; the charge of the player */
    uint32_t magics, bottoms, page;                         /* ready magic; pictures of the bottom screen that were drawn; of the results: 1 what has dropped, 2 the money */
    uint32_t bombs;                                         /* time bombs that have gone off in this fight */
    uint32_t perks[2];                                      /* perks with Triggers of the player and of the opponent */
    uint32_t video_free, outside;                /* free VRAM; bytes of the pictures of the location that found no room there */
};
static_assert(sizeof(AppTelemetry) == 544, "menu RPC telemetry layout");
extern "C" {
volatile AppTelemetry sf2_app_telemetry = {};
/* The check of the fights (tools/check-game-battles.py) writes a name here, "ZONE_1|Survival|1", and the map starts that fight.
 * "+" ends a fight with a victory, its Reward and its quests follow as always; "!" in a fight leaves the opponent almost no health and gives the player all of his; "%50" gives him half a charge of magic; "#" breaks the fight: tools/check-game-act1.py walks the story, not the fights. Nothing in the game writes here. */
volatile char sf2_app_request[56] = {};
}

/* The values of the quests are evaluated in nested calls with their words on the stack. */
extern "C" { u32 __stacksize__ = 128u * 1024u; extern u32 __ctru_heap_size; }

#include "wheel_screen.h"
#include "credits_screen.h"
#include "game.h"
#include "test_fight.h"

/* After the HOME menu or the sleep both screens are drawn anew. */
static volatile uint32_t wakes = 0;
/* HOME and the sleep: music and sounds wait (the DSP itself sleeps with the console); APTHOOK_ONEXIT marks the way out, on which nothing may wait
 * for the GPU. */
static void on_apt(APT_HookType what, void *context) {
    App &app = *static_cast<App *>(context);
    if (what == APTHOOK_ONRESTORE || what == APTHOOK_ONWAKEUP) wakes = wakes + 1u;
    if (what == APTHOOK_ONSUSPEND || what == APTHOOK_ONSLEEP) { app.music.pause(true); app.sound.pause(true); }
    if (what == APTHOOK_ONRESTORE || what == APTHOOK_ONWAKEUP) { app.music.pause(false); app.sound.pause(false); }
    if (what == APTHOOK_ONEXIT) ui::leaving = true;
}

int main() {
    gfxInitDefault();
    gfxSet3D(true);
    if (!C3D_Init(C3D_DEFAULT_CMDBUF_SIZE)) { gfxExit(); return 1; }
    if (!C2D_Init(8192)) { C3D_Fini(); gfxExit(); return 1; }
    C2D_Prepare();
    constexpr u32 kTransfer = GX_TRANSFER_FLIP_VERT(0) | GX_TRANSFER_OUT_TILED(0) | GX_TRANSFER_RAW_COPY(0) |
        GX_TRANSFER_IN_FORMAT(GX_TRANSFER_FMT_RGBA8) | GX_TRANSFER_OUT_FORMAT(GX_TRANSFER_FMT_RGB8) | GX_TRANSFER_SCALING(GX_TRANSFER_SCALE_NO);
    /* No target has a depth buffer: nothing here uses depth, and it would cost VRAM and the time of the GPU. */
    const auto target = [](int columns, gfxScreen_t screen, gfx3dSide_t side) {
        auto *t = C3D_RenderTargetCreate(240, columns, GPU_RB_RGBA8, C3D_DEPTHTYPE(-1));
        if (t) C3D_RenderTargetSetOutput(t, screen, side, kTransfer);
        return t;
    };
    C3D_DepthTest(false, GPU_ALWAYS, GPU_WRITE_COLOR);
    auto *left = target(400, GFX_TOP, GFX_LEFT);
    auto *right = target(400, GFX_TOP, GFX_RIGHT);
    auto *bottom = target(320, GFX_BOTTOM, GFX_LEFT);
    /* With 3D off the top screen shows 800 columns instead of 400 (not on the Old 2DS). */
    u8 has_wide = 0;
    if (R_SUCCEEDED(cfguInit())) {
        if (R_FAILED(CFGU_GetModelNintendo2DS(&has_wide))) has_wide = 0;
        cfguExit();
    }
    auto *wide = has_wide ? C3D_RenderTargetCreate(240, 800, GPU_RB_RGBA8, C3D_DEPTHTYPE(-1)) : nullptr;
    bool is_wide = false;
    constexpr unsigned kWideAfter = 15;         /* frames the slider rests at 0 before the 800 columns */
    unsigned flat = kWideAfter;
    hidSetRepeatParameters(18, 6);              /* once: it starts the count anew */
    if (!left || !right || !bottom) { C2D_Fini(); C3D_Fini(); gfxExit(); return 1; }

    static App app;
    static FightScreen fight;
    fight.assets.settle();
    static Game game(app, fight);
    static TestFight test(app, fight);
    static TableFile<AssetTables> assets_file;
    const Result romfs = romfsInit();
    GameFiles::choose_root();
    char mode[16] = "";
    if (FILE *f = std::fopen("sdmc:/3ds/sf2/test.txt", "rb")) {
        if (std::fscanf(f, "%15s", mode) != 1) mode[0] = 0;
        std::fclose(f);
    }
    const bool testing = !std::strcmp(mode, "fight");
    if (R_FAILED(romfs) && !GameFiles::outside()) GameFiles::fail("sdmc:/3ds/sf2/data/", "game data missing (run extractor)");
    const bool assets_ok = !*GameFiles::reason && assets_file.load("romfs:/game/assets.sf2", "ASST", kAssetTablesVersion);
    g_assets = assets_ok ? assets_file.get() : nullptr;
    app.sound_ready = assets_ok && app.sound.load();
    const bool tables = assets_ok && app.load_tables();
    if (tables) app.load_ratings();
    const bool again = tables && !testing && app.save.load(app.account, app.scratch);
    bool ok = assets_ok && app.sound_ready && tables && app.begin(again);
    if (ok) {
        const char *wanted_lang = app.account.language[0] ? app.account.language : "eng";
        ok = app.load_language(port_language(wanted_lang).code);
    }
    if (!ok) game.failed = true;
    else if (testing) game.failed = !test.start();
    else {
        game.begin_session();
        game.start();
    }

    aptHookCookie hook;
    aptHook(&hook, on_apt, &app);
    float cpu_ms = 0.0f, gpu_ms = 0.0f;
    unsigned frame = 0;
    /* GPU time of the last second: mean and worst. */
    float gpu_sum = 0.0f, gpu_worst = 0.0f, gpu_max = 0.0f;
    unsigned gpu_count = 0;
    bool drew = false;                                      /* the picture before this one gave the GPU something to do */
    Pace pace;
    uint32_t shown_changes = 0, shown_loads = 0, drawn_blank = 0;
    /* A picture of the menus that is the same as the one before is not drawn again: the screen keeps it. Two in a row are drawn, one for
     * each buffer of the screen. */
    struct Kept { uint32_t look = 0; unsigned same = 0; bool again(uint32_t now) { same = now == look ? same + 1u : 0u; look = now; return same >= 2u; } } top_kept, bottom_kept;

    bool from_home = true;                                  /* aptMainLoop() said no: closed from HOME */
    while (aptMainLoop()) {
        pace.start(svcGetSystemTick());
        if (game.scene_changes != shown_changes || fight.loads != shown_loads) {        /* the time of loading is not a slow picture */
            shown_changes = game.scene_changes;
            shown_loads = fight.loads;
            pace.reset();
            gpu_ms = gpu_max = gpu_sum = gpu_worst = 0.0f;
            gpu_count = 0;
        }
        TickCounter timer;
        osTickCounterStart(&timer);
        hidScanInput();
        ui::Input input;
        input.read();
        if ((input.held & (KEY_START | KEY_SELECT)) == (KEY_START | KEY_SELECT)) { from_home = false; break; }
        const bool shows_test = testing && !game.failed;
        if (shows_test) test.update(input, pace);
        else game.update(input);

        const float slider = osGet3DSliderState();
        const float depth = slider * 4.0f;
        auto &t = sf2_fighter_telemetry;
        if (shows_test) test.telemetry(slider);

        osTickCounterUpdate(&timer);
        cpu_ms = osTickCounterRead(&timer);

        const uint64_t wait_start = svcGetSystemTick();
        /* C3D_FRAME_SYNCDRAW waits for a blank that comes after the call, even when one has just passed: a loop of 17 ms then took 33. Here a picture
         * waits only for the GPU and for a blank since the last picture (60 a second at most). */
        if (!C3D_FrameBegin(0)) continue;
        while (!ui::leaving && C3D_FrameCounter(0) == drawn_blank) C3D_FrameSync();
        drawn_blank = C3D_FrameCounter(0);
        const uint64_t draw_start = svcGetSystemTick();
        pace.wait = Pace::ms(draw_start - wait_start);
        /* A picture without a drawing leaves C3D_GetDrawingTime() as it was (an empty queue calls nobody back): it cost the GPU nothing. */
        const float drawing = std::exchange(drew, false) ? C3D_GetDrawingTime() : 0.0f;
        gpu_sum += drawing;
        gpu_worst = std::max(gpu_worst, drawing);
        if (++gpu_count == 60u) {
            gpu_ms = gpu_sum / 60.0f;
            gpu_max = gpu_worst;
            gpu_sum = gpu_worst = 0.0f;
            gpu_count = 0;
        }

        flat = slider > 0.0f ? 0u : std::min(flat + 1u, kWideAfter);
        /* With 3D off always 800 columns, in the menus and in a fight: letters, thin edges and pictures are as sharp as the screen can show them. */
        const bool want_wide = wide && flat == kWideAfter && !sf2_fighter_telemetry.narrow;
        if (is_wide != want_wide) {
            /* A picture that was ready after the last VBlank is shown only at the next one. Until then the screen reads the
             * buffer this frame is drawn into, and would show 800 columns as 400 (twice as wide) or the other way round.
             * This is the only place where the mode of the screen changes, for every screen of the game. */
            gspWaitForVBlank0();
            is_wide = !is_wide;
            if (is_wide) gfxSet3D(false);
            gfxSetWide(is_wide);
            if (!is_wide) gfxSet3D(true);
            C3D_RenderTargetSetOutput(is_wide ? wide : left, GFX_TOP, GFX_LEFT, kTransfer);
        }
        uint32_t rendered_caps = 0, rendered_tris = 0;
        ui::Look::covered = 0.0f;
        bool draws_top = true;
        if (shows_test || game.moving()) (void)top_kept.again(top_kept.look + 1u);
        else draws_top = !top_kept.again(ui::Look::of([&] { ui::Look::all(depth, is_wide, wakes); game.draw_top(-depth, rendered_caps, rendered_tris); }));
        sf2_app_telemetry.pictures = sf2_app_telemetry.pictures + draws_top;
        drew = draws_top;
        for (int eye = 0; draws_top && eye < (slider > 0.0f ? 2 : 1); ++eye) {
            auto *const to = is_wide ? wide : eye ? right : left;
            C3D_RenderTargetClear(to, C3D_CLEAR_COLOR, 0x000000ffu, 0);
            ui::Screen::begin(to, is_wide, static_cast<unsigned>(eye));
            if (shows_test) fight.draw(app, eye ? depth : -depth, test.overlay, rendered_caps, rendered_tris);
            else game.draw_top(eye ? depth : -depth, rendered_caps, rendered_tris);
        }
        if (draws_top) sf2_app_telemetry.layers = ui::Look::covered;
        t.rendered_capsules = rendered_caps;
        t.rendered_triangles = rendered_tris;
        const uint64_t bottom_start = svcGetSystemTick();
        pace.top = Pace::ms(bottom_start - draw_start);

        /* The bottom screen of a fight changes 15 times a second and is drawn as often; between, it keeps its picture. */
        const unsigned every = shows_test || (app.scene == Scene::Fight && !game.failed && !game.ring_moves()) ? 4u : 2u;
        if (!shows_test && frame % 30u == 0u)
            app.performance = {app.performance.shown, is_wide, pace.per_second, pace.period, pace.period_max, cpu_ms, gpu_ms, gpu_max, slider, pace.slow, linearSpaceFree(),
                               vramSpaceFree(), fight.location.outside, pace.draw};
        if (frame % every == 0u && (shows_test || game.failed || !bottom_kept.again(ui::Look::of([&] { ui::Look::all(wakes); game.draw_bottom(); })))) {
            FigureMesh::clear_sectors();
            C3D_RenderTargetClear(bottom, C3D_CLEAR_COLOR, 0x161b23ffu, 0);
            sf2_app_telemetry.bottoms = sf2_app_telemetry.bottoms + 1u;
            drew = true;
            C2D_SceneBegin(bottom);
            C2D_ViewReset();
            if (shows_test) test.draw_bottom(pace, cpu_ms, gpu_ms, gpu_max, slider, is_wide);
            else game.draw_bottom();
        }

        const float cmdbuf = C3D_GetCmdBufUsage();
        pace.bottom = Pace::ms(svcGetSystemTick() - bottom_start);
        /* The GPU begins here and ends with the copy into the buffer that the last picture leaves when the screen takes that one. */
        const uint64_t drawn = svcGetSystemTick();
        while (!ui::leaving && (gspIsPresentPending(GSP_SCREEN_TOP) || gspIsPresentPending(GSP_SCREEN_BOTTOM))) C3D_FrameSync();
        const uint64_t taken = svcGetSystemTick();
        pace.wait += Pace::ms(taken - drawn);
        C3D_FrameEnd(0);
        pace.draw = Pace::ms(svcGetSystemTick() - draw_start - (taken - drawn));
        pace.draw_max = std::max(pace.draw_max, pace.draw);
        t.cpu_ms = cpu_ms;
        t.gpu_ms = gpu_ms;
        t.frame_ms = pace.period;
        t.frame_ms_max = pace.period_max;
        t.wait_ms = pace.wait;
        t.draw_ms = pace.draw;
        t.draw_ms_max = pace.draw_max;
        t.cmdbuf_usage = cmdbuf;
        t.loops_per_second = pace.per_second;
        t.loops = pace.loops;
        t.slow_loops = pace.slow;
        t.sound_backend = app.sound.kind();
        t.sound_played = app.sound.played;
        t.sound_missing = app.sound.missing;
        t.sound_active = app.sound.active();
        t.music = app.music.playing() ? 1u : 0u;
        t.columns = is_wide ? 800u : 400u;
        t.top_buffer = reinterpret_cast<uint32_t>(gfxGetFramebuffer(GFX_TOP, GFX_LEFT, nullptr, nullptr));
        t.top_ms = pace.top;
        t.bottom_ms = pace.bottom;
        game.telemetry(sf2_app_telemetry);
        sf2_app_telemetry.frame_ms = pace.period;
        sf2_app_telemetry.slowest_ms = pace.period_max;
        sf2_app_telemetry.draw_ms = pace.draw;
        sf2_app_telemetry.cpu_ms = cpu_ms;
        ++frame;
    }

    aptUnhook(&hook);
    if (from_home) ui::leaving = true;                      /* no ui::frame_sync() and no VBlank from here on */
    app.music.destroy();                                    /* its thread first, then the DSP, then the pictures */
    app.sound.destroy();
    game.destroy();
    fight.close(app);
    fight.drop_kit();
    FigureMesh::destroy();
    app.common.destroy();
    app.text.destroy();
    app.title.destroy();
    app.numbers.destroy();
    app.level.destroy();
    if (R_SUCCEEDED(romfs)) romfsExit();
    C2D_Fini();
    C3D_Fini();
    gfxExit();
    return 0;
}
