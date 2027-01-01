#include "sf2/fight_session.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Whole fights against a brain with tables, native build under ASan/UBSan. The numbers of the Tactic outside of
 * the file are written out here and need not be those of Standard. Arguments: pack, two models, turn file, hit
 * file, SFTT file, checksum of the pack. */

#define CHECK(cond) do { if (!(cond)) { fprintf(stderr, "line %d: %s\n", __LINE__, #cond); return 1; } } while (0)

static Sf2FightSession session;
static uint32_t now, ends, hits, state;

static void on_sound(void *context, const Sf2MoveSoundCall *call) { (void)context; (void)call; }
static uint32_t read_clock(void *context) { (void)context; return now; }
static void on_hit(void *context, uint32_t target, const Sf2HitRecord *r) { (void)context; (void)target; (void)r; ++hits; }
static void on_round(void *context, uint32_t label, uint32_t value) { (void)context; (void)value; ends += label == SF2_ROUND_LABEL_NONE; }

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

static uint32_t draw(uint32_t below)
{
    state = state * 1103515245u + 12345u;
    return (state >> 16) % below;
}

static uint32_t digest(const Sf2FightSession *s)
{
    uint32_t h = 2166136261u ^ s->manager.random_state;
    for (uint32_t i = 0u; i < 2u; ++i)
        for (uint32_t n = 0u; n < s->fighters[i].runtime.node_count; ++n) {
            const unsigned char *p = (const unsigned char *)&s->fighters[i].runtime.nodes[n].position;
            for (size_t k = 0u; k < sizeof(Sf2Vec3); ++k) h = (h ^ p[k]) * 16777619u;
        }
    return h;
}

#define FLAT(base) {(base), 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1u}

int main(int argc, char **argv)
{
    CHECK(argc == 8);
    size_t sizes[6];
    void *files[6];
    for (int i = 0; i < 6; ++i) CHECK((files[i] = read_all(argv[i + 1], &sizes[i])) != NULL);
    const uint32_t sum = (uint32_t)strtoul(argv[7], NULL, 10);
    Sf2FightPack *pack;
    CHECK(sf2_fight_pack_open(&pack, files[0], sizes[0]) == SF2_ANIM_OK && pack);

    Sf2TacticTables tables;
    unsigned char *raw = files[5];
    CHECK(sf2_tactic_tables_open(&tables, raw, sizes[5], sum, pack->move_count) == SF2_ANIM_OK && tables.header->step == 5u);
    CHECK(sf2_tactic_tables_open(&tables, raw, sizes[5], sum + 1u, pack->move_count) == SF2_ANIM_FORMAT);
    CHECK(sf2_tactic_tables_open(&tables, raw, sizes[5] - 4u, sum, pack->move_count) == SF2_ANIM_FORMAT);
    CHECK(sf2_tactic_tables_open(&tables, raw, 64u, sum, pack->move_count) == SF2_ANIM_FORMAT);
    CHECK(sf2_tactic_tables_open(&tables, raw + 1, sizes[5], sum, pack->move_count) == SF2_ANIM_ARGUMENT);
    raw[sizes[5] / 2u] ^= 1u;
    CHECK(sf2_tactic_tables_open(&tables, raw, sizes[5], sum, pack->move_count) == SF2_ANIM_FORMAT);
    raw[sizes[5] / 2u] ^= 1u;

    const Sf2MoveAudio audio = {on_sound, NULL};
    const Sf2FightSessionConfig config = {
        {{files[1], sizes[1], NULL, {"Player", 6u}, {"Male", 4u}, 0.0f, 1, 1u, {0u, 0u, 0u}},
         {files[2], sizes[2], NULL, {"Enemy", 5u}, {"Male", 4u}, 0.0f, 1, 0u, {0u, 0u, 0u}}},
        {200.0f, 1736.0f, 100, 30}, &audio, NULL, NULL, 0x53463221u, 0x12345678u};
    const Sf2FightSessionEnemies enemies = {files[0], files[3], sizes[3], NULL, NULL};
    const Sf2FightSessionHits struck = {files[4], sizes[4], read_clock, on_hit, NULL, NULL};
    Sf2FightRules rules = {2u, 40, 1.0f, 7u, 0.1f, {{868.0f, -94.0f, 0.0f}, {1068.0f, -94.0f, 0.0f}}, 100u, 70u, {0.0f, 0.0f}};
    const Sf2FightSessionRounds staged = {&rules, on_round, NULL};
    const Sf2TacticWeight weights[2] = {{{"JumpUp", 6u}, FLAT(1.0f)}, {{"", 0u}, FLAT(100.0f)}};
    const Sf2Tactic tactic = {3.0f, 1.0f, weights, 2u, {FLAT(0.0f), FLAT(0.0f)}, {FLAT(0.0f), FLAT(0.0f)}, {FLAT(0.0f), FLAT(0.0f)}};
    Sf2FightAiRules shared = {sum, NULL, 0u, {"NPivot", 6u}, 0.4f};
    Sf2FightSessionAi ai = {&shared, {NULL, &tactic}, {0u, 0u}, {0u, 1u}, files[5], sizes[5]};
    size_t size = 0u, plain = 0u;
    CHECK(sf2_fight_session_size_ai(pack, &config, &struck, &staged, &ai, &size) == SF2_ANIM_OK);
    ai.tables = NULL;
    CHECK(sf2_fight_session_size_ai(pack, &config, &struck, &staged, &ai, &plain) == SF2_ANIM_OK && size > plain);
    ai.tables = files[5];
    void *block = malloc(size);
    CHECK(block);
#define BUILD(bytes) sf2_fight_session_build_ai(&session, pack, &config, &enemies, &struck, &staged, &ai, block, (bytes))
    CHECK(BUILD(size - 1u) == SF2_ANIM_RANGE);

    uint32_t first = 0u, frames = 0u, answers = 0u, chance = 0u, kinds = 0u;
    for (uint32_t fight = 0u; fight < 10u; ++fight) {
        memset(block, 0xcd, size);
        const uint32_t both = fight >= 7u, idle = fight == 2u;
        ai.tactics[0] = both ? &tactic : NULL;
        ai.loadout[0] = (uint8_t)(fight % 3u);
        ai.loadout[1] = 1u;
        if (fight < 2u) ai.loadout[0] = 2u;
        CHECK(BUILD(size) == SF2_ANIM_OK);
        state = fight < 2u ? 777u : 4242u + fight;              /* the first two fights must be equal */
        uint8_t held[19] = {0};
        uint32_t over = 0u;
        for (uint32_t f = 0u; f < 40000u && over < 40u; ++f, ++frames) {
            now = 0x5f000000u + f * 16u;
            if (!idle && !both && !draw(6u)) {
                const uint32_t key = draw(3u) ? 13u + draw(2u) : draw(4u) ? (session.fighters[0].runtime.com_position.x <
                    session.fighters[1].runtime.com_position.x ? 3u : 7u) : 1u + draw(17u);
                held[key] ^= 1u;
                CHECK(sf2_fight_session_key(&session, 0u, (int32_t)key, held[key]) == SF2_ANIM_OK);
            }
            if (f == 900u && fight == 5u)                        /* another hand, and back */
                CHECK(sf2_fight_session_set_mind(&session, 1u, NULL, 0u) == SF2_ANIM_OK &&
                      sf2_fight_session_set_mind(&session, 0u, &tactic, 0u) == SF2_ANIM_OK);
            const Sf2AnimResult rc = sf2_fight_session_frame(&session);
            if (rc != SF2_ANIM_OK) { fprintf(stderr, "fight %u, frame %u: rc=%d\n", fight, f, (int)rc); return 1; }
            for (uint32_t i = 0u; i < 2u; ++i)
                if (session.minds[i].tactic && session.table_minds[i].decision >= 0) kinds |= 1u << session.table_minds[i].decision;
            over += session.round.over;
        }
        CHECK(session.round.over);
        answers += session.table_minds[0].answers + session.table_minds[1].answers;
        chance += session.ai.decisions;
        if (fight == 0u) first = digest(&session);
        if (fight == 1u) CHECK(digest(&session) == first);
        sf2_fight_session_destroy(&session);
    }
    CHECK(ends == 10u && hits && answers > 100u && chance > 100u);
    printf("test_fight_tactic_table: PASS, %u frames, 10 fights, %u answers, %u left to chance, kinds %#x, %u hits, block %zu (%zu without tables)\n",
           frames, answers, chance, kinds, hits, size, plain);
    for (int i = 0; i < 6; ++i) free(files[i]);
    free(block);
    return 0;
}
