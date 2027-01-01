#pragma once
#include <sys/stat.h>
#include <utility>
#include "film_player.h"
#include "sf2/ascension.h"
#include "sf2/achievements.h"
#include "sf2/difficulty.h"
#include "sf2/forge.h"
#include "sf2/quest.h"
#include "sf2/shop.h"
#include "sound_output.h"
#include "special.h"
#include "port_strings.h"
#include "ui.h"

/* What lives between the screens: the words and the pictures of every menu, the player with the save file, the quests, the sound. */
enum class Scene : uint32_t { None, Logo, Film, Dojo, Map, Fight, Shop, Profile, Versus, Wheel, Credits };
inline const char *scene_name(Scene s) {                    /* 0x4a51cd98: for the quests the dojo is a fight */
    static const char *const names[] = {"Loader", "Loader", "Loader", "Fight", "Map", "Fight", "Shop", "Profile", "Fight", "Map", "Loader"};
    return names[static_cast<uint32_t>(s)];
}

/* sdmc:/3ds/sf2/save.sf2. The new file is written beside the old one and takes its place only when it is whole; the old one stays
 * as save.bak and is read when the first cannot be. */
class SaveFile {
    static constexpr const char *kFolder = "sdmc:/3ds/sf2", *kMain = "sdmc:/3ds/sf2/save.sf2", *kBack = "sdmc:/3ds/sf2/save.bak", *kNew = "sdmc:/3ds/sf2/save.new";
    std::vector<uint8_t> data;

    bool read(const char *path, Sf2Account &account, Sf2Account &scratch) {
        FILE *f = std::fopen(path, "rb");
        if (!f) return false;
        found = true;
        data.resize(SF2_SAVE_LARGEST);
        const size_t n = std::fread(data.data(), 1, data.size(), f);
        std::fclose(f);
        return sf2_account_read(&account, &scratch, data.data(), n) == SF2_DATA_OK;
    }

public:
    enum State : uint32_t { kNewGame, kRead, kBackup, kDamaged };
    State state = kNewGame;
    bool found = false;
    uint32_t writes = 0, failures = 0;

    bool load(Sf2Account &account, Sf2Account &scratch) {
        found = false;
        state = read(kMain, account, scratch) ? kRead : read(kBack, account, scratch) ? kBackup : found ? kDamaged : kNewGame;
        std::vector<uint8_t>().swap(data);
        return state == kRead || state == kBackup;
    }
    bool write(const Sf2Account &account) {
        data.resize(SF2_SAVE_LARGEST);
        const size_t n = sf2_account_write(&account, data.data(), data.size());
        mkdir("sdmc:/3ds", 0777);
        mkdir(kFolder, 0777);
        FILE *f = n ? std::fopen(kNew, "wb") : nullptr;
        bool ok = f && std::fwrite(data.data(), 1, n, f) == n;
        if (f) ok = !std::fclose(f) && ok;
        std::vector<uint8_t>().swap(data);
        if (ok) {
            std::remove(kBack);
            std::rename(kMain, kBack);                      /* fails for the first save */
            ok = !std::rename(kNew, kMain);
        }
        ok ? ++writes : ++failures;
        return ok;
    }
    void forget() { std::remove(kMain); std::remove(kBack); }
};

/* A window of words: from a quest or from the tutorial. */
struct DialogSpec {
    enum Type { kRegular, kThree, kMultiline, kNoAvatar, kNotification } type = kRegular;
    struct Button { bool there = false; char text[96] = ""; enum Colour { kBeigeButton, kGreenButton, kRedButton } colour = kBeigeButton; } buttons[3];     /* SF2_BUTTON_* */
    static constexpr unsigned kLines = 6;
    char title[96] = "", image[48] = "", lines[kLines][640]{}, more[kLines][48]{};
    bool big[kLines]{};                                     /* FontName carterOneLevel: the star and the number of a new level */
    unsigned count = 0;
    char check[96] = "";                                    /* CheckBox */
    bool checked = false;
};

/* Numbers of the loop, on the bottom screen when the player asks for them. */
struct Performance {
    bool shown = false, wide = false;
    float per_second = 0.0f, frame = 0.0f, worst = 0.0f, cpu = 0.0f, gpu = 0.0f, gpu_worst = 0.0f, slider = 0.0f;
    uint32_t slow = 0, free = 0;
    uint32_t video = 0, outside = 0;                        /* free VRAM, and bytes of the pictures of the location that lie in the slow memory */
    float draw = 0.0f;                                      /* CPU time of making the picture: with the one of the GPU it must fit into a frame */
};

struct App {
    Performance performance;
    /* files that stay in memory */
    ui::Atlas common;
    ui::Font text, title, numbers, level;                   /* sakkal of the language (two sizes), sakkalStrict, carterOneLevel */
    DataFile word_file;
    Sf2Words words{};
    TreeFile stages, items, progress, user, settings, perks, fight_perks, moves, voices, ratings, achievements, forge, quest_files[SF2_QUEST_FILES];
    Sf2Difficulty difficulty{};
    bool rated = false;                                     /* the file of the ratings is here */
    Sf2Feats feats{};                                       /* achievements */
    bool feats_ready = false;
    unsigned rewards_waiting = 0, perks_waiting = 0;        /* the numbers of the red circles: notices.h */
    unsigned quest_file_count = 0;
    char language[8] = "";

    Sf2Account account{}, scratch{};
    Sf2Quests quests{};
    SaveFile save;
    SoundOutput sound;
    MusicOutput music;
    char song[40] = "";                                     /* that plays now */
    char song_next[40] = "";                                /* that comes when this one has faded */
    unsigned song_fade = 0, song_fading = 0;                /* frames */
    char last_sound[24] = "";
    uint32_t sounds_played = 0;
    bool sound_ready = false, dirty = false;

    /* what was asked for, done by the loop between two frames */
    Scene scene = Scene::None, wanted = Scene::None;
    char shop_tab[16] = "", shop_item[SF2_NAME] = "", fight[SF2_NAME] = "";
    bool map_moved = false;
    uint32_t map_frames = 0;
    /* ShowMapButton/HideMapButton of the quests (the sun and the eclipse, docs/ECLIPSE_PLAN.md): not saved, SessionStart shows them anew. */
    struct MapButton { char name[SF2_NAME]; char image[32]; float x, y; };
    static constexpr unsigned kMapButtons = 4;
    MapButton map_buttons[kMapButtons]{};
    unsigned map_button_count = 0;
    const MapButton *map_button(const char *name) const {
        for (unsigned i = 0; i < map_button_count; ++i) if (!std::strcmp(map_buttons[i].name, name)) return &map_buttons[i];
        return nullptr;
    }
    char last_unknown[64] = "";
    uint32_t unknown_count = 0;

    /* The purse and the prices are kept in the old coins: what is drawn is divided by this (sf2/account.h). */
    int64_t coins(int64_t old) const { return old / sf2_account_unit(&account); }
    void look_at_coins() const {
        const char *icon = sf2_account_variable(&account, "CoinIcon");
        ui::coin_picture = icon && !std::strcmp(icon, "platinum.png") ? "platinum" : icon && !std::strcmp(icon, "credit.png") ? "credit" : "gold";
    }
    const PortLanguage &lang() const { return port_language(language); }
    const char *port_word(PortText id) const { return port_text(language, id); }
    const char *word(const char *key) const {
        const char *w = key && *key ? sf2_words_find(&words, key) : nullptr;
        if (w && *w == '%' && w[1]) if (const char *other = sf2_words_find(&words, w + 1)) return other;   /* a perk that is a Move has the name of it */
        return w ? w : key ? key : "";
    }

    /* key{parameter}{parameter}: the word with {0} and {image0} replaced (0x4a2242bc); a picture becomes one character of ui::kInline. */
    void phrase(const char *source, char *out, size_t size, unsigned depth = 0) {
        char key[SF2_QUEST_TEXT], parameters[4][SF2_QUEST_TEXT]{};
        bool pictures[4]{};
        unsigned count = 0;
        size_t n = 0;
        const char *p = source;
        while (*p && *p != '{' && n + 1u < sizeof(key)) key[n++] = *p++;
        key[n] = 0;
        while (*p == '{' && count < 4u) {
            char one[SF2_QUEST_TEXT];
            unsigned braces = 0;
            n = 0;
            ++p;
            while (*p && (*p != '}' || braces)) {
                if (*p == '(' || *p == '{') ++braces;
                if ((*p == ')' || *p == '}') && braces) --braces;
                if (n + 1u < sizeof(one)) one[n++] = *p;
                ++p;
            }
            if (*p) ++p;
            one[n] = 0;
            pictures[count] = n > 4u && !std::strcmp(one + n - 4u, ".png");
            sf2_quest_string(&quests, one, parameters[count], sizeof(parameters[0]));
            ++count;
        }
        char first[SF2_QUEST_TEXT];
        sf2_quest_string(&quests, key, first, sizeof(first));
        const char *w = word(first);
        n = 0;
        const auto add = [&](const char *s) { while (*s && n + 1u < size) out[n++] = *s++; };
        while (*w && n + 1u < size) {
            if (w[0] == '%' && w[1] == '%') { out[n++] = '%'; w += 2; continue; }   /* %% is one sign */
            const bool nested = w[0] == '%' && w[1] == '{';
            const char *brace = nested ? w + 1 : w;
            if (*brace != '{') { out[n++] = *w++; continue; }
            const char *q = brace + 1;
            const bool picture = !nested && !std::strncmp(q, "image", 5);
            if (picture) q += 5;
            const unsigned number = static_cast<unsigned>(*q - '0');
            if (number < 4u && q[1] == '}') {
                if (!picture && number < count && !pictures[number]) {
                    const char *arg = parameters[number] + (parameters[number][0] == '%' && parameters[number][1]);
                    if (nested && depth < 3u) {
                        char inner[sizeof(DialogSpec::lines[0])];                /* a whole sentence: the rule of a fight in the words of the Ancient */
                        phrase(arg, inner, sizeof(inner), depth + 1u);
                        add(inner);
                    } else add(word(arg));                  /* %KEY: the word of another key */
                }
                if (picture && number < count && pictures[number])
                    for (unsigned i = 0; i < ui::kInlineCount; ++i) {
                        const char *slash = std::strrchr(parameters[number], '/');
                        const char *file = slash ? slash + 1 : parameters[number];
                        const size_t length = std::strlen(ui::kInlineNames[i]);
                        if (std::strncmp(file, ui::kInlineNames[i], length) || file[length] != '.') continue;
                        const char mark[4] = {'\xee', '\x80', static_cast<char>(0x80 + i), 0};       /* U+E000 + i */
                        add(mark);
                    }
                w = q + 2;
            } else out[n++] = *w++;
        }
        out[n] = 0;
    }

    void play(const char *name) {
        std::snprintf(last_sound, sizeof(last_sound), "%s", name);
        ++sounds_played;
        if (account.sound && sound_ready) sound.play_name(name);
    }
    /* At once (0x4a22e204: the old one is cut). The one that plays already goes on. */
    void play_song(const char *name) {
        if (!account.music || sound.kind() != SoundOutput::kDsp) name = "";
        if (song_fading) {
            song_fading = 0;
            music.volume(1.0f);
        }
        if (!std::strcmp(song, name)) return;
        music.destroy();
        std::snprintf(song, sizeof(song), "%s", name);
        if (!*song) return;
        name = song;
        char path[64];
        std::snprintf(path, sizeof(path), "romfs:/music/%s.sf2", name);
        music.start(path);
    }

    /* The tune that plays goes silent in so many frames; then name comes, "" for silence. */
    void fade_song(const char *name, unsigned frames) {
        if (!*song || !music.playing()) { play_song(name); return; }
        if (!std::strcmp(song, name)) { if (song_fading) { song_fading = 0; music.volume(1.0f); } return; }
        std::snprintf(song_next, sizeof(song_next), "%s", name);
        if (!song_fading) song_fade = song_fading = std::max(1u, frames);
    }
    void tick_song() {
        if (!song_fading) return;
        if (--song_fading) { music.volume(static_cast<float>(song_fading) / static_cast<float>(song_fade)); return; }
        char name[40];
        std::snprintf(name, sizeof(name), "%s", song_next);
        music.destroy();
        song[0] = 0;
        play_song(name);
    }

    /* Voice of an opponent by the file of his portrait (tools/sf2_game_files.py, voices); the Sounds of the Moves ask for it (0x4a455fa8). */
    /* The portrait of the player: ChangePlayerAvatar of act 7 puts another one there. */
    void player_face(char *path, size_t room) const {
        const char *own = sf2_account_variable(&account, SF2_AVATAR);
        std::snprintf(path, room, "romfs:/ui/face/%s.sf2", own && *own ? own : "avatar_hero");
    }
    const char *voice_of(const char *face) const {
        const char *name = face ? std::strrchr(face, '/') : nullptr;
        char key[64];
        std::snprintf(key, sizeof(key), "%s", name ? name + 1 : "");
        if (char *dot = std::strrchr(key, '.')) *dot = 0;
        const uint32_t row = voices.tree.nodes ? sf2_tree_find(&voices.tree, 0, "Face", "Name", key) : SF2_TREE_NONE;
        return row == SF2_TREE_NONE ? "Male" : sf2_tree_attribute_or(&voices.tree, row, "Voice", "");
    }

    bool load_language(const char *name) {
        ui::frame_sync();
        text.destroy();
        title.destroy();
        word_file.unload();
        const PortLanguage &L = port_language(name);
        std::snprintf(language, sizeof(language), "%s", L.code);
        std::snprintf(account.language, sizeof(account.language), "%s", L.code);
        char path[64];
        const auto file = [&](const char *prefix, const char *what) { std::snprintf(path, sizeof(path), "romfs:/ui/%s_%s.sf2", prefix, what); return path; };
        text.inline_pictures = title.inline_pictures = &common;
        bool ok = L.cjk_single_sheet ? text.load_multi(file(L.font_pack, "text"), L.scale, L.shift_y, L.china_style)
                                     : text.load(file(L.font_pack, "text"), L.scale, L.shift_y, L.china_style);
        const float cut_base = !std::strcmp(L.font_pack, "rus") ? 0.67f : 1.0f;
        if (ok && L.has_cuts) {
            char text_cuts[40];
            std::snprintf(text_cuts, sizeof(text_cuts), "romfs:/ui/%s_text", L.font_pack);
            ok = text.load_cuts(text_cuts, {40, 44, 50, 52, 56, 62, 66, 74}, cut_base);
        }
        if (ok) {
            if (L.cjk_single_sheet) ok = title.alias_of(text);
            else {
                ok = title.load(file(L.font_pack, "title"), L.scale, L.shift_y, L.china_style);
                if (ok && L.has_cuts) {
                    char title_cuts[40];
                    std::snprintf(title_cuts, sizeof(title_cuts), "romfs:/ui/%s_title", L.font_pack);
                    ok = title.load_cuts(title_cuts, {88, 95}, cut_base);
                }
            }
        }
        return ok && word_file.load(file(L.code, "words"), "WORD", SF2_WORDS_VERSION) && sf2_words_open(&words, word_file.payload, word_file.size) == SF2_DATA_OK;
    }

    static const Sf2Tree *attach(void *context, const char *path) {
        auto &app = *static_cast<App *>(context);
        constexpr const char *kPrefix = "assets/quest_extensions/";
        char file[64];
        unsigned zone = 0;
        char part[16] = "";
        if (std::strncmp(path, kPrefix, std::strlen(kPrefix)) || app.quest_file_count == SF2_QUEST_FILES) return nullptr;
        path += std::strlen(kPrefix);
        if (!std::strcmp(path, "intermission/story.xml")) std::snprintf(file, sizeof(file), "romfs:/game/intermission_story.sf2");
        else if (std::sscanf(path, "zone_%u/%15[a-z].xml", &zone, part) == 2) std::snprintf(file, sizeof(file), "romfs:/game/zone_%u_%s.sf2", zone, part);
        else return nullptr;                                            /* discounts, promotions, raids: not in the port */
        TreeFile &t = app.quest_files[app.quest_file_count];
        if (!t.load(file)) return nullptr;
        ++app.quest_file_count;
        return &t.tree;
    }
    static void on_focus(void *context, const char *, uint32_t frames) {
        auto &app = *static_cast<App *>(context);
        app.map_moved = true;
        app.map_frames = frames;
    }
    static void on_battle(void *context, const char *, int) { static_cast<App *>(context)->map_moved = true; }
    float rating(const char *fight, Sf2DifficultyReader reader) {
        return rated ? std::max(0.0f, sf2_difficulty_read(&difficulty, &account, fight, nullptr, 0u, reader)) : 0.0f;
    }
    static double on_difficulty(void *context, const char *fight) { return static_cast<App *>(context)->rating(fight, SF2_DIFFICULTY_QUEST); }
    /* ?Enchantment(item|recipe|0).Available: his thing, a recipe that can give it something and the price in his purse. */
    static int enchantable(void *context, const char *item, const char *recipe) {
        const auto &app = *static_cast<App *>(context);
        const uint32_t node = sf2_item_row(&app.items.tree, item);
        Sf2ShopRow row;
        if (node == SF2_TREE_NONE || !sf2_shop_row(&app.items.tree, &app.account, node, &row) || !row.owned) return 0;
        for (uint32_t i = 0; i < SF2_FORGE_RECIPES; ++i) {
            const uint32_t r = sf2_forge_recipe(&app.forge.tree, i);
            if (r == SF2_TREE_NONE || std::strcmp(sf2_tree_attribute_or(&app.forge.tree, r, "Name", ""), recipe)) continue;
            const char *type = sf2_tree_attribute_or(&app.items.tree, node, "Type", ""), *names[SF2_FORGE_CHOICES];
            int64_t price[SF2_FORGE_MATERIALS];
            return sf2_forge_choices(&app.forge.tree, &app.items.tree, &app.account, r, type, names) && sf2_forge_price(&app.forge.tree, r, type, app.account.level, price) && sf2_forge_pays(&app.account, price);
        }
        return 0;
    }
    static void on_save(void *context) { static_cast<App *>(context)->dirty = true; }
    static void on_map_button(void *context, const char *name, const char *image, float x, float y) {
        auto &app = *static_cast<App *>(context);
        unsigned i = 0;
        while (i < app.map_button_count && std::strcmp(app.map_buttons[i].name, name)) ++i;
        if (!image) {                                       /* HideMapButton */
            if (i < app.map_button_count) app.map_buttons[i] = app.map_buttons[--app.map_button_count];
            return;
        }
        if (i == app.map_button_count) { if (i == kMapButtons) return; ++app.map_button_count; }
        MapButton &b = app.map_buttons[i];
        std::snprintf(b.name, sizeof(b.name), "%s", name);
        std::snprintf(b.image, sizeof(b.image), "%s", image);
        b.x = x;
        b.y = y;
    }
    static void on_map_mask(void *context, uint32_t) { static_cast<App *>(context)->dirty = true; }
    static void on_eclipse(void *context, int) { auto &app = *static_cast<App *>(context); app.dirty = true; app.map_moved = true; }
    static void on_sound(void *context, const char *name) { static_cast<App *>(context)->play(name); }
    static void on_unknown(void *context, const char *what, const char *name) {
        auto &app = *static_cast<App *>(context);
        ++app.unknown_count;
        std::snprintf(app.last_unknown, sizeof(app.last_unknown), "%s %s", what, name);
    }

    bool load_tables() {
        return stages.load("romfs:/game/stages.sf2") && items.load("romfs:/game/items.sf2") && progress.load("romfs:/game/progress.sf2") &&
            user.load("romfs:/game/user.sf2") && settings.load("romfs:/game/settings.sf2") && perks.load("romfs:/game/perks.sf2") && fight_perks.load("romfs:/game/fight_perks.sf2") && moves.load("romfs:/game/moves.sf2") && voices.load("romfs:/game/voices.sf2") && quest_files[0].load("romfs:/game/quests.sf2") && numbers.load("romfs:/ui/eng_text.sf2", 1.0f, -5.0f) && numbers.load_cuts("romfs:/ui/eng_text", {44, 50, 56, 66, 74}) && level.load("romfs:/ui/level_numbers.sf2", 2.0f, 0.0f) &&
            common.load("romfs:/ui/common.sf2");
    }
    /* Without it the game goes on: the map shows no difficulty and the quests take every fight for an easy one. */
    void load_ratings() {
        rated = ratings.load("romfs:/game/ratings.sf2") && sf2_difficulty_open(&difficulty, &ratings.tree, &items.tree, &progress.tree);
        if (!rated) GameFiles::forgive();
        if (!forge.load("romfs:/game/forge.sf2")) GameFiles::forgive();                     /* without it the shop has no forge */
        if (!achievements.load("romfs:/game/achievements.sf2")) GameFiles::forgive();       /* without it nothing is counted */
    }
    /* The game starts anew, also after a reset. again: the player is the one of the save. */
    bool begin(bool again) {
        if (!again && !sf2_account_new(&account, &user.tree, static_cast<uint32_t>(osGetTime()))) { GameFiles::fail("romfs:/game/user.sf2", "there is no new player in it"); return false; }
        feats_ready = achievements.tree.nodes && sf2_feats_open(&feats, &achievements.tree, &account);
        if (feats_ready && again && sf2_feats_adopt(&feats, &stages.tree)) dirty = true;    /* a save from before the achievements */
        for (unsigned i = 1; i < quest_file_count; ++i) quest_files[i].unload();
        const Sf2QuestHost host = {this, attach, rated ? on_difficulty : nullptr, on_battle, on_focus, nullptr, on_save, on_unknown, on_sound, on_map_button, on_map_mask, on_eclipse};
        sf2_quests_init(&quests, &account, &stages.tree, &items.tree, &host);
        map_button_count = 0;
        sf2_quests_attach(&quests, "quests", &quest_files[0].tree);
        quest_file_count = 1;
        sf2_quests_packs(&quests);                         /* a save that went past a boss without the label of the next act */
        sf2_quests_eclipse_battles(&quests);               /* ... and without its battle of the eclipse */
        sf2_forge_old_materials(&account);
        quests.enchantable = enchantable;
        return true;
    }
    void store() {
        sf2_quests_keep(&quests);
        save.write(account);
        account.quest_count = 0;
        dirty = false;
    }

    /* A quest dialog in the language of the player. */
    void describe(const Sf2Tree &t, uint32_t node, DialogSpec &d) {
        d = DialogSpec{};
        const char *type = sf2_tree_attribute_or(&t, node, "Type", "Regular");
        d.type = !std::strcmp(type, "Stranger") || !std::strcmp(type, "ThreeButtons") ? DialogSpec::kThree : !std::strcmp(type, "Multiline") ? DialogSpec::kMultiline :
            !std::strcmp(type, "NoAvatar") || !std::strcmp(type, "Scroll") ? DialogSpec::kNoAvatar : !std::strcmp(type, "Notification") ? DialogSpec::kNotification : DialogSpec::kRegular;
        phrase(sf2_tree_attribute_or(&t, node, "Title", ""), d.title, sizeof(d.title));
        sf2_quest_string(&quests, sf2_tree_attribute_or(&t, node, "Image", ""), d.image, sizeof(d.image));
        for (char *c = d.image; *c; ++c) if (*c >= 'A' && *c <= 'Z') *c = static_cast<char>(*c + 32);      /* Man_Night is man_night.png */
        for (uint32_t l = sf2_tree_child(&t, node, "Line"); l != SF2_TREE_NONE && d.count < DialogSpec::kLines; l = sf2_tree_next(&t, l, "Line")) {
            phrase(sf2_tree_attribute_or(&t, l, "Text", ""), d.lines[d.count], sizeof(d.lines[0]));
            phrase(sf2_tree_attribute_or(&t, l, "ButtonText", "dlgStoryBtnMore"), d.more[d.count], sizeof(d.more[0]));
            d.big[d.count] = !std::strcmp(sf2_tree_attribute_or(&t, l, "FontName", ""), "carterOneLevel");
            ++d.count;
        }
        static const char *const types[3] = {"Left", "Right", "Middle"};
        for (uint32_t b = sf2_tree_child(&t, node, "Button"); b != SF2_TREE_NONE; b = sf2_tree_next(&t, b, "Button"))
            for (unsigned i = 0; i < 3; ++i) {
                if (std::strcmp(sf2_tree_attribute_or(&t, b, "Type", "Right"), types[i])) continue;
                DialogSpec::Button &button = d.buttons[i];
                button.there = true;
                phrase(sf2_tree_attribute_or(&t, b, "Text", i ? "dlgStoryPositive" : "dlgStoryNegative"), button.text, sizeof(button.text));
                const char *colour = sf2_tree_attribute_or(&t, b, "Color", i ? "Beige" : "Red");
                button.colour = !std::strcmp(colour, "Green") ? DialogSpec::Button::kGreenButton : !std::strcmp(colour, "Red") ? DialogSpec::Button::kRedButton : DialogSpec::Button::kBeigeButton;
            }
        /* Nothing is shared from here: the box of the window about a new level is left out, the others ("do not show again") stay. */
        if (const uint32_t box = sf2_tree_child(&t, node, "CheckBox"); box != SF2_TREE_NONE && std::strcmp(sf2_tree_attribute_or(&t, box, "Text", ""), "dlgShareCheckbox")) {
            phrase(sf2_tree_attribute_or(&t, box, "Text", ""), d.check, sizeof(d.check));
            Sf2QuestValue v;
            sf2_quest_value(&quests, sf2_tree_attribute_or(&t, box, "InitialValue", "0"), &v);
            d.checked = v.number == 1.0;
        }
        if (d.type == DialogSpec::kNotification) d.buttons[0].there = false;        /* a strip to tap away in the original */
        if (!d.buttons[0].there && !d.buttons[1].there && !d.buttons[2].there) {
            d.buttons[1].there = true;
            std::snprintf(d.buttons[1].text, sizeof(d.buttons[1].text), "%s", word("dlgStoryBtnOk"));
        }
    }
};
