#include "sf2/fight_triggers.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Whole fights of fighters with Perks on the files of the application, for the sanitizers: random keys, every Perk of the file on
 * both sides with changing steps, many rounds. Refusals and the memory around the block are checked too.
 * Arguments: pack, two models, turn file, hit file, fight_perks.sf2. */

#define CHECK(cond) do { if (!(cond)) { fprintf(stderr, "line %d: %s\n", __LINE__, #cond); return 1; } } while (0)

static Sf2FightSession session;
static uint32_t now, hits;

static uint32_t read_clock(void *context) { (void)context; return now; }
static void on_hit(void *context, uint32_t target, const Sf2HitRecord *r) { (void)context; (void)target; hits += r->present; }

static void *read_all(const char *path, size_t *size)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    *size = (size_t)ftell(f);
    rewind(f);
    void *data = malloc(*size);
    if (data && fread(data, 1, *size, f) != *size) { free(data); data = NULL; }
    fclose(f);
    return data;
}

static uint32_t clears_on_end(const Sf2Tree *tree, const char *perk_name)
{
    for (uint32_t p = sf2_tree_child(tree, 0u, "Perk"); p != SF2_TREE_NONE; p = sf2_tree_next(tree, p, "Perk")) {
        const char *name = sf2_tree_attribute(tree, p, "Name");
        if (!name || strcmp(name, perk_name)) continue;
        for (uint32_t t = sf2_tree_child(tree, p, "Trigger"); t != SF2_TREE_NONE; t = sf2_tree_next(tree, t, "Trigger")) {
            const uint32_t ev = sf2_tree_child(tree, t, "Events");
            if (ev == SF2_TREE_NONE) continue;
            for (uint32_t e = sf2_tree_child(tree, ev, "RoundStageStart"); e != SF2_TREE_NONE; e = sf2_tree_next(tree, e, "RoundStageStart")) {
                const char *st = sf2_tree_attribute(tree, e, "Name");
                if (st && !strcmp(st, "EndStance")) return 1u;
            }
        }
        return 0u;
    }
    return 0u;
}

static uint32_t state;
static uint32_t draw(uint32_t below)
{
    state = state * 1103515245u + 12345u;
    return (state >> 16) % below;
}

int main(int argc, char **argv)
{
    CHECK(argc == 7);
    size_t sizes[6];
    void *files[6];
    for (int i = 0; i < 6; ++i) CHECK((files[i] = read_all(argv[i + 1], &sizes[i])) != NULL);
    const uint8_t *payload;
    uint32_t bytes;
    Sf2Tree tree;
    CHECK(sf2_data_check(files[5], sizes[5], "TREE", SF2_TREE_VERSION, &payload, &bytes) == SF2_DATA_OK && sf2_tree_open(&tree, payload, bytes) == SF2_DATA_OK);
    Sf2FightPack *pack;
    CHECK(sf2_fight_pack_open(&pack, files[0], sizes[0]) == SF2_ANIM_OK && pack);
    const Sf2MoveAudio audio = {NULL, NULL};
    const Sf2FightSessionConfig config = {
        {{files[1], sizes[1], NULL, {"Player", 6u}, {"Male", 4u}, 0.0f, 1, 1u, {0u, 0u, 0u}},
         {files[2], sizes[2], NULL, {"Enemy", 5u}, {"Male", 4u}, 0.0f, 1, 0u, {0u, 0u, 0u}}},
        {200.0f, 1736.0f, 100, 30}, &audio, NULL, NULL, 0x53463221u, 0x12345678u};
    const Sf2FightSessionEnemies enemies = {files[0], files[3], sizes[3], NULL, NULL};
    const Sf2FightSessionHits struck = {files[4], sizes[4], read_clock, on_hit, NULL, NULL};
    const Sf2FightRules rules = {3u, 99, 1.0f, 7u, 0.1f, {{933.0f, -94.0f, 0.0f}, {1003.0f, -94.0f, 0.0f}}, 8u, 6u, {0.0f, 0.5f}};
    const Sf2FightSessionRounds staged = {&rules, NULL, NULL};
    size_t size = 0u, need = 0u, most = 0u;
    CHECK(sf2_fight_session_size_rounds(pack, &config, &struck, &staged, &size) == SF2_ANIM_OK);
    void *block = malloc(size);
    CHECK(block);

    enum { MOST = 16 };                                     /* of one fighter at once; a fight takes the next ones of the file */
    const char *names[64];
    uint32_t count = 0u;
    for (uint32_t n = sf2_tree_child(&tree, 0u, "Perk"); n != SF2_TREE_NONE && count < 64u; n = sf2_tree_next(&tree, n, "Perk"))
        names[count++] = sf2_tree_attribute(&tree, n, "Name");
    CHECK(count >= 2u);
    for (uint32_t i = 0u; i < count; ++i) CHECK(sf2_fight_perk_known(&tree, names[i]) == 1u);
    CHECK(!sf2_fight_perk_known(&tree, "PERK_NOBODY") && !sf2_fight_perk_known(NULL, names[0]) && !sf2_fight_perk_known(&tree, NULL));

    const uint32_t held_count = count < MOST ? count : (uint32_t)MOST, fights = count > MOST ? 8u * (1u + (count - 1u) / MOST) : 8u;
    Sf2FightPerk owned[2][MOST];
    Sf2FightPerks perks = {&tree, {owned[0], owned[1]}, {0u, 0u}, NULL, 0u};
    uint32_t frames = 0u, shown = 0u, pulses = 0u, rounds = 0u, most_icons = 0u;
    for (uint32_t fight = 0u; fight < fights; ++fight) {
        memset(block, 0xcd, size);
        CHECK(sf2_fight_session_build_rounds(&session, pack, &config, &enemies, &struck, &staged, block, size) == SF2_ANIM_OK);
        perks.counts[0] = perks.counts[1] = 0u;
        CHECK(sf2_fight_perks_size(&session, &perks, &need) == SF2_ANIM_OK && !need);
        const Sf2PerkManager *before = session.fight.perks;
        CHECK(sf2_fight_session_give_perks(&session, &perks, NULL, 0u) == SF2_ANIM_OK && session.fight.perks == before);
        CHECK(!sf2_fight_triggers_of(before) && !sf2_fight_session_icons(&session, 0u, NULL, 0u));

        const Sf2PerkParameter own[2] = {{{"Chance", 6u}, {"1", 1u}}, {{"Frames", 6u}, {"90", 2u}}};
        for (uint32_t i = 0u; i < 2u; ++i)
            for (uint32_t k = 0u; k < held_count; ++k)
                owned[i][perks.counts[i]++] = (Sf2FightPerk){names[(fight / 8u * MOST + k) % count], 0u, fight % 4u == 3u ? own : NULL, fight % 4u == 3u ? 2u : 0u};
        for (uint32_t i = 0u; i < 2u && fight % 4u < 3u; ++i)               /* steps where the Perk has them */
            for (uint32_t k = 0u; k < held_count; ++k) {
                owned[i][k].upgrade = (fight + i) % 2u ? 1u + (fight + k) % 9u : 0u;
                Sf2FightPerks one = {&tree, {&owned[i][k], NULL}, {1u, 0u}, NULL, 0u};
                if (sf2_fight_perks_size(&session, &one, &need) == SF2_ANIM_END) owned[i][k].upgrade = 0u;
            }
        CHECK(sf2_fight_perks_size(&session, &perks, &need) == SF2_ANIM_OK && need);
        if (need > most) most = need;
        unsigned char *memory = malloc(need);                               /* exact: the sanitizer sees one byte more */
        CHECK(memory);
        memset(memory, 0xcd, need);
        CHECK(sf2_fight_session_give_perks(&session, &perks, memory, need - 1u) == SF2_ANIM_RANGE);
        CHECK(sf2_fight_session_give_perks(&session, &perks, NULL, need) == SF2_ANIM_ARGUMENT);
        owned[1][0].name = "PERK_NOBODY";
        CHECK(sf2_fight_session_give_perks(&session, &perks, memory, need) == SF2_ANIM_END);
        owned[1][0].name = owned[0][0].name;
        owned[1][0].upgrade = 77u;
        CHECK(sf2_fight_session_give_perks(&session, &perks, memory, need) == SF2_ANIM_END);
        owned[1][0].upgrade = 0u;
        CHECK(sf2_fight_perks_size(&session, &perks, &need) == SF2_ANIM_OK);
        CHECK(sf2_fight_session_give_perks(&session, &perks, memory, need) == SF2_ANIM_OK);
        CHECK(sf2_fight_session_give_perks(&session, &perks, memory, need) == SF2_ANIM_ARGUMENT);      /* once */
        CHECK(sf2_fight_triggers_of(session.fight.perks));

        state = 4242u + fight;
        uint8_t held[2][19] = {{0}};
        uint32_t over = 0u, stage = 0u;
        for (uint32_t f = 0u; f < 24000u && over < 60u; ++f, ++frames) {
            now = 0x5f000000u + f * 16u + (fight << 20);
            for (uint32_t i = 0u; i < 2u; ++i) {
                if (draw(6u)) continue;
                const uint32_t key = draw(3u) ? 13u + draw(2u) : draw(4u) ? (session.fighters[i].runtime.com_position.x <
                    session.fighters[i ^ 1u].runtime.com_position.x ? 3u : 7u) : 1u + draw(17u);
                held[i][key] ^= 1u;
                CHECK(sf2_fight_session_key(&session, i, (int32_t)key, held[i][key]) == SF2_ANIM_OK);
            }
            const Sf2AnimResult rc = sf2_fight_session_frame(&session);
            if (rc != SF2_ANIM_OK) {
                fprintf(stderr, "fight %u, frame %u: rc=%d\n", fight, f, (int)rc);
                return 1;
            }
            over += session.round.over;
            for (uint32_t i = 0u; i < 2u; ++i) {
                Sf2FightIcon icons[32];
                const uint32_t n = sf2_fight_session_icons(&session, i, icons, 32u);
                uint32_t here = 0u;
                for (uint32_t k = 0u; k < n; ++k) {
                    CHECK(icons[k].image && *icons[k].image && icons[k].perk && icons[k].stack && icons[k].gone <= SF2_FIGHT_ICON_FADE + 1u);
                    pulses += icons[k].pulses > 1u;
                    here += !icons[k].gone;
                    /* EndStanceClear: nothing from a Perk that has EndStanceClear is left once the end stances began. */
                    CHECK(!(session.fight.round_stage == SF2_ROUND_STAGE_END && stage == SF2_ROUND_STAGE_END && !icons[k].gone &&
                            clears_on_end(&tree, icons[k].perk)));
                }
                shown += here;
                if (here > most_icons) most_icons = here;
            }
            stage = session.fight.round_stage;
        }
        CHECK(session.round.over);
        rounds += session.round.number;
        sf2_fight_session_destroy(&session);
        free(memory);
    }
    CHECK(hits && shown && rounds > 16u);
    printf("test_fight_triggers: PASS, %u Perks, %u frames, %u fights, %u rounds, %u hits, %u icon frames, %u with pulses, at most %u at once, block %zu\n",
           count, frames, fights, rounds, hits, shown, pulses, most_icons, most);
    for (int i = 0; i < 6; ++i) free(files[i]);
    free(block);
    return 0;
}
