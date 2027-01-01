#pragma once
#include <unistd.h>
#include <3ds.h>
#include <citro2d.h>
#include <algorithm>
#include <cstdio>
#include <cstring>
#include <malloc.h>
#include <new>
#include <vector>

#include "asset_tables.h"
#include "sf2/fight_session.h"
#include "achievement_feed.h"
#include "battle_data.h"
#include "fighter_models.h"
#include "sf2/account.h"
#include "sf2/forge.h"
#include "sf2/quest.h"
#include "hud_labels.h"
#include "hud_bars.h"
#include "fight_scene.h"
#include "figure_mesh.h"
#include "hud_timer.h"
#include "hud_marks.h"
#include "sf2/fight_child.h"
#include "sf2/fight_triggers.h"
#include "sf2/perk_tree.h"
#include "hud_faces.h"
#include "hud_icons.h"
#include "move_effects.h"
#include "hud_messages.h"
#include "hud_names.h"
#include "hud_results.h"
#include "hud_style.h"
#include "hit_sparks.h"
#include "move_pack.h"
#include "sf2/battle_rules.h"
#include "rule_views.h"
#include "magic_ring.h"
#include "sound_output.h"
#include "music_output.h"

/* Two fighters on the original fight cycle: keys -> Move selection -> playing,
 * frame Actions, physics -> next stance, from data prepared by
 * tools/sf2_fight_pack.py, sf2_fight_hits.py and sf2_fight_rules.py. Strikes
 * hurt: guard, damage, health, reactions and falls are the original ones, and
 * so are the rounds: label, stances, timer, winner, slow motion, next round,
 * end of the fight. The fighter without keys decides by itself with the Tactic
 * of stages.xml (tools/sf2_fight_tactics.py). The sounds of
 * Actions play through the original channel logic (sound_output.h), the
 * music of the battle is a looped stream (music_output.h). The HUD (bars, timer,
 * marks of won rounds, portraits, round labels) has the original pixels and places;
 * the flashes and drops of hits (hit_sparks.h) and the location (fight_scene.h) too;
 * the bottom screen belongs to this application. */

constexpr uint32_t kSkeletonOverlay = 0xff3b52c9u;
constexpr uint32_t kAttackOverlay = 0xff2e34e0u; /* ABGR red highlight */
constexpr u16 kLessonTop = 214u;                /* a touch below: perk Moves of the player on or off */
constexpr unsigned kEndFrames = 90u;            /* before a button may start the next fight */

constexpr unsigned kKeys = 19u;         /* Fight key codes 1..18 */
constexpr int kStickThreshold = 60;     /* of about 156 */

/* A running CRC-32 without its last inversion; the checks of the build read such numbers. */
inline uint32_t crc_update(uint32_t crc, const void *data, size_t count) { return ~sf2_data_crc32(~crc, data, count); }

inline bool read_file(const char *path, size_t expected, std::vector<uint8_t> &output) { return GameFiles::read(path, expected, output); }

struct PixelSpriteAdapterState {
    uint32_t creates = 0;
    uint32_t releases = 0;
};

inline int pixel_sprite_create(void *ctx, const char *path, float) {
    auto *s = static_cast<PixelSpriteAdapterState *>(ctx);
    if (!path || std::strcmp(path, "textures/misc/pixel.png") != 0) return -1;
    s->creates += 1u;
    return 0;
}

inline void pixel_sprite_release(void *ctx, int is_running) {
    if (!is_running) static_cast<PixelSpriteAdapterState *>(ctx)->releases += 1u;
}

struct SoundLog {
    uint32_t count = 0;
    char last[40] = "-";
    SoundOutput *output = nullptr;
};

/* 0x4a2302e8 and 0x4a22e110. */
inline void on_sound(void *ctx, const Sf2MoveSoundCall *call) {
    auto *log = static_cast<SoundLog *>(ctx);
    if (log->output) log->output->act(*call);
    if (call->kind != SF2_MOVE_SOUND_PLAY) return;
    log->count += 1u;
    const size_t n = std::min<size_t>(call->name->length, sizeof(log->last) - 1u);
    std::memcpy(log->last, call->name->data, n);
    log->last[n] = 0;
}

/* s3eTimerGetUTC: the original starts its generator anew from it at a hit. */
inline uint32_t read_clock(void *) { return static_cast<uint32_t>(osGetTime()); }

/* The touches of 0x4a409260 and what 0x4a499d68 made of them. */
struct TouchLog {
    const Sf2FightSession *session = nullptr;
    Sf2BattleRules *rules = nullptr;     /* of the battle, they count from the last hit */
    const float *weights = nullptr;   /* StyleFactor of every Move of the pack */
    const char *names[2] = {"", ""};
    uint32_t count = 0, last_number = 0;
    uint32_t hits = 0, guarded = 0;
    float damage = 0.0f;
    Sf2FightSpark spark{};              /* the flash of 0x4a4aa12c */
    Sf2FightDrops drops{};              /* 0x4a4aa2e8 */
    Sf2FightArrow arrow{};              /* the end of 0x4a4a9868 */
    uint32_t flashes = 0;
    const SparkAction *flash_rows = nullptr;        /* of the pack */
    unsigned flash_count = 0;
    uint32_t flash_frames = 0;                      /* of the flash of the Trigger TornadoEffect, 0: nobody has it */
    char last[64] = "-", result[64] = "-";
    Sf2FightMessages messages[2]{};     /* 0x4a3fab28: about the hits of each fighter */
    Sf2FightCamera camera{};            /* 0x4a3f0938 */
    Sf2FightStyle styles[2]{};          /* style bars */
    Sf2FightScore scores[2]{};          /* counters of 0x4a405e40 for the results */
    FeatFeed feed{};                    /* the achievements: they only listen */
    unsigned bombs = 0;
};

inline void on_touch(void *ctx, const Sf2FightContact *contact) {
    auto *log = static_cast<TouchLog *>(ctx);
    if (contact->ignored) return;
    const auto &target = log->session->fighters[contact->target];
    const auto &move = log->session->fight.models[contact->attacker]->current->names.items[0];      /* a fighter, or what he has thrown */
    log->bombs += contact->attacker > 1u && move.length == 4u && !std::memcmp(move.data, "Bomb", 4u);
    const char *part = "body";
    size_t length = 4u;
    if (contact->place.target_edge) {
        const auto &edge = target.runtime.edges[contact->place.target_edge - 1u];
        if (sf2_model_scene_text(target.runtime.asset, edge.name, &part, &length) != SF2_SCENE_OK) return;
    }
    std::snprintf(log->last, sizeof(log->last), "%.*s > %.*s", static_cast<int>(move.length), move.data,
                  static_cast<int>(length), part);
    log->count += 1u;
    log->last_number = contact->attacker << 16 | contact->place.target_edge;
}

/* HitEffects of internalSettings.xml: CriticalHit, HeadHit, Shock. */
constexpr Sf2FightHitShake kHitShakes[3] = {{5.0f, 15.0f, 1.1f, 1.0f, 60, 90}, {3.0f, 9.0f, 1.1f, 1.0f, 0, 60}, {4.0f, 9.0f, 1.1f, 1.0f, 30, 60}};

inline void on_hit(void *ctx, uint32_t target, const Sf2HitRecord *r) {
    auto *log = static_cast<TouchLog *>(ctx);
    /* 0x4a499d68 tells the combo first (0x4a408258), then 0x4a40fab0 the hit (0x4a405e40). */
    const uint32_t attacker = target ^ 1u;
    sf2_battle_rules_hit(log->rules, target, r);
    const auto &striker = log->session->hurt[attacker];
    if (!r->block && striker.combo.shown) sf2_fight_messages_combo(&log->messages[attacker], static_cast<int32_t>(striker.combo.shown),
                                                                   static_cast<int32_t>(striker.combo_time));
    sf2_fight_messages_hit(&log->messages[attacker], r->shock, r->critical, r->block, r->first, r->head);
    sf2_fight_score_hit(&log->scores[attacker], r->shock, r->block, r->first);
    if (r->move && !r->block) {                             /* the Move that struck: of the fighter, or of what he has thrown */
        const uint32_t number = r->move - 1u;
        const int32_t style = log->styles[attacker].level;
        (void)sf2_fight_style_hit(&log->styles[attacker], &g_assets->style_rules, number, log->weights[number]);
        if (log->styles[attacker].level != style) sf2_battle_rules_style(log->rules, attacker, log->styles[attacker].level);       /* 0x4a40be94 */
    }
    log->feed.hit(*log->session, target, *r, log->styles[0].level);
    /* 0x4a40acf4: the first row of the list that fits the hit. */
    if (r->critical) sf2_fight_camera_shake(&log->camera, &kHitShakes[0]);
    else if (r->head && !r->block) sf2_fight_camera_shake(&log->camera, &kHitShakes[1]);
    else if (r->shock) sf2_fight_camera_shake(&log->camera, &kHitShakes[2]);
    log->hits += 1u;
    log->guarded += r->block;
    log->damage = r->damage;
    if (r->critical) sf2_fight_drops_ask(&log->drops, &r->point, &r->impulse);      /* 0x4a4102a8 */
    std::snprintf(log->result, sizeof(log->result), "%s -%.1f%%%s%s%s", log->names[target], 100.0f * r->damage,
                  r->block ? " guarded" : "", r->critical ? " CRITICAL" : "", r->head ? " head" : "");
}

/* A HitEffect Action of CriticalEffect, BlockEffect or HitEffect: 0x4a496444 -> 0x4a4aa12c. */
inline void on_effect(void *ctx, uint32_t, const Sf2HitEffectRequest *request, float scale, const Sf2MoveUpdateAction *action) {
    auto *log = static_cast<TouchLog *>(ctx);
    const int clip = HitSparks::clip_of(log->flash_rows, log->flash_count, action->id);
    if (clip == static_cast<int>(MoveEffects::kFlash)) {
        if (!log->flash_frames) return;
        (void)sf2_fight_spark_start(&log->spark, MoveEffects::kFlash, log->flash_frames, request->speed, &request->point, &request->direction, scale);
        log->flashes += 1u;
        return;
    }
    if (clip < 0) return;
    (void)sf2_fight_spark_start(&log->spark, static_cast<uint32_t>(clip), g_assets->spark_clips[clip].frames, request->speed, &request->point, &request->direction, scale);
    log->flashes += 1u;
}

/* What the round told: labels and the winner. */
struct RoundLog {
    uint32_t labels = 0, winner = 0, slow_frames = 0, over_frames = 0;
    int32_t perfect = 0;                /* 0x4a3fe704: rounds of the player that ended with PERFECT */
    bool over = false;
};

inline void on_round(void *ctx, uint32_t label, uint32_t value) {
    auto *log = static_cast<RoundLog *>(ctx);
    if (label == SF2_ROUND_LABEL_NONE) {
        log->over = true;
        log->winner = value;
    } else {
        log->labels |= 1u << label;
        log->perfect += label == SF2_ROUND_LABEL_PERFECT;
    }
}

struct Visuals {
    std::vector<Sf2ModelCapsuleVisual> capsules;
    std::vector<Sf2ModelVertex2D> triangles;
};

/* What the player wears, from the account: names of list.xml become models and Moves. */
struct Wearer {
    const Sf2Tree *items = nullptr, *progress = nullptr, *fight_perks = nullptr;       /* fight_perks: the definitions of those with Triggers */
    const Sf2Account *account = nullptr;
    /* Perks that open Moves, in the order of the loadouts (MOVE_PERKS of tools/sf2_fight_pack.py): CharacterProgress.xml gives them in it too. */
    static constexpr const char *kMovePerks[] = {"PERK_DOUBLE_SWEEP", "PERK_DOUBLE_JUMP_KICK", "PERK_ELBOW_STRIKE", "PERK_TWO_FOOT_JUMP_KICK", "PERK_BACK_FLIP_KICK", "PERK_SUPLEX"};

    char given[SF2_SLOTS][SF2_NAME]{};                      /* what the fight itself puts on the player, in a duel */
    uint32_t own = 0;                                       /* of these: slots that keep the numbers of his own thing */

    /* Things the build has no Moves or no model for (Assets::undress): he fights without them instead of a game that has stopped. Tried again when he changes it. */
    char refused[SF2_SLOTS][SF2_NAME]{};
    const char *item_of(unsigned slot) const {
        static constexpr const char *bare[SF2_SLOTS] = {"Skeleton", "Body", "Head", "Fists", "NoRanged", "NoMagic"};
        const char *item = given[slot][0] ? given[slot] : account->worn[slot];
        return refused[slot][0] && !std::strcmp(item, refused[slot]) ? bare[slot] : item;
    }
    const char *of(unsigned slot, const char *attribute) const {
        const uint32_t row = sf2_item_row(items, item_of(slot));
        return row == SF2_TREE_NONE ? "" : sf2_tree_attribute_or(items, row, attribute, "");
    }
    /* Learned perks that act during a fight, with their steps. One the engine cannot run whole is left out (sf2_fight_perk_known). */
    static constexpr unsigned kMostPerks = 16;
    uint32_t trigger_perks(Sf2FightPerk out[kMostPerks]) const {
        uint32_t n = 0;
        for (uint32_t i = 0; fight_perks && account && i < account->perk_count && n < kMostPerks; ++i) {
            const char *name = account->perks[i].name;
            if (sf2_tree_find(fight_perks, 0, "Perk", "Name", name) == SF2_TREE_NONE || !sf2_fight_perk_known(fight_perks, name)) continue;
            out[n++] = {name, sf2_perk_step(account, name), nullptr, 0u};
        }
        return n;
    }
    /* <Enchantments> of what he wears, with the <Set> of the thing (0x4a2774e4 through 0x4a704d4c): behind the learned ones. */
    static constexpr unsigned kMostValues = 32;
    mutable char aspects[SF2_SLOTS][12]{};                  /* the words of values that come from the save */
    uint32_t worn_perks(Sf2FightPerk *out, uint32_t n, Sf2PerkParameter values[kMostValues]) const {
        uint32_t used = 0;
        for (unsigned slot = 0; fight_perks && account && slot < SF2_SLOTS; ++slot) {
            /* <Perks> of the thing itself: the mine has the one that counts its time, the throw of the mind the one that holds the other. */
            const uint32_t thing = sf2_item_row(items, item_of(slot)), list = thing == SF2_TREE_NONE ? thing : sf2_tree_child(items, thing, "Perks");
            for (uint32_t p = list == SF2_TREE_NONE ? list : sf2_tree_child(items, list, "Perk"); p != SF2_TREE_NONE && n < kMostPerks; p = sf2_tree_next(items, p, "Perk")) {
                const char *name = sf2_tree_attribute_or(items, p, "Name", "");
                if (!sf2_fight_perk_known(fight_perks, name)) continue;
                const uint32_t first = used;
                used = add_values(*items, p, values, used);
                out[n++] = {name, 0u, used > first ? values + first : nullptr, used - first};
            }
            Sf2ItemEnchantment his[4];                      /* a thing the fight lends has only its own ones */
            const uint32_t many = sf2_item_enchantments(items, given[slot][0] ? nullptr : account, given[slot][0] ? given[slot] : account->worn[slot], his, 4u);
            for (uint32_t i = 0; i < many && n < kMostPerks; ++i) {
                const char *name = his[i].name;
                if (!sf2_fight_perk_known(fight_perks, name) || (!bomber && is_bomb(name)) || is_set(name)) continue;
                const uint32_t first = used;
                if (his[i].node != SF2_TREE_NONE) used = add_values(*items, his[i].node, values, used);
                else if (used < kMostValues) {              /* <Set Aspect> of the forge: 0x4a70c864 writes the number into the thing */
                    std::snprintf(aspects[slot], sizeof(aspects[slot]), "%ld", static_cast<long>(his[i].aspect));
                    values[used++] = {{"Aspect", 6u}, {aspects[slot], std::strlen(aspects[slot])}};
                }
                out[n++] = {name, 0u, used > first ? values + first : nullptr, used - first};
            }
        }
        if (const char *set = n < kMostPerks ? set_perk() : nullptr) out[n++] = {set, 0u, nullptr, 0u};     /* once, and only when every thing of it is on him */
        return n;
    }
    /* Whole only together with the player Bomb, which its owner must be able to make: bomber is set when he has it (Assets::arm_player). */
    bool bomber = false;
    static constexpr const char *kSetPerk = "PERK_MONK_SET_WHIRL";
    static bool is_set(const char *perk) { return !std::strcmp(perk, kSetPerk); }
    const char *set_perk() const {
        char worn[SF2_SLOTS][SF2_NAME];
        for (unsigned slot = 0; slot < SF2_SLOTS; ++slot) std::snprintf(worn[slot], SF2_NAME, "%s", item_of(slot));
        return fight_perks && account && sf2_item_set_works(items, account, worn, kSetPerk) && sf2_fight_perk_known(fight_perks, kSetPerk) ? kSetPerk : nullptr;
    }
    static bool is_bomb(const char *perk) { return !std::strncmp(perk, "PERK_ITEM_SPECIAL_TIME_BOMB", 27u); }
    /* The bombs among the enchantments of what he wears: _WEAPON, _RANGED, _MAGIC. The names live in the save or in list.xml. */
    static constexpr unsigned kMostBombs = 3;
    unsigned worn_bombs(const char *out[kMostBombs]) const {
        unsigned n = 0;
        for (unsigned slot = 0; fight_perks && account && slot < SF2_SLOTS; ++slot) {
            Sf2ItemEnchantment his[4];
            const uint32_t many = sf2_item_enchantments(items, given[slot][0] ? nullptr : account, given[slot][0] ? given[slot] : account->worn[slot], his, 4u);
            for (uint32_t i = 0; i < many && n < kMostBombs; ++i)
                if (is_bomb(his[i].name) && sf2_fight_perk_known(fight_perks, his[i].name)) out[n++] = his[i].name;
        }
        return n;
    }
    /* What a fight draws: the rules of stages.xml, its name there ("": none), the number and the mode (sf2_battle_rules_perks). */
    struct Lot {
        const Sf2Tree *stages = nullptr;
        const char *fight = "";
        uint32_t drawn = 0, eclipse = 0, round = 0;
        uint32_t perks(uint32_t side, uint32_t nodes[8]) const {
            uint32_t battle = SF2_TREE_NONE;
            if (!stages || !*fight) return 0;
            const uint32_t row = sf2_stage_fight(stages, fight, &battle);
            return sf2_battle_rules_perks_round(stages, battle, row, drawn, eclipse, round, side, nodes, 8u);
        }
    };
    /* The time bombs a drawn rule gives this fighter (the Ascension): he needs his player Bomb for them as well. */
    static unsigned drawn_bombs(const Lot &lot, uint32_t side, const char *out[kMostBombs]) {
        uint32_t nodes[8];
        unsigned n = 0;
        for (uint32_t i = 0, many = lot.perks(side, nodes); i < many && n < kMostBombs; ++i)
            if (const char *name = sf2_tree_attribute_or(lot.stages, nodes[i], "Name", ""); is_bomb(name)) out[n++] = name;
        return n;
    }
    static bool has_bomb(const Lot &lot) {
        const char *names[kMostBombs];
        return drawn_bombs(lot, 0u, names) || drawn_bombs(lot, 1u, names);
    }
    /* The attributes of the <Set> of one <Perk>. */
    static uint32_t add_values(const Sf2Tree &t, uint32_t perk, Sf2PerkParameter values[kMostValues], uint32_t used) {
        const uint32_t set = sf2_tree_child(&t, perk, "Set");
        for (uint32_t k = set == SF2_TREE_NONE ? 1u : t.nodes[set].attribute; set != SF2_TREE_NONE && k < t.nodes[set + 1u].attribute && used < kMostValues; ++k) {
            const char *key = t.strings + t.attributes[k].name, *value = t.strings + t.attributes[k].value;
            values[used++] = {{key, std::strlen(key)}, {value, std::strlen(value)}};
        }
        return used;
    }
    unsigned move_perks() const {
        unsigned n = 0;
        for (const char *name : kMovePerks) {
            bool known = false;
            for (uint32_t i = 0; i < account->perk_count; ++i) known |= !std::strcmp(account->perks[i].name, name);
            if (!known) break;
            ++n;
        }
        return n;
    }
};

/* Shared data, loaded once, and the fighters of the chosen battle. The tests have a pack of Moves without weapons, the game the one of the
 * act: every weapon of both fighters (tools/sf2_weapons.py). */
struct Assets {
    std::vector<uint8_t> file, turns, hits, tables, models[2];
    /* The tables of a Tactic are the largest file of a fight. They have one place from the start of the program to its end: taken anew for every
     * opponent it left holes nothing fitted into, and the ordinary memory of a console ended (docs/HANDOFF.md, 24 December 2026). */
    static constexpr size_t kMostTables = 8100000u;         /* the longest file of tactic/all has 8 076 616 bytes */
    /* What the player can throw with X: the thing, its Moves and its model are here (arm_player). */
    bool has_magic() const { return std::any_of(made, made + made_count, [](const Made &m) { return !m.fighter && !std::strcmp(m.item, "Magic"); }); }
    void settle() { tables.reserve(kMostTables); }
    /* What the fighters make in a fight: what they throw ("Ranged"), their magic ("Magic") and the player Bomb of a time bomb ("LIGHTNING"): those
     * of the opponent first. number: of its loadout in the file, loadout: in the fight. */
    static constexpr unsigned kMade = SF2_FIGHT_PACK_CHOSEN - 4u, kMore = 4;
    struct Made { std::vector<uint8_t> model; const char *item = ""; uint32_t number = 0, fighter = 1; uint8_t loadout = 0; } made[kMade];
    /* Rows of the pack whose items a fighter holds beside his own loadout: ranged/<SubType>, magic/<SubType>. Only in the pack of all acts. */
    struct More { uint32_t number, fighter; } more[kMore];
    unsigned made_count = 0, theirs_made = 0, more_count = 0, theirs_more = 0;
    using Lot = Wearer::Lot;
    Lot lot;                                                /* of the fight that is being made; empty in the dojo, the shop and the profile */
    /* Perks of a drawn rule for fighter side behind his own ones, with the <Set> of the rule (100000 of Aspect in the Ascension). */
    uint32_t drawn_perks(uint32_t side, Sf2FightPerk out[Wearer::kMostPerks], uint32_t n, Sf2PerkParameter values[Wearer::kMostValues]) const {
        uint32_t nodes[8], used = 0;
        for (uint32_t i = 0, many = act && wearer.fight_perks ? lot.perks(side, nodes) : 0u; i < many && n < Wearer::kMostPerks; ++i) {
            const char *name = sf2_tree_attribute_or(lot.stages, nodes[i], "Name", "");
            bool twice = false;
            for (uint32_t k = 0; k < n; ++k) twice |= !std::strcmp(out[k].name, name);
            if (twice || !sf2_fight_perk_known(wearer.fight_perks, name) || (Wearer::is_bomb(name) && !(side ? bombs() : wearer.bomber))) continue;
            const uint32_t first = used;
            used = Wearer::add_values(*lot.stages, nodes[i], values, used);
            out[n++] = {name, 0u, used > first ? values + first : nullptr, used - first};
        }
        return n;
    }
    bool bombs() const { return std::any_of(made, made + theirs_made, [](const Made &m) { return !std::strcmp(m.item, "LIGHTNING"); }); }
    Sf2FightPack *pack = nullptr;
    uint32_t error = 0;
    bool act = false, shop_mode = false;
    char folder[8] = "";                                    /* of the pack of the act: "" or "all/" (move_pack.h) */
    ClipStore clips;
    Sf2FightPackLoadouts all_loadouts{};
    bool apart() const { return act && *folder; }           /* the animations come from clips, the loadouts of a fight are 0 and 1 */
    TableFile<TacticTable> named;                           /* tactic/named.sf2 */
    TreeFile act_tree, warriors, shown;                     /* moves/act.sf2, moves/warriors.sf2, moves/shown.sf2 */
    char opponent[80] = "";                                 /* the file of the battle without its folder: a Fight of warriors */
    std::vector<float> act_style;
    Sf2FightAiRules act_rules{};
    Sf2TacticEquivalent act_equivalents[8]{};
    const Sf2FightAiRules *ai_rules = nullptr;
    const float *style = nullptr;
    uint8_t loadouts[2] = {0u, 1u};
    Wearer wearer;

    /* HitEffect Actions of this pack and their clips. */
    SparkAction flashes[8]{};
    unsigned flash_count = 0;

    bool load(bool of_act) {
        static_assert(__STDCPP_DEFAULT_NEW_ALIGNMENT__ >= 8, "pack alignment");
        if (!g_assets) return error = 1u, false;
        ai_rules = &g_assets->ai_rules;
        style = g_assets->move_style;
        loadouts[0] = g_assets->loadout_player;
        loadouts[1] = g_assets->loadout_opponent;
        act = of_act;
        if (!act) for (uint32_t i = 0; i < g_assets->spark_action_count && flash_count < 8u; ++i) flashes[flash_count++] = g_assets->spark_actions[i];
        if (act ? !load_act() : !model(g_assets->fighters[0], 0u)) return error = error ? error : 7u, false;
        char path[48];
        if (!read_file(act ? own(path, "moves", "act.sfmv") : g_assets->move_pack.file, act ? 0u : g_assets->move_pack.bytes, file)) return error = 3u, false;
        if (!read_file(act ? own(path, "moves", "act.sfdr") : g_assets->turns.file, act ? 0u : g_assets->turns.bytes, turns)) return error = 4u, false;
        const auto rc = sf2_fight_pack_open(&pack, file.data(), file.size());   /* checks its CRC-32 */
        if (rc != SF2_ANIM_OK) return error = 10u + static_cast<uint32_t>(rc), false;
        all_loadouts = {};
        if (apart() && !clips.open(own(path, "moves", "act.sfcl"), *pack, reinterpret_cast<const Sf2FightPackHeader *>(file.data())->checksum)) return error = 7u, false;
        return true;
    }
    void unload() {
        pack = nullptr;                                     /* it lies in file */
        clips.close();
        for (auto *v : {&file, &turns, &hits, &models[0], &models[1]}) std::vector<uint8_t>().swap(*v);
        tables.clear();
        for (Made &m : made) std::vector<uint8_t>().swap(m.model);
        made_count = theirs_made = more_count = theirs_more = 0;
        std::vector<float>().swap(act_style);
        flash_count = 0;
        act_tree.unload();
        shown.unload();
        warriors.unload();
        named.unload();
        ai_rules = g_assets ? &g_assets->ai_rules : nullptr;
        style = g_assets ? g_assets->move_style : nullptr;
        error = 0;
    }
    /* Perks of the opponent with Triggers and the <Set> of his Warrior (tools/sf2_warrior_perks.py); one the engine cannot run whole is left out. */
    uint32_t warrior_perks(Sf2FightPerk out[Wearer::kMostPerks], Sf2PerkParameter values[Wearer::kMostValues]) const {
        if (!act || !wearer.fight_perks || !warriors.tree.nodes) return 0;
        const Sf2Tree &t = warriors.tree;
        const uint32_t fight = sf2_tree_find(&t, 0, "Fight", "Name", opponent);
        uint32_t n = 0, used = 0;
        for (uint32_t p = fight == SF2_TREE_NONE ? fight : sf2_tree_child(&t, fight, "Perk"); p != SF2_TREE_NONE && n < Wearer::kMostPerks; p = sf2_tree_next(&t, p, "Perk")) {
            const char *name = sf2_tree_attribute_or(&t, p, "Name", "");
            if (!sf2_fight_perk_known(wearer.fight_perks, name) || (Wearer::is_bomb(name) && !bombs())) continue;
            const uint32_t first = used;
            used = Wearer::add_values(t, p, values, used);
            out[n++] = {name, 0u, used > first ? values + first : nullptr, used - first};
        }
        return n;
    }
    /* <Mine> of moves/warriors.sf2: a <Perk ApplyTo="Player"> of the Rules of the fight, behind his own perks (PERK_ANTI_SHOCK in ZONE_4 Challenge 16). */
    uint32_t rule_perks(Sf2FightPerk out[Wearer::kMostPerks], uint32_t n) const {
        if (!act || !wearer.fight_perks || !warriors.tree.nodes) return n;
        const Sf2Tree &t = warriors.tree;
        const uint32_t fight = sf2_tree_find(&t, 0, "Fight", "Name", opponent);
        for (uint32_t p = fight == SF2_TREE_NONE ? fight : sf2_tree_child(&t, fight, "Mine"); p != SF2_TREE_NONE && n < Wearer::kMostPerks; p = sf2_tree_next(&t, p, "Mine")) {
            const char *name = sf2_tree_attribute_or(&t, p, "Name", "");
            bool twice = false;
            for (uint32_t k = 0; k < n; ++k) twice |= !std::strcmp(out[k].name, name);
            if (!twice && sf2_fight_perk_known(wearer.fight_perks, name)) out[n++] = {name, 0u, nullptr, 0u};
        }
        return n;
    }
    /* The disciple of the dojo, Punchbag|Training|2 of stages.xml: <RandomAquiredItem Type="Weapon|Ranged|Magic" ApplyTo="Bot"> gives him
     * at every entry a random thing of each Type that the player has, or nothing when he has none (then Fists). Only things whose rows the
     * pack of the act has: opponent/<SubType> (and opponent/<SubType>+<Ranged>), ranged/<SubType>, magic/<SubType>. His brain is the table
     * of his Tactic, Standard, for that weapon (tactic/<folder>standard_<subtype>.sftt), as the opponents of the acts have it. */
    struct Pupil {
        bool on = false;
        char weapon[SF2_NAME]{}, ranged[SF2_NAME]{}, magic[SF2_NAME]{};      /* names of the things, "" for none */
        char loadout[160]{}, tables[256]{};
    } pupil;
    bool has_row(const char *name) const { return sf2_tree_find(&act_tree.tree, 0, "Loadout", "Name", name) != SF2_TREE_NONE; }
    const char *pupil_kind(const char *item) const {
        const uint32_t row = *item ? sf2_item_row(wearer.items, item) : SF2_TREE_NONE;
        return row == SF2_TREE_NONE ? "" : sf2_tree_attribute_or(wearer.items, row, "SubType", "");
    }
    const char *pupil_model(const char *item) const {
        const uint32_t row = *item ? sf2_item_row(wearer.items, item) : SF2_TREE_NONE;
        return row == SF2_TREE_NONE ? nullptr : sf2_tree_attribute(wearer.items, row, "Model");
    }
    static void lower(char *out, size_t size, const char *text) {
        size_t n = 0;
        for (; text[n] && n + 1u < size; ++n) out[n] = static_cast<char>(text[n] >= 'A' && text[n] <= 'Z' ? text[n] + 32 : text[n]);
        out[n] = 0;
    }
    static bool exists(const char *path) {
        FILE *f = std::fopen(path, "rb");
        if (f) std::fclose(f);
        return f != nullptr;
    }
    void draw_pupil(BattleSpec &b) {
        static constexpr const char *kTypes[3] = {"Weapon", "Ranged", "Magic"};
        char *const out[3] = {pupil.weapon, pupil.ranged, pupil.magic};
        uint32_t seed = static_cast<uint32_t>(svcGetSystemTick());
        for (unsigned t = 0; t < 3u; ++t) {
            out[t][0] = 0;
            uint32_t seen = 0;
            for (uint32_t i = 0; wearer.account && wearer.items && i < wearer.account->item_count; ++i) {
                const Sf2AccountItem &mine = wearer.account->items[i];
                const uint32_t row = mine.count > 0 ? sf2_item_row(wearer.items, mine.name) : SF2_TREE_NONE;
                if (row == SF2_TREE_NONE || std::strcmp(sf2_tree_attribute_or(wearer.items, row, "Type", ""), kTypes[t])) continue;
                char name[64];
                const char *kind = sf2_tree_attribute_or(wearer.items, row, "SubType", "");
                std::snprintf(name, sizeof(name), t == 0u ? "opponent/%s" : t == 1u ? "ranged/%s" : "magic/%s", kind);
                if (!*kind || !sf2_tree_attribute(wearer.items, row, "Model") || !has_row(name)) continue;
                seed = seed * 1664525u + 1013904223u;
                if ((seed >> 8) % ++seen == 0u) std::snprintf(out[t], SF2_NAME, "%s", mine.name);      /* each one of the seen with the same chance */
            }
        }
        const char *weapon = *pupil.weapon ? pupil_kind(pupil.weapon) : "Fists", *ranged = pupil_kind(pupil.ranged);
        std::snprintf(pupil.loadout, sizeof(pupil.loadout), "opponent/%s+%s", weapon, ranged);
        const bool both = *ranged && has_row(pupil.loadout);                 /* the loadout of an opponent who throws it, with its own table */
        if (!both) std::snprintf(pupil.loadout, sizeof(pupil.loadout), "opponent/%s", weapon);
        char w[SF2_NAME], r[SF2_NAME];
        lower(w, sizeof(w), weapon);
        lower(r, sizeof(r), ranged);
        if (both) std::snprintf(pupil.tables, sizeof(pupil.tables), "romfs:/tactic/%sstandard_%s_opponent_%s-%s.sftt", folder, w, w, r);
        if (!both || !exists(pupil.tables)) std::snprintf(pupil.tables, sizeof(pupil.tables), "romfs:/tactic/%sstandard_%s.sftt", folder, w);
        b.loadout = pupil.loadout;
        b.models[1] = pupil_model(pupil.weapon);
        b.tables = exists(pupil.tables) ? MovePackSpec{pupil.tables, 0u} : MovePackSpec{};
    }
    bool choose(const BattleSpec &given) {
        BattleSpec battle = given;
        if (pupil.on && act && given.loadout) draw_pupil(battle);
        if (act != (battle.loadout != nullptr)) return error = 8u, false;
        if (battle.models[0] ? !join_models(battle.models, models[1]) : !model(battle.opponent, 1u)) return error = 2u, false;
        if (!arm_thrower()) return error = 2u, false;       /* dress() needs to know what is thrown */
        if (act && !dress(battle)) return false;
        if (!read_file(battle.hits.file, battle.hits.bytes, hits)) return error = 5u, false;
        if (!battle.tables.file) tables.clear();
        else if (act || tables.empty()) {
            tables.clear();
            if (!read_file(battle.tables.file, battle.tables.bytes, tables) || (act && !close_gaps(tables, wearer.of(SF2_SLOT_WEAPON, "SubType")))) return error = 6u, false;
        }
        return true;
    }

    bool read_player(Sf2FightPlayer &out) const { return wearer.account && sf2_fight_player_read_own(&out, wearer.account, wearer.given, wearer.own, wearer.items, wearer.progress); }
    /* <SetTactic> of a rule that was drawn, from the Tactics the pack has by name. */
    bool give_tactic(Sf2FightSession &session, const char *name, uint8_t cheat) const {
        for (uint32_t i = 0; i < named->count; ++i)
            if (!std::strcmp(named->rows[i].name, name)) return sf2_fight_session_set_mind(&session, 1u, named->rows[i].tactic, cheat) == SF2_ANIM_OK;
        return true;                                        /* not in this pack: he keeps his own */
    }

    /* <Child> and <More> of moves/warriors.sf2: the loadouts and the models of what the opponent throws. */
    bool arm_thrower() {
        made_count = theirs_made = more_count = theirs_more = 0;
        const Sf2Tree &t = warriors.tree;
        const uint32_t fight = act && t.nodes ? sf2_tree_find(&t, 0, "Fight", "Name", opponent) : SF2_TREE_NONE;
        if (fight == SF2_TREE_NONE) {                       /* the dojo has no Fight of warriors */
            if (pupil.on && !arm_pupil()) return false;
            theirs_made = made_count;
            theirs_more = more_count;
            return true;
        }
        for (uint32_t n = sf2_tree_child(&t, fight, "Child"); n != SF2_TREE_NONE && made_count < kMade; n = sf2_tree_next(&t, n, "Child")) {
            const char *const parts[4] = {sf2_tree_attribute(&t, n, "Skeleton"), sf2_tree_attribute(&t, n, "Weapon"), sf2_tree_attribute(&t, n, "Armor"), sf2_tree_attribute(&t, n, "Helm")};
            if (!make(sf2_tree_attribute_or(&t, n, "Loadout", ""), sf2_tree_attribute_or(&t, n, "Item", ""), 1u, parts)) return false;
        }
        for (uint32_t n = sf2_tree_child(&t, fight, "More"); n != SF2_TREE_NONE && more_count < kMore; n = sf2_tree_next(&t, n, "More")) {
            more[more_count].fighter = 1u;
            if (!loadout(sf2_tree_attribute_or(&t, n, "Loadout", ""), more[more_count].number)) return false;
            ++more_count;
        }
        if (pupil.on && !arm_pupil()) return false;
        const char *names[Wearer::kMostBombs];
        theirs_made = made_count;
        if (Wearer::drawn_bombs(lot, 1u, names) && !bombs() && !make_bomb(1u)) return false;
        theirs_made = made_count;
        theirs_more = more_count;
        return true;
    }
    /* What the disciple throws and his magic: as arm_player does it for the player, for fighter 1. */
    bool arm_pupil() {
        const char *const items[2] = {pupil.ranged, pupil.magic};
        static constexpr struct { const char *row, *item, *skeleton; } kinds[2] = {{"ranged", "Ranged", "SkeletonMissile"}, {"magic", "Magic", "SkeletonMagic"}};
        for (unsigned k = 0; k < 2u; ++k) {
            const char *kind = pupil_kind(items[k]);
            char row[64];
            std::snprintf(row, sizeof(row), "%s/%s", kinds[k].row, kind);
            if (!*kind || made_count == kMade || more_count == kMore || !has_row(row)) continue;
            more[more_count].fighter = 1u;
            if (!loadout(row, more[more_count].number)) return false;
            const uint32_t bones = sf2_item_row(wearer.items, kinds[k].skeleton);
            const char *const parts[4] = {bones == SF2_TREE_NONE ? nullptr : sf2_tree_attribute(wearer.items, bones, "Model"), pupil_model(items[k]), nullptr, nullptr};
            child_row(row, kind, items[k]);
            if (!has_row(row) || !make(row, kinds[k].item, 1u, parts)) return false;
            ++more_count;
        }
        return make_named(1u, *pupil.weapon ? pupil_kind(pupil.weapon) : "") && make_named(1u, pupil_kind(pupil.ranged));
    }

    const char *shop_move(const char *kind) const {
        if (!act || !act_tree.tree.nodes || !kind || !*kind) return nullptr;
        const uint32_t n = sf2_tree_find(&act_tree.tree, 0, "Shop", "Name", kind);
        return n == SF2_TREE_NONE ? nullptr : sf2_tree_attribute(&act_tree.tree, n, "Move");
    }

private:
    const char *own(char (&path)[48], const char *kind, const char *name) const {
        std::snprintf(path, sizeof(path), "romfs:/%s/%s%s", kind, folder, name);
        return path;
    }
    static float number(const char *s) { return s ? std::strtof(s, nullptr) : 0.0f; }
    bool load_act() {
        char path[48];
        if (!act_tree.load(own(path, "moves", "act.sf2")) || !warriors.load(own(path, "moves", "warriors.sf2")) || !named.load(own(path, "tactic", "named.sf2"), "TACS", kTableVersion)) return false;
        if (!shown.load(own(path, "moves", "shown.sf2"))) return false;
        for (uint32_t n = sf2_tree_child(&shown.tree, 0, "Flash"); n != SF2_TREE_NONE && flash_count < 8u; n = sf2_tree_next(&shown.tree, n, "Flash"))
            if (const int clip = !std::strcmp(sf2_tree_attribute_or(&shown.tree, n, "Clip", ""), "effect_tornado_hit") ? static_cast<int>(MoveEffects::kFlash) :
                    HitSparks::clip_named(sf2_tree_attribute_or(&shown.tree, n, "Clip", "")); clip >= 0)
                flashes[flash_count++] = {static_cast<uint32_t>(sf2_tree_integer(&shown.tree, n, "Id", 0)), static_cast<uint32_t>(clip)};
        const Sf2Tree &t = act_tree.tree;
        uint32_t equivalents = 0;
        for (uint32_t n = sf2_tree_child(&t, 0, nullptr); n != SF2_TREE_NONE; n = sf2_tree_next(&t, n, nullptr)) {
            const char *tag = sf2_tree_tag(&t, n);
            if (!std::strcmp(tag, "Move")) act_style.push_back(number(sf2_tree_attribute(&t, n, "Style")));
            else if (!std::strcmp(tag, "Equivalent") && equivalents < 8u)
                act_equivalents[equivalents++] = {static_cast<uint32_t>(sf2_tree_integer(&t, n, "A", 0)), static_cast<uint32_t>(sf2_tree_integer(&t, n, "B", 0))};
        }
        const char *node = sf2_tree_attribute_or(&t, 0, "Node", "");
        act_rules = {static_cast<uint32_t>(sf2_tree_long(&t, 0, "Checksum", 0)), act_equivalents, equivalents, {node, static_cast<uint32_t>(std::strlen(node))},
                     number(sf2_tree_attribute(&t, 0, "Threshold"))};
        ai_rules = &act_rules;
        style = act_style.data();
        return !act_style.empty();
    }
    bool loadout(const char *name, uint32_t &out) const {
        const uint32_t n = sf2_tree_find(&act_tree.tree, 0, "Loadout", "Name", name);
        if (n == SF2_TREE_NONE) { GameFiles::fail(name, "no Moves for this weapon yet"); return false; }
        out = static_cast<uint32_t>(sf2_tree_integer(&act_tree.tree, n, "Number", 0));
        return true;
    }
    bool make(const char *row, const char *item, uint32_t fighter, const char *const (&parts)[4]) {
        Made &m = made[made_count];
        m.item = item;
        m.fighter = fighter;
        if (!loadout(row, m.number) || !join_models(parts, m.model)) return false;
        ++made_count;
        return true;
    }
    /* The row of what is thrown: child/<SubType>, or child/<SubType>/<Name> for a thing whose Moves are locked by its Name (the blaster, the pins of ice). */
    template <size_t N> void child_row(char (&row)[N], const char *kind, const char *name) const {
        std::snprintf(row, N, "child/%s", kind);
        if (!has_row(row)) std::snprintf(row, N, "child/%s/%s", kind, name);
    }
    /* What the player throws, if he wears something for it and the pack has its rows ranged/<SubType> or magic/<SubType>, and child/<SubType>. */
    bool arm_player() {
        static constexpr struct { uint32_t slot; const char *row, *item, *skeleton; } kinds[] = {
            {SF2_SLOT_RANGED, "ranged", "Ranged", "SkeletonMissile"}, {SF2_SLOT_MAGIC, "magic", "Magic", "SkeletonMagic"}};
        made_count = theirs_made;
        more_count = theirs_more;
        for (const auto &k : kinds) {
            const char *kind = wearer.of(k.slot, "SubType");
            char row[64];
            std::snprintf(row, sizeof(row), "%s/%s", k.row, kind);
            if (!*kind || made_count == kMade || more_count == kMore || sf2_tree_find(&act_tree.tree, 0, "Loadout", "Name", row) == SF2_TREE_NONE) continue;
            more[more_count].fighter = 0u;
            if (!loadout(row, more[more_count].number)) return false;
            const uint32_t bones = sf2_item_row(wearer.items, k.skeleton);
            const char *const parts[4] = {bones == SF2_TREE_NONE ? nullptr : sf2_tree_attribute(wearer.items, bones, "Model"), wearer.of(k.slot, "Model"), nullptr, nullptr};
            child_row(row, kind, wearer.item_of(k.slot));
            if (!make(row, k.item, 0u, parts)) return false;
            ++more_count;
        }
        return make_named(0u, wearer.of(SF2_SLOT_WEAPON, "SubType")) && make_named(0u, wearer.of(SF2_SLOT_RANGED, "SubType"));
    }
    /* What a weapon or a thrown thing makes by a name of its own (tools/sf2_weapons.py, MAKING_WEAPONS and MAKING_RANGED): the second blade of the
       Shogun, bullets, the arrow, the flame, the picture of the saw. Without an item it is a skeleton and nothing else. */
    bool make_named(uint32_t fighter, const char *kind) {
        static constexpr struct { const char *kind, *row, *skeleton, *item; } all[] = {
            {"ShogunKatana", "child/SkeletonShogunWakizashi", "SkeletonShogunWakidzashi", nullptr},
            {"TonfaGuns", "child/None/SkeletonTonfa", "SkeletonMissile", "SkeletonTonfa"},
            {"Rifle", "child/None/SkeletonTonfa", "SkeletonMissile", "SkeletonTonfa"},
            {"Glaivebow", "child/GlaivebowArrow/GlaivebowArrow", "SkeletonMissile", "GlaivebowArrow"},
            {"PowerFists", "child/Earthquake/POWER_FISTS_EARTHQAKE", "SkeletonMagic", "POWER_FISTS_EARTHQAKE"},
            {"FireBatons", "child/SkeletonMagic", "SkeletonMagic", nullptr},
            {"CircularSaw", "child/None/SkeletonCircularSaw", "SkeletonMissile", "SkeletonCircularSaw"},
            {"Blaster", "child/None/BlasterBullet", "SkeletonMissile", "BlasterBullet"}};
        for (const auto &m : all) {
            if (std::strcmp(kind, m.kind)) continue;
            if (made_count == kMade || !has_row(m.row)) return true;
            const uint32_t bones = sf2_item_row(wearer.items, m.skeleton), thing = m.item ? sf2_item_row(wearer.items, m.item) : SF2_TREE_NONE;
            if (bones == SF2_TREE_NONE) return true;
            const char *const parts[4] = {sf2_tree_attribute(wearer.items, bones, "Model"), thing == SF2_TREE_NONE ? nullptr : sf2_tree_attribute(wearer.items, thing, "Model"), nullptr, nullptr};
            return make(m.row, m.item ? m.item : m.skeleton, fighter, parts);
        }
        return true;
    }
    /* The player Bomb of a fighter, SkeletonMagic with LIGHTNING. No room or no rows for it: he fights without the bomb. */
    bool make_bomb(uint32_t fighter) {
        static constexpr const char *row = "child/Lightning/LIGHTNING";
        if (!apart() || made_count == kMade || !has_row(row)) return true;
        const uint32_t bones = sf2_item_row(wearer.items, "SkeletonMagic"), bolt = sf2_item_row(wearer.items, "LIGHTNING");
        if (bones == SF2_TREE_NONE || bolt == SF2_TREE_NONE) return true;
        const char *const parts[4] = {sf2_tree_attribute(wearer.items, bones, "Model"), sf2_tree_attribute(wearer.items, bolt, "Model"), nullptr, nullptr};
        return make(row, "LIGHTNING", fighter, parts);
    }
    /* A time bomb on one of his things, or from a drawn rule. */
    unsigned bombs_of_player(const char *out[Wearer::kMostBombs]) const {
        const unsigned n = wearer.worn_bombs(out);
        return n ? n : Wearer::drawn_bombs(lot, 0u, out);
    }
    bool arm_bomb() {
        const char *names[Wearer::kMostBombs];
        wearer.bomber = false;
        if (!bombs_of_player(names)) return true;
        const unsigned before = made_count;
        if (!make_bomb(0u)) return false;
        wearer.bomber = made_count > before;
        return true;
    }
    /* The perks of the time bombs open the Trigger BombStart where the row of the pack does not say so. */
    bool choose_bombs(uint32_t fighter) {
        const char *names[Wearer::kMostBombs];
        const unsigned many = fighter ? bombs() ? Wearer::drawn_bombs(lot, 1u, names) : 0u : wearer.bomber ? bombs_of_player(names) : 0u;
        for (unsigned n = 0; n < many; ++n)
            if (sf2_fight_pack_choose_perk(pack, &all_loadouts, fighter, {names[n], static_cast<uint32_t>(std::strlen(names[n]))}) != SF2_ANIM_OK) return false;
        return true;
    }
    /* Both loadouts, and the model of the player from what he wears. */
    bool refuse(unsigned slot, const char *why) {
        GameFiles::note(wearer.item_of(slot), why);
        std::snprintf(wearer.refused[slot], SF2_NAME, "%s", wearer.item_of(slot));
        return true;
    }
    /* Before anything is loaded: what he wears has its rows in the pack and its model. */
    void undress() {
        char row[80], path[96];
        for (const unsigned slot : {SF2_SLOT_WEAPON, SF2_SLOT_ARMOR, SF2_SLOT_HELM, SF2_SLOT_RANGED, SF2_SLOT_MAGIC}) {
            if (sf2_item_row(wearer.items, wearer.item_of(slot)) == SF2_TREE_NONE) refuse(slot, "the game does not know it");
            const char *kind = wearer.of(slot, "SubType"), *model = wearer.of(slot, "Model");
            const bool thrown = slot == SF2_SLOT_RANGED || slot == SF2_SLOT_MAGIC;
            if (slot == SF2_SLOT_WEAPON) {
                std::snprintf(row, sizeof(row), "player/%s/%u", kind, wearer.move_perks());
                if (!has_row(row)) { refuse(slot, "no Moves for this weapon in the build"); continue; }
            }
            if (thrown && !*kind) continue;
            if (thrown) {
                std::snprintf(row, sizeof(row), "%s/%s", slot == SF2_SLOT_RANGED ? "ranged" : "magic", kind);
                bool has = has_row(row);
                child_row(row, kind, wearer.item_of(slot));
                if (!has || !has_row(row)) { refuse(slot, "no Moves to throw it in the build"); continue; }
            }
            model_path(model, path);
            if (*model && !GameFiles::there(path)) refuse(slot, "no model in the build");
        }
    }
    bool dress(const BattleSpec &battle) {
        if (!wearer.account) return error = 9u, false;
        undress();
        char name[64];
        std::snprintf(name, sizeof(name), "player/%s/%u", wearer.of(SF2_SLOT_WEAPON, "SubType"), wearer.move_perks());
        const char *const worn[4] = {wearer.of(SF2_SLOT_SKELETON, "Model"), wearer.of(SF2_SLOT_WEAPON, "Model"), wearer.of(SF2_SLOT_ARMOR, "Model"), wearer.of(SF2_SLOT_HELM, "Model")};
        uint32_t mine = 0, theirs = 0;
        if (!loadout(name, mine) || !loadout(battle.loadout, theirs)) return error = 9u, false;
        loadouts[0] = static_cast<uint8_t>(mine);
        loadouts[1] = static_cast<uint8_t>(theirs);
        if (!arm_player() || !arm_bomb()) return error = 2u, false;
        for (unsigned n = 0; n < made_count; ++n) made[n].loadout = static_cast<uint8_t>(made[n].number);
        if (apart()) {
            uint32_t wanted[8u + kMade + kMore] = {mine, theirs, 0u, 0u}, count = 4u;
            for (unsigned n = 0; n < made_count; ++n) wanted[count++] = made[n].number;
            for (unsigned n = 0; n < more_count; ++n) wanted[count++] = more[n].number;
            if (shop_mode) {                                /* load clips for ShopArmor, ShopHelm and this weapon's Shop*SuperSlash */
                char shop_weapon[64];
                std::snprintf(shop_weapon, sizeof(shop_weapon), "shop/%s", wearer.of(SF2_SLOT_WEAPON, "SubType"));
                const char *const shop_rows[3] = {"shop/Armor", "shop/Helm", shop_weapon};
                for (const char *s : shop_rows) {
                    const uint32_t n = sf2_tree_find(&act_tree.tree, 0, "Loadout", "Name", s);
                    if (n != SF2_TREE_NONE) wanted[count++] = static_cast<uint32_t>(sf2_tree_integer(&act_tree.tree, n, "Number", 0));
                }
            }
            const auto file_numbers = [&] { wanted[2] = mine + all_loadouts.unarmed; wanted[3] = theirs + all_loadouts.unarmed; return true; };
            if (sf2_fight_pack_choose(pack, &all_loadouts, mine, theirs) != SF2_ANIM_OK || !file_numbers() ||
                !clips.choose(*pack, wanted, count)) return error = 9u, false;
            for (unsigned n = 0; n < more_count; ++n)
                if (sf2_fight_pack_choose_more(pack, &all_loadouts, more[n].fighter, more[n].number) != SF2_ANIM_OK) return error = 9u, false;
            if (!choose_bombs(0u) || !choose_bombs(1u)) return error = 9u, false;
            if (const char *set = wearer.set_perk(); set && sf2_fight_pack_choose_perk(pack, &all_loadouts, 0u, {set, static_cast<uint32_t>(std::strlen(set))}) != SF2_ANIM_OK) return error = 9u, false;
            for (unsigned n = 0; n < made_count; ++n) {
                uint32_t child = 0;
                if (sf2_fight_pack_choose_child(pack, &all_loadouts, made[n].number, &child) != SF2_ANIM_OK) return error = 9u, false;
                made[n].loadout = static_cast<uint8_t>(child);
            }
            loadouts[0] = 0u;
            loadouts[1] = 1u;
        }
        if (join_models(worn, models[0])) return true;
        GameFiles::note(GameFiles::missing, GameFiles::reason);         /* the file is there and does not open: the body alone */
        GameFiles::forgive();
        const char *const alone[4] = {worn[0], nullptr, sf2_tree_attribute(wearer.items, sf2_item_row(wearer.items, "Body"), "Model"), sf2_tree_attribute(wearer.items, sf2_item_row(wearer.items, "Head"), "Model")};
        return join_models(alone, models[0]) || (error = 1u, false);
    }
    bool model(const FighterSpec &spec, unsigned i) {
        if (read_file(spec.file, spec.bytes, models[i]) && ~crc_update(0xffffffffu, models[i].data(), models[i].size()) == spec.crc) return true;
        return error = 1u + i, false;
    }
};

/* What a fight with several opponents keeps when the next one comes (0x4a4138cc, docs/FIGHT_GAUNTLET.md). */
struct FightCarry {
    uint32_t number = 0, wins[2] = {0, 0};
    float health = 0.0f;
    Sf2FightScore score{};
    int32_t perfect = 0;
    float charge[2] = {0.0f, 0.0f};                         /* of the magic, and how many are ready */
    int32_t magics[2] = {0, 0};
};

extern "C" { extern char *fake_heap_end; }                  /* of devkitARM: where sbrk stops */
/* The large pieces of a fight. A console has about 32 MB of ordinary and 32 MB of linear memory: a fight fills the first and leaves 10 MB of the
 * second, the shop does the opposite. The largest piece goes into the second one, the others only when the first would become short, and any of
 * them takes the other memory before the fight is refused. */
class FightMemory {
    void *at = nullptr;
    static constexpr size_t kLeft = 4u << 20, kLeast = 3u << 20;    /* linear memory for the pictures of the effects and of the bottom screen */
    static constexpr size_t kOrdinary = 6u << 20;           /* what is to stay of the ordinary memory */
    /* From the end of what malloc has taken to the end of the memory. */
    static size_t ordinary() { return static_cast<size_t>(fake_heap_end - static_cast<char *>(sbrk(0))) + static_cast<size_t>(mallinfo().keepcost); }
public:
    size_t size = 0;                                        /* and where it lies: said by the checks */
    bool linear = false;
    enum Place { kFirst, kSecond, kFree };                  /* the ordinary memory, the linear one, whichever has room */
    void *take(size_t bytes, Place place) {
        give();
        const bool short_of = place == kFree && ordinary() < bytes + kOrdinary;
        linear = (place == kSecond || short_of) && linearSpaceFree() > bytes + (short_of ? kLeast : kLeft) && (at = linearMemAlign(bytes, 16)) != nullptr;
        if (!at) at = std::malloc(bytes);
        if (!at) linear = (at = linearMemAlign(bytes, 16)) != nullptr;
        size = at ? bytes : 0u;
        return at;
    }
    void give() {
        if (linear) linearFree(at);
        else std::free(at);
        at = nullptr;
        size = 0;
        linear = false;
    }
    operator void *() const { return at; }
};

struct Arena {
    Sf2FightSession session;
    FightMemory block, perk_block, child_block;
    MoveEffects smoke;
    uint32_t shakes = 0;                                    /* <ShakeScreen> of the Moves in this fight */
    /* The listeners of the Actions. Channel 15, ShakeScreen: 0x4a40773c -> 0x4a455bcc -> 0x4a3f0660, the same shake as after a hard hit. */
    static void on_action(void *context, Sf2MoveUpdateModel *model, uint32_t channel, Sf2MoveUpdateAction *action, Sf2MoveUpdateModel *) {
        if ((channel != 15u && (channel < 7u || channel > 9u)) || !model || !action) return;
        auto &arena = *static_cast<Arena *>(context);
        const auto *const who = reinterpret_cast<const Sf2FightModel *>(model);
        if (channel == 7u) { arena.smoke.call(arena.session, action->id, who); return; }
        if (channel == 8u) { arena.smoke.stop(arena.session, action->id, who); return; }
        if (channel == 9u) { arena.smoke.leave(arena.session, action->id, who); return; }
        const Sf2FightMove *move = who->current;
        const char *const trigger = arena.smoke.trigger_of(action->id);
        const Sf2MoveText name = trigger ? Sf2MoveText{trigger, static_cast<uint32_t>(std::strlen(trigger))} : move && move->names.count ? move->names.items[0] : Sf2MoveText{};
        Sf2FightHitShake shake;
        if (!name.length || !arena.smoke.shake(name, action->base.value, shake)) return;
        sf2_fight_camera_shake(&arena.touches.camera, &shake);
        ++arena.shakes;
    }
    Visuals flying[SF2_FIGHT_CHILDREN];     /* of the children that are alive, in the order of sf2_fight_session_children */
    uint32_t flying_count = 0, thrown_count = 0, hidden_frames = 0;     /* the last one: how long the opponent was invisible */
    size_t block_size = 0;
    uint32_t perks_given = 0, perks_met = 0;        /* of the player and of the opponent, with Triggers */
    Visuals visuals[2];
    PixelSpriteAdapterState sprites[2];
    Sf2ModelSpriteAdapter adapters[2];
    SoundLog sounds;
    TouchLog touches;
    RoundLog rounds;
    Sf2FightResults results{};          /* of the fight that ended */
    Sf2FightPrize prize{};
    FightDrops drops;                   /* the page behind the money; the game fills it when the fight is over */
    Sf2FightBar bars[2];            /* the health bars, 0x4a3fddf0 */
    uint32_t bar_round = 0;         /* round of the last bar reset */
    FightScene *location = nullptr;
    const BattleSpec *battle = nullptr;
    const char *names[2] = {"", ""};
    const char *voices[2] = {"Male", "Male"};       /* Male, Female or none: whose cries the Moves ask for */
    uint32_t pivot = 0;             /* node NPivot of the player, BindingNode of the camera */
    Sf2FightMarks marks[2];         /* won rounds, 0x4a40193c and 0x4a401e64 */
    Sf2MoveAudio audio;
    bool sent[2][kKeys];            /* keys the fight believes are held */
    uint32_t frames = 0, started = 0, error = 0, sparing = 0;
    unsigned controlled = 0;        /* the fighter of the player */
    bool brain = true;              /* the other one has a brain */
    bool training = false;          /* a fight of type 0 (dojo, bag): 0x4a40fab0 no damage, no critical, shock or disarm; 0x4a4162c4 no end */
    FightReward rewards[2] = {};    /* defeat, victory */
    int64_t coin_unit = 1;          /* old coins in one that is drawn (sf2_account_unit) */
    int64_t experience[2] = {0, 0};
    Sf2FightPlayer player{};
    Sf2FightRules quick{};
    float resisted[2] = {1.0f, 1.0f};   /* by the resistance of the player: sf2_resistance_factors, sf2/ascension.h */
    Sf2BattleRules battle_rules{};  /* <Rules> that act during the fight (sf2/battle_rules.h) */
    RuleViews rule_views;           /* and what the screen shows of them */
    MagicRing magic, thrown;        /* of the player, on the bottom screen */
    const Sf2Tree *stages = nullptr;        /* stages.xml, the name of the fight there ("": none) and the draw of its RandomRules */
    const char *stage_fight = "";
    uint32_t eclipse = 0;                   /* the mode of the rules of the fight: sf2_tree_rule_in_mode */
    uint32_t drawn = 0;
    bool more = false;              /* an opponent waits behind this one */
    bool next = false;              /* and it is time for it */
    bool taught = false;            /* the player has the six perks that open Moves */
    bool ready = false;

    bool fail(uint32_t code) { error = code; ready = false; return false; }
    /* For the checks of the story only ("+" of sf2_app_request): the state that check_round leaves after the last round of a victory. */
    void win() {
        auto &r = session.round;
        r.wins[0] = r.rules->rounds;
        r.winner = 0u;
        r.over = 1u;
        if (r.notify) r.notify(r.context, SF2_ROUND_LABEL_NONE, 0u);
    }

    void destroy() {
        if (block) sf2_fight_session_destroy(&session);
        if (sounds.output) sounds.output->stop_all();
        block.give();
        perk_block.give();
        child_block.give();
        flying_count = thrown_count = hidden_frames = 0;
        smoke.unload();
        for (auto &v : flying) v = Visuals{};
        perks_given = perks_met = 0;
        ready = false;
        for (auto &v : visuals) v = Visuals{};
    }

    /* turned: what the opponent throws or calls is larger than the fight itself (the helpers of the Shogun, 7.5 MB) and gets its place. */
    bool create(const Assets &assets, const FightCarry *carry = nullptr, bool turned = false) {
        destroy();
        next = false;
        drops = FightDrops{};
        touches.bombs = 0u;
        std::memset(sent, 0, sizeof(sent));
        error = 0;
        audio = {on_sound, &sounds};
        if (sounds.output) sounds.output->need(*assets.pack);
        Sf2FightSessionConfig config{};
        for (unsigned i = 0; i < 2; ++i) {
            adapters[i] = {&sprites[i], pixel_sprite_create, pixel_sprite_release};
            auto &f = config.fighters[i];
            f.model = assets.models[i].data();
            f.model_size = assets.models[i].size();
            f.sprites = &adapters[i];
            f.name = i ? Sf2MoveText{"Enemy", 5u} : Sf2MoveText{"Player", 6u};
            f.voice = {voices[i], static_cast<uint32_t>(std::strlen(voices[i]))};
            f.facing = 1;                       /* the round puts both at kRules.start */
            f.side = i ? 0u : 1u;
        }
        config.ring = {battle->left, battle->right, 100, 30};
        config.audio = &audio;
        shakes = 0;
        config.notify = on_action;
        config.notify_context = this;
        config.seed = static_cast<uint32_t>(svcGetSystemTick()) & 0x7fffffffu;
        config.health_key = 0x12345678u;
        touches.session = &session;
        touches.rules = nullptr;
        battle_rules = Sf2BattleRules{};
        rule_views.reset();
        touches.weights = assets.style;
        touches.flash_rows = assets.flashes;
        touches.flash_count = assets.flash_count;
        touches.flash_frames = 0;
        touches.names[0] = names[0];
        touches.names[1] = names[1];
        sf2_fight_spark_init(&touches.spark);
        sf2_fight_drops_init(&touches.drops);
        touches.arrow = Sf2FightArrow{};
        location->restart(svcGetSystemTick());
        const Sf2FightSessionEnemies enemies = {assets.file.data(), assets.turns.data(), assets.turns.size(), on_touch, &touches};
        const Sf2FightSessionHits struck = {assets.hits.data(), assets.hits.size(), read_clock, on_hit, on_effect, &touches};
        rounds.over = false;
        rounds.over_frames = 0;
        rounds.perfect = 0;
        touches.scores[0] = touches.scores[1] = Sf2FightScore{};
        quick = *battle->rules;                 /* nobody waits for ROUND and FIGHT where nobody fights */
        if (assets.act && (!brain || training)) quick.round_frames = quick.label_frames = 1u;
        const Sf2FightSessionRounds staged = {&quick, on_round, &rounds};
        const Sf2FightSessionAi ai = {assets.ai_rules, {nullptr, brain || !assets.act ? battle->tactic : nullptr}, {0u, static_cast<uint8_t>(battle->cheat)}, {taught ? g_assets->loadout_taught : assets.loadouts[0], assets.loadouts[1]},
            assets.tables.empty() ? nullptr : assets.tables.data(), assets.tables.size()};
        Sf2AnimResult rc = sf2_fight_session_size_ai(assets.pack, &config, &struck, &staged, &ai, &block_size);
        if (rc != SF2_ANIM_OK) return fail(20u + static_cast<uint32_t>(rc));
        if (!block.take(block_size, !turned && brain && *stage_fight ? FightMemory::kSecond : FightMemory::kFirst)) return fail(30u);
        rc = sf2_fight_session_build_ai(&session, assets.pack, &config, &enemies, &struck, &staged, &ai, block, block_size);
        if (rc != SF2_ANIM_OK) return fail(40u + static_cast<uint32_t>(rc));
        session.hits.no_damage = training ? 1u : 0u;
        if (sf2_fight_session_set_perks(&session, 1u, battle->perks) != SF2_ANIM_OK) return fail(98u);
        if (battle->loadout && !std::strcmp(battle->loadout, "opponent/PunchingBag") && sf2_fight_session_set_inanimate(&session, 1u) != SF2_ANIM_OK) return fail(99u);
        if ((controlled || !brain) && !share_brains()) return false;
        for (unsigned i = 0; i < 2; ++i) {
            visuals[i].capsules.resize(session.fighters[i].runtime.capsule_count);
            visuals[i].triangles.resize(static_cast<size_t>(session.fighters[i].runtime.triangle_count) * 3u);
        }
        const auto &runtime = session.fighters[0].runtime;
        const char *text = nullptr;
        size_t length = 0;
        for (pivot = 0; pivot < runtime.node_count; ++pivot)
            if (sf2_model_scene_text(runtime.asset, runtime.nodes[pivot].name, &text, &length) == SF2_SCENE_OK && length == 6u &&
                !std::memcmp(text, "NPivot", 6u)) break;
        if (pivot == runtime.node_count) return fail(97u);
        if (assets.act) {                       /* the numbers of the player: level, items, upgrades, rules of the fight */
            if (!assets.read_player(player)) return fail(92u);
            player.numbers.rules = battle->player_rules;
            player.numbers.rule_count = battle->player_rule_count;
            if (sf2_fight_session_set_attributes(&session, 0u, &player.numbers) != SF2_ANIM_OK) return fail(93u);
            if (assets.made_count) {
                Sf2FightChildSpec specs[Assets::kMade];
                for (unsigned n = 0; n < assets.made_count; ++n) {
                    const auto &m = assets.made[n];
                    specs[n] = {m.model.data(), m.model.size(), nullptr, {m.item, static_cast<uint32_t>(std::strlen(m.item))}, m.loadout, m.fighter};
                }
                size_t need = 0;
                if (sf2_fight_children_size(&session, specs, assets.made_count, &need) != SF2_ANIM_OK || !need) return fail(103u);
                if (!turned && block.linear && need > block_size) return create(assets, carry, true);
                if (!child_block.take(need, turned ? FightMemory::kSecond : FightMemory::kFree)) return fail(104u);
                if (sf2_fight_session_give_children(&session, specs, assets.made_count, child_block, need) != SF2_ANIM_OK) return fail(105u);
            }
            if (!smoke.load(session, location->scene.unit, &assets.shown.tree)) return fail(1060u + smoke.why);      /* behind the children: it asks for their Moves too */
            touches.flash_frames = smoke.flash_frames();
            Sf2FightPerk mine[Wearer::kMostPerks], theirs[Wearer::kMostPerks];
            Sf2PerkParameter values[Wearer::kMostValues], own[Wearer::kMostValues];
            Sf2PerkParameter lots[2][Wearer::kMostValues];
            const uint32_t count = assets.drawn_perks(0u, mine, assets.rule_perks(mine, assets.wearer.worn_perks(mine, assets.wearer.trigger_perks(mine), own)), lots[0]),
                met = assets.drawn_perks(1u, theirs, assets.warrior_perks(theirs, values), lots[1]);
            if (count + met && !training) {                 /* <NoPerks> of both fights of the dojo: no perk and no enchantment of either */
                const Sf2FightPerks perks = {assets.wearer.fight_perks, {mine, theirs}, {count, met}, assets.named->rows, assets.named->count};
                size_t need = 0;
                if (sf2_fight_perks_size(&session, &perks, &need) != SF2_ANIM_OK || !need) return fail(100u);
                if (!perk_block.take(need, FightMemory::kFree)) return fail(101u);
                if (sf2_fight_session_give_perks(&session, &perks, perk_block, need) != SF2_ANIM_OK) return fail(102u);
                perks_given = count;
                perks_met = met;
            }
        }
        /* The model of the player goes on to the next opponent with its charge (+0x6ec) and its ready magic (+0x6f0), and 0x4a4138cc gives the new
         * opponent those of the one before (+0x1f8, +0x1fc, 0x4a40b788). RechargeMagicEachRound comes behind it, at the start of the round. */
        for (unsigned i = 0; carry && i < 2; ++i) {
            session.hurt[i].magic = carry->charge[i];
            session.live[i]->move.model.producer.owner->model.bullets[0] = carry->magics[i];
        }
        if (assets.act && brain && stages && *stage_fight) {
            uint32_t stage_battle = SF2_TREE_NONE;
            const uint32_t stage_row = sf2_stage_fight(stages, stage_fight, &stage_battle);
            if (const auto ruled = sf2_battle_rules_begin_round(&battle_rules, &session, stages, stage_battle, stage_row, location->spec->width * 0.5f, &drawn, eclipse, assets.lot.round); ruled != SF2_ANIM_OK)
                return fail(110u + static_cast<uint32_t>(ruled));
            for (unsigned i = 0; i < 2; ++i) session.hurt[i].damage_scale = resisted[i];     /* the rule Resistance, 0x4a4c07a8 */
            touches.rules = &battle_rules;
            if (!rule_views.load(battle_rules)) GameFiles::forgive();       /* only a picture is missing */
            quick.rounds = session.rules.rounds;            /* a ChangeFight that was drawn: the marks of the rounds */
            if (battle_rules.tactic && !assets.give_tactic(session, battle_rules.tactic, static_cast<uint8_t>(battle->cheat))) return fail(119u);
        }
        if (carry) {                            /* a fight of its own for the engine: only the player and the count of the rounds go on */
            session.round.number = carry->number;
            for (unsigned i = 0; i < 2; ++i) session.round.wins[i] = carry->wins[i];
            session.hurt[0].health = carry->health;
            sf2_fight_set_health(&session.live[0]->move.model.producer.owner->model, carry->health);
            touches.scores[0] = carry->score;
            rounds.perfect = carry->perfect;
        }
        magic.begin(assets.has_magic() && !(battle_rules.removed_buttons & SF2_BATTLE_BUTTON_MAGIC), carry != nullptr);
        const bool ranged_cd = carry && thrown.there && !(battle_rules.removed_buttons & SF2_BATTLE_BUTTON_RANGED);
        thrown.begin(ranged_cd, false);
        if (ranged_cd) thrown.snap_full();
        const Sf2Vec3 centre = {location->spec->centre[0], location->spec->centre[1], location->spec->centre[2]};
        sf2_fight_camera_init(&touches.camera, &centre);
        ready = true;
        if (!reset_bars(true)) return false;
        return show();
    }

    /* 4a3fd8bc with the sizes of the HUD 4a4011a8, then 4a403bcc: at the start,
     * and when 4a4162c4 begins the next round (0x4a3fe6c0 resets both panels). */
    bool reset_bars(bool made) {
        for (unsigned i = 0; i < 2; ++i) {
            const float health = session.hurt[i].health;
            if ((made && sf2_fight_bar_init(&bars[i], health, 282.0f, 275.0f, -3.0f) != SF2_FIGHT_BAR_OK) ||
                sf2_fight_bar_reset(&bars[i], health) != SF2_FIGHT_BAR_OK)
                return fail(95u);
            if (made && sf2_fight_marks_init(&marks[i], i, static_cast<int32_t>(quick.rounds), HudMarks::mark_width())) return fail(96u);
            /* Announcements Time 60, Combo Time 90 and MinHits 3 of internalSettings.xml. */
            if (made) sf2_fight_messages_init(&touches.messages[i], i, 400.0f / kHudUnit, 60, 90, 3);
            else sf2_fight_messages_round(&touches.messages[i]);
            if (made) sf2_fight_style_init(&touches.styles[i]);
            else sf2_fight_style_round(&touches.styles[i]);
        }
        bar_round = session.round.number;
        return true;
    }

    /* The keys go to one fighter, the brain to the other one. */
    bool share_brains() {
        for (unsigned i = 0; i < 2; ++i) {
            const bool thinks = brain && i != controlled;
            const auto rc = sf2_fight_session_set_mind(&session, i, thinks ? battle->tactic : nullptr, static_cast<uint8_t>(battle->cheat));
            if (rc != SF2_ANIM_OK) return fail(90u + static_cast<uint32_t>(rc));
        }
        return true;
    }

    bool show() {
        const uint64_t begun = svcGetSystemTick();
        const bool shown = show_figures();
        spent[2] += svcGetSystemTick() - begun;
        return shown;
    }
    bool show_figures() {
        for (unsigned i = 0; i < 2; ++i)
            if (sf2_model_scene_build_outline(&session.fighters[i].runtime, visuals[i].capsules.data(),
                    visuals[i].capsules.size(), visuals[i].triangles.data(), visuals[i].triangles.size()) != SF2_SCENE_OK)
                return fail(60u);
        Sf2FightChildView views[SF2_FIGHT_CHILDREN];
        hidden_frames += !sf2_fight_session_visible(&session, 1u);
        const uint32_t alive = child_block ? sf2_fight_session_children(&session, views, SF2_FIGHT_CHILDREN) : 0u;
        flying_count = 0;
        for (uint32_t i = 0; i < alive; ++i) {
            thrown_count = std::max(thrown_count, views[i].serial);
            if (!views[i].shown) continue;
            auto &v = flying[flying_count++];
            v.capsules.resize(views[i].runtime->capsule_count);
            v.triangles.resize(static_cast<size_t>(views[i].runtime->triangle_count) * 3u);
            if (sf2_model_scene_build_outline(views[i].runtime, v.capsules.data(), v.capsules.size(), v.triangles.data(), v.triangles.size()) != SF2_SCENE_OK) return fail(61u);
        }
        return true;
    }

    /* One frame of the fight. Releases come first, then directions, then the
     * attack buttons, so a direction and an attack of one frame combine. */
    /* <NoButton>: the button of the player does nothing (0x4a4c0ffc). In the order of read_keys. */
    bool removed(int32_t key) const {
        static constexpr uint32_t order[4] = {SF2_BATTLE_BUTTON_PUNCH, SF2_BATTLE_BUTTON_KICK, SF2_BATTLE_BUTTON_MAGIC, SF2_BATTLE_BUTTON_RANGED};
        for (unsigned i = 0; i < 4u; ++i) if ((battle_rules.removed_buttons & order[i]) && key == sf2_input_3ds_action_key(i)) return true;
        return false;
    }
    /* InvertJoystick, 0x4a408088: the eight directions, 1 to 8, each for the opposite one. */
    int32_t turned(unsigned fighter, int32_t key) const {
        return battle_rules.inverted && fighter == 0u && key >= 1 && key <= 8 ? (key + 3) % 8 + 1 : key;
    }
    /* draws: false when another update follows before the picture, the figures are then not worked out. */
    uint64_t spent[3] = {};                 /* ticks: the fight of the engine, the location with the effects, the figures */
    bool advance(const bool held[2][kKeys], bool draws = true) {
        if (!ready) return false;
        /* 0x4a51d524: EndFightDialog has +0x130 set (4a3efc74, 4a31b608) and puts the byte 0x4a8efd9c, on which 0x4a416f4c leaves at once: under the
         * results the fight, the camera and the location stand. */
        if (rounds.over_frames) {
            ++rounds.over_frames;
            ++frames;
            if (drops.open) drops.step(); else sf2_fight_results_update(&results);
            return true;
        }
        const uint64_t begun = svcGetSystemTick();
        for (int pressed = 0; pressed < 2; ++pressed)
            for (unsigned i = 0; i < 2; ++i)
                for (unsigned key = 1; key < kKeys; ++key) {
                    if (i == controlled && removed(static_cast<int32_t>(key))) continue;
                    if (held[i][key] == sent[i][key] || held[i][key] != (pressed != 0)) continue;
                    const auto rc = sf2_fight_session_key(&session, i, turned(i, static_cast<int32_t>(key)), held[i][key]);
                    if (rc != SF2_ANIM_OK) return fail(70u + static_cast<uint32_t>(rc));
                    sent[i][key] = held[i][key];
                }
        for (const auto *model : session.live) started += model->state.pending.move != 0u;
        sf2_fight_spark_tick(&touches.spark, 1.0f / 60.0f);      /* the actions of the nodes run before the fight, always */
        /* 0x4a416f88: the pause of a hit stops the fight, the messages and the camera go on. */
        const bool fights = !touches.camera.pause_active;
        uint32_t combos[2] = {session.hurt[0].combo.shown, session.hurt[1].combo.shown};
        const auto rc = fights ? sf2_fight_session_frame(&session) : SF2_ANIM_OK;
        if (rc != SF2_ANIM_OK) return fail(80u + static_cast<uint32_t>(rc));
        const uint64_t fought = svcGetSystemTick();
        spent[0] += fought - begun;
        if (fights) touches.feed.frame(session);
        magic.pressed = sent[controlled][sf2_input_3ds_action_key(2u)];
        if (fights) magic.step(session.hurt[controlled].magic, session.live[controlled]->move.model.producer.owner->model.bullets[0]);     /* 0x4a4180e8, behind the Moves */
        if (float part; fights && !(battle_rules.removed_buttons & SF2_BATTLE_BUTTON_RANGED) && sf2_fight_session_cooldown(&session, controlled, 15u, &part)) {
            thrown.there = true;                                /* from the first stance on */
            thrown.follow(part);
        }
        thrown.pressed = sent[controlled][sf2_input_3ds_action_key(3u)];
        if (fights) {                                           /* 4a416a08, 4a416aa0 */
            sf2_fight_drops_step(&touches.drops);
            location->update(session.fight.factor);
            sf2_fight_spark_settle(&touches.spark);
            smoke.step(session, session.fight.factor);
        }
        spent[1] += svcGetSystemTick() - fought;
        ++frames;
        rounds.slow_frames += session.round.slow;
        sparing += brain && session.fight.round_stage == SF2_ROUND_STAGE_FIGHT &&
            session.live[controlled ^ 1u]->move.model.producer.spare == SF2_MOVE_SPARE_YES;
        /* 0x4a4162c4: after a round of several, or in a Survival after a fight of one round, the next opponent comes. */
        if (more && !session.round.winner && (rounds.over ? !rounds.over_frames : session.round.number != bar_round)) next = true;
        if (next) return show();
        if (rounds.over) touches.feed.end(session);
        if (rounds.over && (rounds.over_frames || !touches.feed.waits()) && !rounds.over_frames++) {
            /* 0x4a40cab4 -> 0x4a6c48e0: the Reward of the outcome, the bonuses, the dialog. */
            Sf2FightScore &score = touches.scores[0];
            score.perfect = rounds.perfect;
            score.combo = std::max(score.combo, touches.messages[0].best_combo);
            const FightReward &reward = rewards[rounds.winner ? 0 : 1];
            prize = Sf2FightPrize{};
            Sf2FightPrizeFactors factors = g_assets->prize_factors;
            factors.style = g_assets->style_prizes[touches.styles[0].best];
            sf2_fight_prize_add_unit(&prize, &factors, &score, reward.money, sf2_fight_prize_base(reward.prize_base, reward.money, g_assets->prize_share), coin_unit);
            Sf2FightPrize shown = prize;
            for (int64_t &gold : shown.gold) gold /= coin_unit;
            sf2_fight_results_init(&results, &shown);
            if (sounds.output) sounds.output->stop_loops();     /* 0x4a4162c4 -> 0x4a22e068 */
        }
        if (rounds.over_frames) { if (drops.open) drops.step(); else sf2_fight_results_update(&results); }
        if (fights) rule_views.update(battle_rules, session.round.running, touches.messages, session.fight.factor);
        if (session.round.number != bar_round) {
            if (sounds.output) sounds.output->stop_loops();     /* 0x4a4160ac */
            smoke.clear();                                      /* 0x4a4ab55c -> 0x4a4a6cf8 */
            if (!reset_bars(false)) return false;
        }
        /* 0x4a48a58c: a combo whose time is over is told with 0 hits. */
        for (unsigned i = 0; i < 2; ++i)
            if (combos[i] && !session.hurt[i].combo.shown)
                sf2_fight_messages_combo(&touches.messages[i], 0, static_cast<int32_t>(session.hurt[i].combo_time));
        /* 4a3fe5e4 and 4a3fe5ec: bars and messages run while the panel does (+0x158). LifeBarMin is internalSettings 0.01.
         * Once rounds.over is set, check_round has already called clear_flags (restoring HP to 1.0), so freeze the bars while an achievement popup delays the results screen. */
        for (unsigned i = 0; i < 2 && fights && session.round.clock && !rounds.over; ++i)
            sf2_fight_bar_update(&bars[i], session.hurt[i].health, 0.01f, session.fight.factor ? session.fight.factor : 1u);
        for (unsigned i = 0; i < 2 && fights && session.round.clock; ++i)      /* 4a403ca4 */
            sf2_fight_style_update(&touches.styles[i], &g_assets->style_rules, session.fight.factor ? session.fight.factor : 1u);
        for (unsigned i = 0; i < 2 && session.round.clock; ++i) sf2_fight_messages_update(&touches.messages[i]);
        /* 4a4162c4 -> 4a3fe654: in the same frame that counts the round. */
        for (unsigned i = 0; i < 2; ++i) sf2_fight_marks_update(&marks[i], static_cast<int32_t>(session.round.wins[i]));
        const auto &runtime = session.fighters[0].runtime;
        const bool stood = touches.camera.pause_active != 0u;
        sf2_fight_camera_step(&touches.camera, &location->scene, &runtime.com_position, &session.fighters[1].runtime.com_position,
                              runtime.nodes[pivot].position.x, kHudUnit);
        sf2_fight_arrow_step(&touches.arrow, &touches.camera, &location->scene, runtime.nodes[pivot].position.x, g_assets->arrow_flashing);
        if (stood && !touches.camera.pause_active) sf2_fight_drops_release(&touches.drops, &session.manager.random_state);
        if (draws) return show();
        hidden_frames += !sf2_fight_session_visible(&session, 1u);
        return true;
    }

    uint32_t move_number(unsigned i) const {
        const auto *move = ready || (block && error) ? session.live[i]->current : nullptr;
        return move ? static_cast<uint32_t>(move - session.pack->moves) + 1u : 0u;
    }

    void move_name(unsigned i, char *out, size_t size) const {
        const uint32_t n = move_number(i);
        const Sf2MoveText text = n ? session.pack->moves[n - 1u].names.items[0] : Sf2MoveText{"-", 1u};
        std::snprintf(out, size, "%.*s", static_cast<int>(text.length), text.data);
    }
};

/* A -> Punch, B -> Kick, X -> Magic, Y -> Ranged; Circle Pad or D-pad -> one
 * of the eight directions. */
inline void read_keys(u32 held, bool out[kKeys]) {
    static const u32 buttons[4] = {KEY_A, KEY_B, KEY_X, KEY_Y};
    for (unsigned i = 0; i < 4; ++i)
        if (held & buttons[i]) out[sf2_input_3ds_action_key(i)] = true;
    int dx = ((held & KEY_DRIGHT) ? 1 : 0) - ((held & KEY_DLEFT) ? 1 : 0);
    int dy = ((held & KEY_DUP) ? 1 : 0) - ((held & KEY_DDOWN) ? 1 : 0);
    if (!dx && !dy) {
        circlePosition circle{};
        hidCircleRead(&circle);
        const int x = circle.dx, y = circle.dy;
        if (x * x + y * y > kStickThreshold * kStickThreshold) {
            /* Eight equal sectors: an axis counts above tan(22.5 deg) of the other. */
            const int ax = x < 0 ? -x : x, ay = y < 0 ? -y : y;
            if (ax * 1000 > ay * 414) dx = x < 0 ? -1 : 1;
            if (ay * 1000 > ax * 414) dy = y < 0 ? -1 : 1;
        }
    }
    const int32_t direction = sf2_input_direction_key(dx, dy);
    if (direction) out[direction] = true;
}

struct Projection { float x, y; };

/* What both fighters look like now, for both eyes (figure_mesh.h); made for the first eye of a picture. */
struct Figures {
    FigureMesh::Figure of[2], flying[8];
    /* scale: of the view, for lines that would be thinner than a pixel. */
    void make(unsigned i, const Sf2ModelRuntime &f, const Visuals &visuals, float scale) {
        of[i] = FigureMesh::add(visuals.capsules.data(), f.capsule_count, visuals.triangles.data(), f.triangle_count, 1.0f / scale);
    }
    /* What was thrown. */
    void make_flying(unsigned i, const Visuals &visuals, float scale) {
        flying[i] = FigureMesh::add(visuals.capsules.data(), static_cast<uint32_t>(visuals.capsules.size()), visuals.triangles.data(), static_cast<uint32_t>(visuals.triangles.size() / 3u), 1.0f / scale);
    }
};

inline void draw_arena_and_fighters(
    const Arena &arena, const FightScene &location, const HitSparks &sparks, Figures &figures, float eye,
    bool overlay_skeleton, uint32_t &out_caps, uint32_t &out_tris)
{
    out_caps = 0;
    out_tris = 0;
    /* While ROUND is shown the location stands under the shade of the label without the fighters. */
    const bool empty = !arena.ready || (arena.session.round.label_shown && arena.session.round.label == SF2_ROUND_LABEL_ROUND);
    const Sf2FightCamera &camera = arena.touches.camera;
    FightScene::View models{};
    /* The fighters are flat, on the plane of the ground, as in the original picture. Their Z is not shown:
     * in a fight it wanders by hundreds of units, and as a shift between the eyes it made them float. */
    const auto proj3 = [&](const Sf2Vec3 &p) { return Projection{models.model_x(p.x), models.model_y(p.y)}; };
    const SceneSpec &scene = *location.spec;
    /* The opaque ground belongs to the last layer, or to the last but one under rays of light. */
    uint32_t front = scene.layer_count;
    float ground = 240.0f;
    /* Not behind the fighters: the coloured rectangle of the sky of shadow_gate is no ground, and with it the fog over the bridge was not drawn. */
    uint32_t nearest = 0;
    while (nearest < scene.layer_count && !scene.layers[nearest].models) ++nearest;
    while (front > nearest && ground >= 240.0f) --front, ground = location.ground(location.view(camera, scene.layers[front], eye), scene.layers[front]);
    for (uint32_t number = 0; number < scene.layer_count; ++number) {
    const SceneLayer &layer = scene.layers[number];
    /* What is drawn over the fighters (rays of light with a factor of 0.1) stays on their plane: behind them it would be seen through them. */
    const FightScene::View view = location.view(camera, layer, number > nearest ? 0.0f : eye);
    if (!layer.models) {
        location.draw(view, layer, number >= front ? 240.0f : ground, ground, !number);
        location.draw_leaves(view, layer, ground);
        continue;
    }
    models = view;
    /* The layer of the fighters may have pictures (the place of the Titan, the waterfall): its batch is made with the layer, before the node of
     * the fighters (0x4a429e30), so they stand behind them. */
    location.draw(view, layer, number >= front ? 240.0f : ground, ground, false);
    location.draw_leaves(view, layer, ground);
    const float scale = view.scale;
    if (!empty) arena.smoke.draw(view, true);
    if (!empty) arena.rule_views.draw_area(arena.battle_rules, view.x, view.y, scale, scene.height, scene.floor);
    if (!empty && !ui::Screen::eye) {
        FigureMesh::clear();
        for (unsigned i = 0; i < 2u; ++i) figures.make(i, arena.session.fighters[i].runtime, arena.visuals[i], scale);
        for (unsigned i = 0; i < arena.flying_count && i < 8u; ++i) figures.make_flying(i, arena.flying[i], scale);
    }
    for (int fidx = 0; fidx < 2; ++fidx) {
        if (empty) break;
        const auto &f = arena.session.fighters[fidx];
        if (sf2_fight_session_visible(&arena.session, static_cast<uint32_t>(fidx))) {
            FigureMesh::draw(figures.of[fidx], scale, scale, view.model_x(0.0f), view.model_y(0.0f), scene.colour, ui::Screen::wide);
            out_caps += f.runtime.capsule_count;
            out_tris += f.runtime.triangle_count;
        }

        if (overlay_skeleton) {
            for (uint32_t i = 0; i < f.runtime.edge_count; ++i) {
                const auto &e = f.runtime.edges[i];
                if (e.kind != 0u) continue;
                const Projection a = proj3(f.runtime.nodes[e.end1].position);
                const Projection b = proj3(f.runtime.nodes[e.end2].position);
                C2D_DrawLine(a.x, a.y, kSkeletonOverlay, b.x, b.y, kSkeletonOverlay, 1.0f, 0.0f);
            }
            for (uint32_t k = 0; k < f.model.animation.loop.attacking_count; ++k) {
                const uint32_t ei = f.model.storage.edges[k];
                if (ei < f.runtime.edge_count) {
                    const auto &e = f.runtime.edges[ei];
                    const Projection a = proj3(f.runtime.nodes[e.end1].position);
                    const Projection b = proj3(f.runtime.nodes[e.end2].position);
                    C2D_DrawLine(a.x, a.y, kAttackOverlay, b.x, b.y, kAttackOverlay, 3.0f, 0.0f);
                }
            }
        }
    }
    for (uint32_t i = 0; !empty && i < arena.flying_count && i < 8u; ++i) {
        FigureMesh::draw(figures.flying[i], scale, scale, view.model_x(0.0f), view.model_y(0.0f), scene.colour, ui::Screen::wide);
        out_caps += static_cast<uint32_t>(arena.flying[i].capsules.size());
        out_tris += static_cast<uint32_t>(arena.flying[i].triangles.size() / 3u);
    }
    if (!empty) {
        sparks.draw_drops(arena.touches.drops, view);
        arena.smoke.draw(view, false);
    }
    }
    if (!empty) {
        arena.smoke.draw_flash(arena.touches.spark, models);
        sparks.draw_flash(arena.touches.spark, models);
        location.draw_arrow(arena.touches.arrow, camera);
    }
    if (!empty) {
        RuleViews::darken(arena.battle_rules, arena.session.round.running);
        arena.rule_views.draw_ringout(arena.battle_rules, models.x, models.y, models.scale, scene.width, scene.height, scene.floor);
    }
}

struct Hud {
    HudLabels labels;
    HudBars bars;
    HudTimer timer;
    HudMarks marks;
    HudFaces faces;
    HudIcons icons;
    HudMessages messages;
    HudResults results;
    HudStyle style;
    bool load() { return labels.load() && bars.load() && timer.load() && marks.load() && messages.load() &&
        results.load() && style.load() && icons.load(); }
    void destroy() { labels.destroy(); bars.destroy(); timer.destroy(); marks.destroy(); faces.destroy(); messages.destroy(); results.destroy(); style.destroy(); icons.destroy(); }
};

/* The original HUD 0x4a406ad4: the timer, then the panel of each fighter (Shadow on the
 * left, Kenji on the right) in its Z order: bar 0, marks 2, portrait 3, name 6, messages 7. Then the labels. */
inline void draw_round(const Arena &arena, const Hud &hud, const ui::Atlas &common, const ui::Font &font, const ui::Font &title, const char *const words[7])
{
    if (!arena.ready) return;
    const auto &r = arena.session.round;
    if (r.label_shown && r.label == SF2_ROUND_LABEL_ROUND) {
        hud.labels.draw(r.label, r.number);
        return;
    }
    if (arena.rounds.over_frames) {         /* 0x4a40cab4 hides the HUD and opens the dialog */
        if (arena.drops.open) { hud.results.draw_drops(font, common, arena.drops, arena.rounds.winner, words[6]); return; }
        hud.results.draw(font, common, words, arena.results, arena.touches.scores[0], arena.rounds.winner, arena.experience[arena.rounds.winner ? 0 : 1]);
        return;
    }
    hud.timer.draw(r.seconds);
    draw_names(title, arena.names);
    arena.rule_views.draw(arena.battle_rules);
    for (unsigned i = 0; i < 2; ++i) {
        if (!arena.battle_rules.no_bar[i]) hud.bars.draw(arena.bars[i], i);
        hud.style.draw(arena.touches.styles[i], i);
        hud.marks.draw(arena.marks[i]);
        hud.faces.draw(i);
        hud.messages.draw(arena.touches.messages[i], arena.rule_views.picture());
    }
    hud.icons.draw();
    if (r.label_shown) {
        hud.labels.draw(r.label, r.number);
    }
}
