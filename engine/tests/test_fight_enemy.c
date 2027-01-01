#include "sf2/fight_session.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Two fighters that see each other on the files of the application, native
 * build: long fights with random keys in one block, touches counted.
 * Arguments: pack, two models, turn file. */

#define CHECK(cond) do { if (!(cond)) { fprintf(stderr, "line %d: %s\n", __LINE__, #cond); return 1; } } while (0)

static uint32_t sounds, notes;
static void on_sound(void *context, const Sf2MoveSoundCall *call)
{
    (void)context;
    sounds += call->name->length != 0u;
}

static void on_note(void *context, Sf2MoveUpdateModel *model, uint32_t channel, Sf2MoveUpdateAction *action,
                    Sf2MoveUpdateModel *target)
{
    (void)context; (void)model; (void)channel; (void)action; (void)target;
    ++notes;
}

static uint32_t touches, ignored, whole;
static Sf2FightSession session;
static void on_hit(void *context, const Sf2FightContact *c)
{
    if (context != &session || c->attacker + c->target != 1u || c->attacker > 1u) abort();
    const Sf2FightModel *attacker = session.live[c->attacker];
    if (c->interval >= attacker->current->pose->interval_count ||
        attacker->current->intervals[c->interval].type != SF2_INTERVAL_ATTACK ||
        attacker->member_word_20 != c->interval + 1u) abort();
    if (!c->place.target_edge) ++whole;
    else if (c->place.target_edge > session.fighters[c->target].runtime.edge_count ||
             !session.fighters[c->target].runtime.edges[c->place.target_edge - 1u].collisible ||
             c->place.attacking_edge > session.fighters[c->attacker].runtime.edge_count) abort();
    ++touches;
    ignored += c->ignored;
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

static uint32_t state = 12345u;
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
    return h ^ s->manager.random_state;
}

int main(int argc, char **argv)
{
    /* Capsules: a point on the axis, an end beside it, far away, thin lines. */
    const Sf2SceneNode nodes[4] = {{.position = {0.0f, 0.0f, 0.0f}}, {.position = {10.0f, 0.0f, 0.0f}},
                                   {.position = {5.0f, -5.0f, 3.0f}}, {.position = {5.0f, 5.0f, 3.0f}}};
    Sf2SceneEdge one = {.end1 = 0u, .end2 = 1u, .radius = 1.0f}, two = {.end1 = 2u, .end2 = 3u, .radius = 1.0f};
    Sf2HitCapsule a, b;
    Sf2Vec3 point = {0.0f, 0.0f, 0.0f}, nearest = {0.0f, 0.0f, 0.0f};
    sf2_hit_capsule(&one, nodes, &a);
    sf2_hit_capsule(&two, nodes, &b);
    CHECK(sf2_hit_capsules_touch(&a, &b, &point, &nearest) && point.x == 5.0f && point.y == 0.0f && nearest.x == 5.0f);
    a.radius = b.radius = 0.0f;
    point.x = 0.0f;
    CHECK(sf2_hit_capsules_touch(&a, &b, &point, &nearest) && point.x == 5.0f && nearest.y == 0.0f);
    b.first.y = 1.5f;
    CHECK(!sf2_hit_capsules_touch(&a, &b, &point, &nearest));
    a.radius = b.radius = 1.0f;
    CHECK(sf2_hit_capsules_touch(&a, &b, &point, &nearest) && point.y == 1.5f);
    b.first.y = 2.5f;
    CHECK(!sf2_hit_capsules_touch(&a, &b, &point, &nearest));
    CHECK(!sf2_hit_search(NULL, NULL, 0u, NULL, NULL));
    CHECK(sf2_fight_pack_directions(NULL, NULL, NULL, 0u, NULL, 0u) == SF2_ANIM_ARGUMENT);
    int32_t direction = 0;
    CHECK(sf2_move_direction_of(NULL, NULL, 1, &direction) == SF2_ANIM_ARGUMENT);

    CHECK(argc == 5);

    size_t sizes[4];
    void *files[4];
    for (int i = 0; i < 4; ++i) CHECK((files[i] = read_all(argv[i + 1], &sizes[i])) != NULL);
    Sf2FightPack *pack;
    CHECK(sf2_fight_pack_open(&pack, files[0], sizes[0]) == SF2_ANIM_OK && pack);
    const Sf2MoveAudio audio = {on_sound, NULL};
    const Sf2FightSessionConfig config = {
        {{files[1], sizes[1], NULL, {"Player", 6u}, {"Male", 4u}, -65.0f, 1, 1u, {0u, 0u, 0u}},
         {files[2], sizes[2], NULL, {"Enemy", 5u}, {"Male", 4u}, 65.0f, -1, 0u, {0u, 0u, 0u}}},
        {-400.0f, 400.0f, 100, 30}, &audio, on_note, NULL, 0x53463221u, 0x12345678u};
    size_t size = 0u;
    CHECK(sf2_fight_session_size_enemies(pack, &config, &size) == SF2_ANIM_OK && size);
    const Sf2FightSessionEnemies enemies = {files[0], files[3], sizes[3], on_hit, &session};
    CHECK(sf2_fight_session_frame(&session) == SF2_ANIM_ARGUMENT);
    void *block = malloc(size);
    CHECK(block);

    uint32_t first = 0u, started = 0u, frames = 0u;
    static uint8_t seen[1024];
    for (uint32_t round = 0u; round < 4u; ++round) {
        memset(block, 0xcd, size);
        CHECK(sf2_fight_session_build_enemies(&session, pack, &config, &enemies, block, size) == SF2_ANIM_OK);
        state = round < 2u ? 777u : 4242u + round;                      /* the first two fights must be equal */
        uint8_t held[2][19] = {{0}};
        for (uint32_t f = 0u; f < 6000u; ++f, ++frames) {
            for (uint32_t i = 0u; i < 2u; ++i) {
                if (draw(round == 3u ? 12u : 6u)) continue;
                uint32_t key = 1u + draw(17u);
                held[i][key] ^= 1u;
                CHECK(sf2_fight_session_key(&session, i, (int32_t)key, held[i][key]) == SF2_ANIM_OK);
            }
            const uint32_t before = session.live[0]->state.pending.move;
            Sf2AnimResult rc = sf2_fight_session_frame(&session);
            if (rc != SF2_ANIM_OK) {
                fprintf(stderr, "frame %u: rc=%d, %.*s / %.*s\n", f, (int)rc,
                        (int)session.live[0]->current->names.items[0].length, session.live[0]->current->names.items[0].data,
                        (int)session.live[1]->current->names.items[0].length, session.live[1]->current->names.items[0].data);
                return 1;
            }
            started += before != 0u;
            for (uint32_t i = 0u; i < 2u; ++i) seen[session.live[i]->current - pack->moves] = 1u;
        }
        if (round == 0u) first = digest(&session);
        if (round == 1u) CHECK(digest(&session) == first);
        sf2_fight_session_destroy(&session);
    }
    uint32_t kinds = 0u;
    for (uint32_t i = 0u; i < pack->move_count; ++i) kinds += seen[i];
    CHECK(started && sounds && kinds > 20u && touches > 10u);
    printf("test_fight_enemy: PASS, %u frames, %u different Moves, %u sounds, %u notes, %u touches (%u ignored, %u without an edge), block %zu\n",
           frames, kinds, sounds, notes, touches, ignored, whole, size);
    for (int i = 0; i < 4; ++i) free(files[i]);
    free(block);
    return 0;
}
