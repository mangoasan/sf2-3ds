#include "sf2/fight_session.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Whole fights against the brain, native build: the files of the application and
 * the Tactic Beginner written out. The player presses random keys, or nothing,
 * or has a brain too. Arguments: pack, two models, turn file, hit file, checksum
 * of the pack, pairs of Moves with a TacticEquivalent. */

#define CHECK(cond) do { if (!(cond)) { fprintf(stderr, "line %d: %s\n", __LINE__, #cond); return 1; } } while (0)

static Sf2FightSession session;
static uint32_t now, ends, winners, hits;

static void on_sound(void *context, const Sf2MoveSoundCall *call) { (void)context; (void)call; }
static uint32_t read_clock(void *context) { (void)context; return now; }

static void on_hit(void *context, uint32_t target, const Sf2HitRecord *r)
{
    (void)context;
    if (target > 1u || !r->present) abort();
    ++hits;
}

static void on_round(void *context, uint32_t label, uint32_t value)
{
    (void)context;
    if (label != SF2_ROUND_LABEL_NONE) return;
    winners |= 1u << value;
    ++ends;
}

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

static uint32_t state;
static uint32_t draw(uint32_t below)
{
    state = state * 1103515245u + 12345u;
    return (state >> 16) % below;
}

static uint32_t digest(const Sf2FightSession *s)
{
    uint32_t h = 2166136261u;
    for (uint32_t i = 0u; i < 2u; ++i) {
        const Sf2ModelRuntime *r = &s->fighters[i].runtime;
        for (uint32_t n = 0u; n < r->node_count; ++n) {
            const unsigned char *p = (const unsigned char *)&r->nodes[n].position;
            for (size_t k = 0u; k < sizeof(Sf2Vec3); ++k) h = (h ^ p[k]) * 16777619u;
        }
    }
    return h ^ s->manager.random_state ^ s->ai.decisions;
}

#define FLAT(base) {(base), 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1u}

static int numbers(void)
{
    Sf2TacticState s = {0};
    s.health = s.enemy_health = 1.0f;
    Sf2TacticValue v = FLAT(800.0f);
    CHECK(sf2_tactic_value(&v, &s) == 800.0f);
    v.limit = 1600.0f; v.antilimit = 400.0f; v.distance = 0.002f; v.shift = -0.25f;
    s.distance = 375.0f;
    CHECK(sf2_tactic_value(&v, &s) == 1200.0f);
    s.distance = 5000.0f;
    CHECK(sf2_tactic_value(&v, &s) == 1600.0f);
    s.distance = 0.0f;
    CHECK(sf2_tactic_value(&v, &s) == 700.0f);
    v.shift = -7.0f;
    CHECK(sf2_tactic_value(&v, &s) == 400.0f);
    v.linear = 0u; v.shift = 1.0f;
    CHECK(sf2_tactic_value(&v, &s) == 1200.0f);
    v.shift = -1.0f;
    CHECK(sf2_tactic_value(&v, &s) == 600.0f);
    v.linear = 2u;
    CHECK(sf2_tactic_value(&v, &s) == 0.0f);

    const Sf2TacticWeight weights[2] = {{{"A", 1u}, FLAT(0.0f)}, {{"", 0u}, FLAT(5.0f)}};
    Sf2Tactic t = {3.0f, 1.0f, weights, 2u, {FLAT(0.0f), FLAT(0.0f)}, {FLAT(0.0f), FLAT(0.0f)}, {FLAT(0.0f), FLAT(0.0f)}};
    const uint8_t none[3] = {0u, 1u, 0u}, one[3] = {0u, 1u, 2u};
    uint32_t random = 1234u, picked = 0u;
    sf2_tactic_pick(&t, &s, none, 3u, &random, &picked);
    CHECK(picked == SF2_MOVE_SELECT_NONE && random == 1234u);
    for (uint32_t k = 0u; k < 100u; ++k) {
        sf2_tactic_pick(&t, &s, one, 3u, &random, &picked);
        CHECK(picked == 2u && random != 1234u);
    }
    sf2_tactic_pick(&t, &s, one, 0u, &random, &picked);
    CHECK(picked == SF2_MOVE_SELECT_NONE);
    return 0;
}

int main(int argc, char **argv)
{
    if (numbers()) return 1;
    CHECK(argc >= 7 && (argc - 7) % 2 == 0);
    size_t sizes[5];
    void *files[5];
    for (int i = 0; i < 5; ++i) CHECK((files[i] = read_all(argv[i + 1], &sizes[i])) != NULL);
    Sf2TacticEquivalent equivalents[8];
    uint32_t equivalent_count = 0u;
    for (int i = 7; i < argc && equivalent_count < 8u; i += 2)
        equivalents[equivalent_count++] = (Sf2TacticEquivalent){(uint32_t)atoi(argv[i]), (uint32_t)atoi(argv[i + 1])};
    Sf2FightPack *pack;
    CHECK(sf2_fight_pack_open(&pack, files[0], sizes[0]) == SF2_ANIM_OK && pack);
    const Sf2MoveAudio audio = {on_sound, NULL};
    const Sf2FightSessionConfig config = {
        {{files[1], sizes[1], NULL, {"Player", 6u}, {"Male", 4u}, 0.0f, 1, 1u, {0u, 0u, 0u}},
         {files[2], sizes[2], NULL, {"Enemy", 5u}, {"Male", 4u}, 0.0f, 1, 0u, {0u, 0u, 0u}}},
        {200.0f, 1736.0f, 100, 30}, &audio, NULL, NULL, 0x53463221u, 0x12345678u};
    const Sf2FightSessionEnemies enemies = {files[0], files[3], sizes[3], NULL, NULL};
    const Sf2FightSessionHits struck = {files[4], sizes[4], read_clock, on_hit, NULL, NULL};
    Sf2FightRules rules = {2u, 30, 1.0f, 7u, 0.1f, {{868.0f, -94.0f, 0.0f}, {1068.0f, -94.0f, 0.0f}}, 100u, 70u, {0.0f, 0.0f}};
    const Sf2FightSessionRounds staged = {&rules, on_round, NULL};
    const Sf2TacticWeight weights[5] = {{{"BackHandflip", 12u}, FLAT(1.0f)}, {{"WallJump_50", 11u}, FLAT(1.0f)},
        {{"WallJump_100", 12u}, FLAT(1.0f)}, {{"Retreat", 7u}, FLAT(1.0f)}, {{"", 0u}, FLAT(100.0f)}};
    const Sf2Tactic beginner = {3.0f, 1.0f, weights, 5u, {FLAT(0.0f), FLAT(0.0f)}, {FLAT(0.0f), FLAT(0.0f)}, {FLAT(0.0f), FLAT(0.0f)}};
    Sf2FightAiRules shared = {(uint32_t)strtoul(argv[6], NULL, 10), equivalents, equivalent_count, {"NPivot", 6u}, 0.4f};
    Sf2FightSessionAi ai = {&shared, {NULL, &beginner}, {0u, 1u}, {0u, 0u}, NULL, 0u};
    size_t size = 0u, plain = 0u;
    CHECK(sf2_fight_session_size_rounds(pack, &config, &struck, &staged, &plain) == SF2_ANIM_OK);
    CHECK(sf2_fight_session_size_ai(pack, &config, &struck, &staged, &ai, &size) == SF2_ANIM_OK && size > plain);
    void *block = malloc(size);
    CHECK(block);

    /* Refusals: no rules of the brains, rules of another pack, an unknown node, a short block. */
    const Sf2FightSessionAi nobody = {NULL, {NULL, NULL}, {0u, 0u}, {0u, 0u}, NULL, 0u};
#define BUILD(brain, bytes) sf2_fight_session_build_ai(&session, pack, &config, &enemies, &struck, &staged, (brain), block, (bytes))
    CHECK(BUILD(&nobody, size) == SF2_ANIM_ARGUMENT && sf2_fight_session_frame(&session) == SF2_ANIM_ARGUMENT);
    CHECK(BUILD(NULL, size) == SF2_ANIM_ARGUMENT);
    ++shared.pack_checksum;
    CHECK(BUILD(&ai, size) == SF2_ANIM_FORMAT);
    --shared.pack_checksum;
    shared.node = (Sf2MoveText){"NPivo", 5u};
    CHECK(BUILD(&ai, size) == SF2_ANIM_UNSUPPORTED);
    shared.node = (Sf2MoveText){"NPivot", 6u};
    CHECK(BUILD(&ai, size - 1u) == SF2_ANIM_RANGE);

    uint32_t first = 0u, frames = 0u, decisions = 0u, spared = 0u, moves = 0u, beaten = 0u;
    for (uint32_t fight = 0u; fight < 12u; ++fight) {
        memset(block, 0xcd, size);
        const uint32_t idle = fight == 2u, both = fight >= 9u;
        ai = (Sf2FightSessionAi){&shared, {both ? &beginner : NULL, &beginner}, {0u, !both && fight % 2u == 0u}, {0u, 0u}, NULL, 0u};
        CHECK(BUILD(&ai, size) == SF2_ANIM_OK);
        CHECK(session.thinking && session.rules.memory[1] == 1.0f && session.hurt[1].half_life == 3.0f &&
              session.rules.memory[0] == (both ? 1.0f : 0.0f));
        state = fight < 2u ? 777u : 4242u + fight;              /* the first two fights must be equal */
        const uint32_t twin = fight < 2u;
        if (twin) session.minds[1].cheat = 1u;
        uint8_t held[19] = {0};
        uint32_t over = 0u, f = 0u, stage = 0u;
        const Sf2FightMove *last = NULL;
        for (; f < 40000u && over < 60u; ++f, ++frames) {
            now = 0x5f000000u + f * 16u + (twin ? 0u : fight << 20);
            if (!idle && !both && !draw(6u)) {
                uint32_t key = draw(3u) ? 13u + draw(2u) : draw(4u) ? (session.fighters[0].runtime.com_position.x <
                    session.fighters[1].runtime.com_position.x ? 3u : 7u) : 1u + draw(17u);
                held[key] ^= 1u;
                CHECK(sf2_fight_session_key(&session, 0u, (int32_t)key, held[key]) == SF2_ANIM_OK);
            }
            const uint32_t before = session.ai.decisions, waiting = session.fight.round_stage;
            Sf2AnimResult rc = sf2_fight_session_frame(&session);
            if (rc != SF2_ANIM_OK) {
                fprintf(stderr, "fight %u, frame %u, stage %u: rc=%d\n", fight, f, stage, (int)rc);
                return 1;
            }
            stage = session.fight.round_stage;
            over += session.round.over;
            /* It decides only while the fight is on and the delay has run out. */
            if (session.ai.decisions != before) {
                CHECK(waiting == SF2_ROUND_STAGE_FIGHT);
                CHECK(both || session.live[1]->delay == -1);
                CHECK(!both || session.ai.decisions <= before + 2u);
            }
            if (waiting == SF2_ROUND_STAGE_FIGHT && stage == SF2_ROUND_STAGE_FIGHT &&
                session.fighters[1].model.move.model.producer.spare == SF2_MOVE_SPARE_YES) {
                ++spared;
                CHECK(session.hurt[0].health <= 0.4f && session.minds[1].cheat);
            }
            moves += session.live[1]->current != last;
            last = session.live[1]->current;
        }
        CHECK(session.round.over);
        decisions += session.ai.decisions;
        beaten += session.round.winner == 1u;
        if (fight == 0u) first = digest(&session);
        if (fight == 1u) CHECK(digest(&session) == first);
        sf2_fight_session_destroy(&session);
    }
    CHECK(ends == 12u && winners && beaten && hits && decisions > 300u && spared && moves > 300u);
    printf("test_fight_ai: PASS, %u frames, 12 fights, %u decisions, %u Moves of the brain, %u hits, %u sparing frames, "
           "%u fights won by it, block %zu\n", frames, decisions, moves, hits, spared, beaten, size);
    for (int i = 0; i < 5; ++i) free(files[i]);
    free(block);
    return 0;
}
