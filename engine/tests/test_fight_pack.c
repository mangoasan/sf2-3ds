#include "sf2/fight_session.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* The files of the application, native build: a long fight with random keys,
 * rebuilt in the same block. Arguments: pack, two models. */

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

static Sf2FightSession session;

int main(int argc, char **argv)
{
    static const int8_t want[3][3] = {{6, 5, 4}, {7, 0, 3}, {8, 1, 2}};
    for (int32_t y = -1; y <= 1; ++y)
        for (int32_t x = -1; x <= 1; ++x) CHECK(sf2_input_direction_key(x, y) == want[y + 1][x + 1]);
    CHECK(sf2_input_direction_key(2, 0) == 0 && sf2_input_direction_key(0, -2) == 0);
    CHECK(sf2_fight_pack_open(NULL, NULL, 0u) == SF2_ANIM_ARGUMENT);
    sf2_fight_pack_reset(NULL);
    sf2_fight_session_destroy(NULL);
    CHECK(argc == 4);

    size_t sizes[3];
    void *files[3];
    for (int i = 0; i < 3; ++i) CHECK((files[i] = read_all(argv[i + 1], &sizes[i])) != NULL);
    Sf2FightPack *pack;
    CHECK(sf2_fight_pack_open(&pack, files[0], sizes[0]) == SF2_ANIM_OK && pack);
    CHECK(sf2_fight_pack_find(pack, "StanceIdle") == pack->stance && !sf2_fight_pack_find(pack, "Stance"));

    const Sf2MoveAudio audio = {on_sound, NULL};
    const Sf2FightSessionConfig config = {
        {{files[1], sizes[1], NULL, {"Player", 6u}, {"Male", 4u}, -65.0f, 1, 1u, {0u, 0u, 0u}},
         {files[2], sizes[2], NULL, {"Enemy", 5u}, {"Male", 4u}, 65.0f, -1, 0u, {0u, 0u, 0u}}},
        {-400.0f, 400.0f, 100, 30}, &audio, on_note, NULL, 0x53463221u, 0x12345678u};
    size_t size = 0u;
    CHECK(sf2_fight_session_size(pack, &config, &size) == SF2_ANIM_OK && size);
    CHECK(sf2_fight_session_frame(&session) == SF2_ANIM_ARGUMENT);
    void *block = malloc(size);
    CHECK(block);

    uint32_t first = 0u, started = 0u, frames = 0u;
    static uint8_t seen[1024];
    for (uint32_t round = 0u; round < 3u; ++round) {
        memset(block, 0xcd, size);
        CHECK(sf2_fight_session_build(&session, pack, &config, block, size) == SF2_ANIM_OK);
        state = round < 2u ? 777u : 4242u;                      /* the first two fights must be equal */
        uint8_t held[2][19] = {{0}};
        for (uint32_t f = 0u; f < 6000u; ++f, ++frames) {
            for (uint32_t i = 0u; i < 2u; ++i) {
                if (draw(6u)) continue;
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
    CHECK(started && sounds && kinds > 20u);
    printf("test_fight_pack: PASS, %u frames, %u different Moves, %u sounds, %u notes, block %zu\n", frames, kinds, sounds, notes, size);
    for (int i = 0; i < 3; ++i) free(files[i]);
    free(block);
    return 0;
}
