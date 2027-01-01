#include "sf2/fight_session.h"
#include "sf2/pow2.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Two fighters that hurt each other on the files of the application, native
 * build: long fights with random keys in one block, health checked after every
 * hit. Arguments: pack, two models, turn file, hit file. */

#define CHECK(cond) do { if (!(cond)) { fprintf(stderr, "line %d: %s\n", __LINE__, #cond); return 1; } } while (0)

static Sf2FightSession session;
static uint32_t sounds, hits, blocked, critical, heads, effects, named, clock_reads, now;

static void on_sound(void *context, const Sf2MoveSoundCall *call)
{
    (void)context;
    sounds += call->name->length != 0u;
}

static uint32_t read_clock(void *context)
{
    if (context != &session) abort();
    ++clock_reads;
    return now;
}

static void on_hit(void *context, uint32_t target, const Sf2HitRecord *r)
{
    if (context != &session || target > 1u || r != &session.hurt[target].record || !r->present) abort();
    const Sf2FightHitModel *h = &session.hurt[target];
    if (!(h->health >= 0.0f) || h->health > 1.0f || !(r->damage >= 0.0f) || (r->block && r->critical)) abort();
    if (r->target_edge > session.fighters[target].runtime.edge_count) abort();
    if (!r->move || r->move > session.fight.move_count || !r->defense.length) abort();
    ++hits;
    blocked += r->block;
    critical += r->critical;
    heads += r->head;
}

static void on_effect(void *context, uint32_t target, const Sf2HitEffectRequest *e, float scale,
                      const Sf2MoveUpdateAction *action)
{
    if (context != &session || target > 1u || !e->present || scale != 1.0f) abort();
    ++effects;
    named += sf2_fight_hits_effect(&session.hit_data, action).length != 0u;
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
        uint32_t word;
        memcpy(&word, &s->hurt[i].health, 4u);
        h = (h ^ word) * 16777619u;
    }
    return h ^ s->manager.random_state;
}

int main(int argc, char **argv)
{
    CHECK(sf2_pow2f(3.0f) == 8.0f && sf2_pow2f(-1.0f) == 0.5f && sf2_pow2f(0.0f) == 1.0f && sf2_pow2f(200.0f) > 3.0e38f &&
          sf2_pow2f(-200.0f) == 0.0f && sf2_pow2f(1.0f) == 2.0f && sf2_pow2f(-126.0f) > 0.0f);
    const Sf2FightHitSettings settings = {.combo_hits = 3u, .combo_time = 2u};
    Sf2HitCombo combo = {0u, 0u, 0u, 0u, 0u};
    CHECK(!sf2_hit_combo_tick(&combo, &settings));
    CHECK(!sf2_hit_combo_add(&combo, &settings) && !sf2_hit_combo_add(&combo, &settings));
    CHECK(sf2_hit_combo_add(&combo, &settings) && combo.shown == 3u && combo.active);
    CHECK(!sf2_hit_combo_tick(&combo, &settings) && !sf2_hit_combo_tick(&combo, &settings));
    CHECK(sf2_hit_combo_tick(&combo, &settings) && !combo.active && combo.last == 3u && !combo.hits);
    CHECK(sf2_fight_hit(NULL, NULL, NULL, NULL) == SF2_ANIM_ARGUMENT);
    CHECK(sf2_fight_hit_model_enter(NULL, NULL, NULL, 0u) == SF2_ANIM_ARGUMENT);

    CHECK(argc == 6);
    size_t sizes[5];
    void *files[5];
    for (int i = 0; i < 5; ++i) CHECK((files[i] = read_all(argv[i + 1], &sizes[i])) != NULL);
    Sf2FightPack *pack;
    CHECK(sf2_fight_pack_open(&pack, files[0], sizes[0]) == SF2_ANIM_OK && pack);
    const Sf2MoveAudio audio = {on_sound, NULL};
    const Sf2FightSessionConfig config = {
        {{files[1], sizes[1], NULL, {"Player", 6u}, {"Male", 4u}, -65.0f, 1, 1u, {0u, 0u, 0u}},
         {files[2], sizes[2], NULL, {"Enemy", 5u}, {"Male", 4u}, 65.0f, -1, 0u, {0u, 0u, 0u}}},
        {-400.0f, 400.0f, 100, 30}, &audio, NULL, NULL, 0x53463221u, 0x12345678u};
    const Sf2FightSessionEnemies enemies = {files[0], files[3], sizes[3], NULL, NULL};
    const Sf2FightSessionHits struck = {files[4], sizes[4], read_clock, on_hit, on_effect, &session};
    size_t size = 0u;
    CHECK(sf2_fight_session_size_hits(pack, &config, &struck, &size) == SF2_ANIM_OK && size);
    void *block = malloc(size);
    CHECK(block);

    uint32_t first = 0u, frames = 0u, dead = 0u, fallen = 0u;
    static uint8_t seen[1024];
    for (uint32_t round = 0u; round < 8u; ++round) {
        memset(block, 0xcd, size);
        CHECK(sf2_fight_session_build_hits(&session, pack, &config, &enemies, &struck, block, size) == SF2_ANIM_OK);
        CHECK(session.struck && session.hurt[0].health == 1.0f && session.hit_data.event_count);
        state = round < 2u ? 777u : 4242u + round;                      /* the first two fights must be equal */
        uint8_t held[2][19] = {{0}};
        for (uint32_t f = 0u; f < 4000u; ++f, ++frames) {
            now = 0x5f000000u + f * 16u + (round < 2u ? 0u : round << 20);
            for (uint32_t i = 0u; i < 2u; ++i) {
                if (draw(6u)) continue;
                uint32_t key = draw(3u) ? 13u + draw(2u) : 1u + draw(17u);
                held[i][key] ^= 1u;
                CHECK(sf2_fight_session_key(&session, i, (int32_t)key, held[i][key]) == SF2_ANIM_OK);
            }
            Sf2AnimResult rc = sf2_fight_session_frame(&session);
            if (rc != SF2_ANIM_OK) {
                fprintf(stderr, "round %u, frame %u: rc=%d, %.*s / %.*s\n", round, f, (int)rc,
                        (int)session.live[0]->current->names.items[0].length, session.live[0]->current->names.items[0].data,
                        (int)session.live[1]->current->names.items[0].length, session.live[1]->current->names.items[0].data);
                return 1;
            }
            for (uint32_t i = 0u; i < 2u; ++i) {
                seen[session.live[i]->current - pack->moves] = 1u;
                fallen += session.live[i]->state.gates.physics_active;
                for (uint32_t n = 0u; n < session.fighters[i].runtime.node_count; ++n) {
                    const Sf2Vec3 p = session.fighters[i].runtime.nodes[n].position;
                    CHECK(p.x == p.x && p.y == p.y && p.z == p.z);
                }
            }
        }
        dead += (uint32_t)session.hurt[0].dead + session.hurt[1].dead;
        if (round == 0u) first = digest(&session);
        if (round == 1u) CHECK(digest(&session) == first);
        sf2_fight_session_destroy(&session);
    }
    uint32_t kinds = 0u;
    for (uint32_t i = 0u; i < pack->move_count; ++i) kinds += seen[i];
    CHECK(hits > 100u && blocked && critical && heads && effects == named && effects && clock_reads && dead && fallen && sounds);
    printf("test_fight_hit: PASS, %u frames, %u different Moves, %u hits (%u guarded, %u critical, %u head), %u effects, "
           "%u clock reads, %u fighters without health, %u frames of falling, block %zu\n",
           frames, kinds, hits, blocked, critical, heads, effects, clock_reads, dead, fallen, size);
    for (int i = 0; i < 5; ++i) free(files[i]);
    free(block);
    return 0;
}
