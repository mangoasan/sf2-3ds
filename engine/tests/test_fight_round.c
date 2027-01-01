#include "sf2/fight_session.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Whole fights on the files of the application, native build: random keys in
 * every stage, the order of the stages and the count of the rounds checked
 * from outside. Arguments: pack, two models, turn file, hit file. */

#define CHECK(cond) do { if (!(cond)) { fprintf(stderr, "line %d: %s\n", __LINE__, #cond); return 1; } } while (0)

static Sf2FightSession session;
static uint32_t now, labels[16], numbers, winners, ends, hits, sounds;

static void on_sound(void *context, const Sf2MoveSoundCall *call)
{
    (void)context;
    sounds += call->name->length != 0u;
}

static uint32_t read_clock(void *context)
{
    (void)context;
    return now;
}

static void on_hit(void *context, uint32_t target, const Sf2HitRecord *r)
{
    if (context != &session || target > 1u || !r->present || session.round.fight->round_stage != SF2_ROUND_STAGE_FIGHT) abort();
    ++hits;
}

static void on_round(void *context, uint32_t label, uint32_t value)
{
    if (context != &session || label >= 16u) abort();
    if (label == SF2_ROUND_LABEL_NONE) {
        if (value > 1u || session.round.wins[value] != session.rules.rounds) abort();
        winners |= 1u << value;
        ++ends;
        return;
    }
    if (label == SF2_ROUND_LABEL_ROUND && value != session.round.number) abort();
    if (label == SF2_ROUND_LABEL_ROUND && value > numbers) numbers = value;
    ++labels[label];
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
    return h ^ s->manager.random_state ^ s->round.number ^ (uint32_t)s->round.ticks;
}

int main(int argc, char **argv)
{
    CHECK(sf2_fight_round_begin(NULL) == SF2_ANIM_ARGUMENT && sf2_fight_round_frame(NULL, NULL, NULL) == SF2_ANIM_ARGUMENT);
    CHECK(argc == 6);
    size_t sizes[5];
    void *files[5];
    for (int i = 0; i < 5; ++i) CHECK((files[i] = read_all(argv[i + 1], &sizes[i])) != NULL);
    Sf2FightPack *pack;
    CHECK(sf2_fight_pack_open(&pack, files[0], sizes[0]) == SF2_ANIM_OK && pack);
    const Sf2MoveAudio audio = {on_sound, NULL};
    const Sf2FightSessionConfig config = {
        {{files[1], sizes[1], NULL, {"Player", 6u}, {"Male", 4u}, 0.0f, 1, 1u, {0u, 0u, 0u}},
         {files[2], sizes[2], NULL, {"Enemy", 5u}, {"Male", 4u}, 0.0f, 1, 0u, {0u, 0u, 0u}}},
        {200.0f, 1736.0f, 100, 30}, &audio, NULL, NULL, 0x53463221u, 0x12345678u};
    const Sf2FightSessionEnemies enemies = {files[0], files[3], sizes[3], NULL, NULL};
    const Sf2FightSessionHits struck = {files[4], sizes[4], read_clock, on_hit, NULL, &session};
    Sf2FightRules rules = {2u, 20, 1.0f, 7u, 0.1f, {{868.0f, -94.0f, 0.0f}, {1068.0f, -94.0f, 0.0f}}, 100u, 70u, {0.0f, 0.5f}};
    const Sf2FightSessionRounds staged = {&rules, on_round, &session};
    size_t size = 0u, plain = 0u;
    CHECK(sf2_fight_session_size_hits(pack, &config, &struck, &plain) == SF2_ANIM_OK);
    CHECK(sf2_fight_session_size_rounds(pack, &config, &struck, &staged, &size) == SF2_ANIM_OK && size > plain);
    void *block = malloc(size);
    CHECK(block);
    const Sf2FightSessionRounds nothing = {NULL, NULL, NULL};
    CHECK(sf2_fight_session_build_rounds(&session, pack, &config, &enemies, &struck, &nothing, block, size) == SF2_ANIM_ARGUMENT);
    CHECK(sf2_fight_session_frame(&session) == SF2_ANIM_ARGUMENT);
    rules.slow_factor = 0u;
    CHECK(sf2_fight_session_build_rounds(&session, pack, &config, &enemies, &struck, &staged, block, size) == SF2_ANIM_ARGUMENT);
    rules.slow_factor = 7u;
    CHECK(sf2_fight_session_build_rounds(&session, pack, &config, &enemies, &struck, &staged, block, size - 1u) == SF2_ANIM_RANGE);

    uint32_t first = 0u, frames = 0u, slow = 0u, rounds = 0u, dead = 0u;
    for (uint32_t fight = 0u; fight < 10u; ++fight) {
        memset(block, 0xcd, size);
        rules.rounds = fight < 2u ? 2u : 1u + fight % 3u;
        rules.seconds = fight == 5u ? 1 : 99;
        CHECK(sf2_fight_session_build_rounds(&session, pack, &config, &enemies, &struck, &staged, block, size) == SF2_ANIM_OK);
        CHECK(session.round.number == 1u && session.fight.round_stage == SF2_ROUND_STAGE_WAIT && !session.live[0]->current);
        state = fight < 2u ? 777u : 4242u + fight;                      /* the first two fights must be equal */
        uint8_t held[2][19] = {{0}};
        uint32_t stage = SF2_ROUND_STAGE_WAIT, over = 0u, f = 0u;
        for (; f < 40000u && over < 400u; ++f, ++frames) {
            now = 0x5f000000u + f * 16u + (fight < 2u ? 0u : fight << 20);
            for (uint32_t i = 0u; i < 2u; ++i) {
                if (draw(6u)) continue;
                uint32_t key = draw(3u) ? 13u + draw(2u) : draw(4u) ? (session.fighters[i].runtime.com_position.x <
                    session.fighters[i ^ 1u].runtime.com_position.x ? 3u : 7u) : 1u + draw(17u);
                held[i][key] ^= 1u;
                CHECK(sf2_fight_session_key(&session, i, (int32_t)key, held[i][key]) == SF2_ANIM_OK);
            }
            const uint32_t number = session.round.number;
            Sf2AnimResult rc = sf2_fight_session_frame(&session);
            if (rc != SF2_ANIM_OK) {
                fprintf(stderr, "fight %u, frame %u, stage %u: rc=%d\n", fight, f, stage, (int)rc);
                return 1;
            }
            const uint32_t next = session.fight.round_stage;
            CHECK(next == stage || next == stage + 1u || (stage == SF2_ROUND_STAGE_END && next == SF2_ROUND_STAGE_START));
            CHECK(session.round.number == number || (stage == SF2_ROUND_STAGE_END && session.round.number == number + 1u));
            CHECK(session.round.wins[0] + session.round.wins[1] <= session.round.number);
            stage = next;
            slow += session.round.slow;
            over += session.round.over;
            CHECK(session.fight.factor == (session.round.slow ? 7u : 1u));
            for (uint32_t i = 0u; i < 2u; ++i) {
                dead += session.hurt[i].dead;
                for (uint32_t n = 0u; n < session.fighters[i].runtime.node_count; ++n) {
                    const Sf2Vec3 p = session.fighters[i].runtime.nodes[n].position;
                    CHECK(p.x == p.x && p.y == p.y && p.z == p.z);
                }
            }
        }
        CHECK(session.round.over);
        rounds += session.round.number;
        if (fight == 0u) first = digest(&session);
        if (fight == 1u) CHECK(digest(&session) == first);
        sf2_fight_session_destroy(&session);
    }
    CHECK(ends == 10u && winners == 3u && labels[SF2_ROUND_LABEL_FIGHT] == rounds && labels[SF2_ROUND_LABEL_ROUND] == rounds &&
          labels[SF2_ROUND_LABEL_TIME] && numbers >= 3u && slow && dead && hits && sounds);
    printf("test_fight_round: PASS, %u frames, 10 fights, %u rounds, %u hits, %u slow frames, %u by time, %u perfect, %u great, "
           "block %zu\n", frames, rounds, hits, slow, labels[SF2_ROUND_LABEL_TIME], labels[SF2_ROUND_LABEL_PERFECT],
           labels[SF2_ROUND_LABEL_GREAT], size);
    for (int i = 0; i < 5; ++i) free(files[i]);
    free(block);
    return 0;
}
