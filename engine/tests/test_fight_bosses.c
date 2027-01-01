#include "sf2/fight_child.h"
#include "sf2/fight_triggers.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Whole fights against a boss with the ability only he has, for the sanitizers: random keys, the boss asks for his ability whenever he can.
 * Arguments: pack, two models, turn file, hit file, fight_perks.sf2, the Perk, its Move (with _ at the end: the first letters of several), the
 * name of its hit (or @ and the Move that hits), the item of the child it makes and its model, or - and -, the number of its key. The child has loadout 4. Checked: the ability does not come in the first 300 frames of a
 * round nor again before 300 more (the Set of the Perk), it hits, there are no more children than Moves that make one have begun, and never
 * two at once. */

#define CHECK(cond) do { if (!(cond)) { fprintf(stderr, "line %d: %s\n", __LINE__, #cond); return 1; } } while (0)

static Sf2FightSession session;
static uint32_t now, hits, ability_hits;
static const char *hit_name;

static uint32_t read_clock(void *context) { (void)context; return now; }
static uint32_t is_named(const char *text, uint32_t length, const char *wanted) { return length == strlen(wanted) && !memcmp(text, wanted, length); }
static void on_hit(void *context, uint32_t target, const Sf2HitRecord *r)
{
    (void)context;
    hits += r->present;
    const Sf2FightMove *his = session.fighters[1].model.current;        /* "@Move": the hits of this Move, whatever their name */
    ability_hits += target == 0u && (*hit_name == '@' ? his && his->names.count && is_named(his->names.items[0].data, his->names.items[0].length, hit_name + 1)
                                                      : is_named(r->name.data, r->name.length, hit_name));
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

static uint32_t is_ability(const Sf2MoveText *name, const char *wanted)
{
    const size_t n = strlen(wanted);
    return wanted[n - 1u] == '_' ? name->length >= n && !memcmp(name->data, wanted, n) : name->length == n && !memcmp(name->data, wanted, n);
}

static uint32_t makes_one(const Sf2FightMove *move)
{
    for (uint32_t i = 0u; i < move->update->action_count; ++i)
        if (move->update->actions[i]->method == SF2_MOVE_ACTION_CREATE_PLAYER) return 1u;
    return 0u;
}

int main(int argc, char **argv)
{
    CHECK(argc == 13);
    size_t sizes[6], child_size = 0u;
    void *files[6], *child_model = NULL;
    for (int i = 0; i < 6; ++i) CHECK((files[i] = read_all(argv[i + 1], &sizes[i])) != NULL);
    const char *perk = argv[7], *ability = argv[8], *item = argv[10];
    hit_name = argv[9];
    const uint32_t makes = strcmp(item, "-") != 0, own_key = (uint32_t)atoi(argv[12]);
    CHECK(own_key && own_key < 19u);
    if (makes) CHECK((child_model = read_all(argv[11], &child_size)) != NULL);
    const uint8_t *payload;
    uint32_t bytes;
    Sf2Tree tree;
    CHECK(sf2_data_check(files[5], sizes[5], "TREE", SF2_TREE_VERSION, &payload, &bytes) == SF2_DATA_OK && sf2_tree_open(&tree, payload, bytes) == SF2_DATA_OK);
    CHECK(sf2_fight_perk_known(&tree, perk));
    Sf2FightPack *pack;
    CHECK(sf2_fight_pack_open(&pack, files[0], sizes[0]) == SF2_ANIM_OK && pack);
    const Sf2MoveAudio audio = {NULL, NULL};
    const Sf2FightSessionConfig config = {
        {{files[1], sizes[1], NULL, {"Player", 6u}, {"Male", 4u}, 0.0f, 1, 1u, {0u, 0u, 0u}},
         {files[2], sizes[2], NULL, {"Enemy", 5u}, {"Male", 4u}, 0.0f, 1, 0u, {0u, 0u, 0u}}},
        {200.0f, 1736.0f, 100, 30}, &audio, NULL, NULL, 0x53463221u, 0x12345678u};
    const Sf2FightSessionEnemies enemies = {files[0], files[3], sizes[3], NULL, NULL};
    const Sf2FightSessionHits struck = {files[4], sizes[4], read_clock, on_hit, NULL, NULL};
    const Sf2FightRules rules = {3u, 99, 1.0f, 7u, 0.1f, {{700.0f, -94.0f, 0.0f}, {1200.0f, -94.0f, 0.0f}}, 8u, 6u, {0.0f, 0.5f}};
    const Sf2FightSessionRounds staged = {&rules, NULL, NULL};
    const Sf2FightAiRules shared = {((const Sf2FightPackHeader *)files[0])->checksum, NULL, 0u, {"NPivot", 6u}, 0.4f};
    const Sf2FightSessionAi minds = {&shared, {NULL, NULL}, {0u, 0u}, {0u, 1u}, NULL, 0u};
    size_t size = 0u, need = 0u;
    CHECK(sf2_fight_session_size_ai(pack, &config, &struck, &staged, &minds, &size) == SF2_ANIM_OK);
    void *block = malloc(size);
    CHECK(block);
    const Sf2FightChildSpec spec = {child_model, child_size, NULL, {item, (uint32_t)strlen(item)}, 4u, 1u};
    const Sf2FightPerk his = {perk, 0u, NULL, 0u};
    const Sf2FightPerks perks = {&tree, {NULL, &his}, {0u, 1u}, NULL, 0u};
    uint32_t frames = 0u, starts = 0u, made = 0u, rounds = 0u, most = 0u, kinds[8] = {0u}, soonest = UINT32_MAX;
    char names[8][40] = {""};
    for (uint32_t fight = 0u; fight < 8u; ++fight) {
        memset(block, 0xcd, size);
        CHECK(sf2_fight_session_build_ai(&session, pack, &config, &enemies, &struck, &staged, &minds, block, size) == SF2_ANIM_OK);
        unsigned char *children = NULL;
        if (makes) {
            CHECK(sf2_fight_children_size(&session, &spec, 1u, &need) == SF2_ANIM_OK && need && (children = malloc(need)) != NULL);
            CHECK(sf2_fight_session_give_children(&session, &spec, 1u, children, need) == SF2_ANIM_OK);
        }
        CHECK(sf2_fight_perks_size(&session, &perks, &need) == SF2_ANIM_OK && need);
        unsigned char *memory = malloc(need);
        CHECK(memory && sf2_fight_session_give_perks(&session, &perks, memory, need) == SF2_ANIM_OK);
        state = 977u + fight;
        uint8_t held[2][19] = {{0}};
        uint32_t over = 0u, since = 0u, stage = 0u, serial = 0u, makers = 0u;
        const Sf2FightMove *before = NULL;
        int64_t ticks = 0;
        for (uint32_t f = 0u; f < 12000u && over < 60u; ++f, ++frames) {
            now = 0x5f000000u + f * 16u + (fight << 20);
            for (uint32_t i = 0u; i < 2u; ++i) {
                if (draw(6u)) continue;
                const uint32_t key = i && draw(2u) ? own_key : draw(3u) ? 13u + draw(2u) : draw(4u) ? (session.fighters[i].runtime.com_position.x <
                    session.fighters[i ^ 1u].runtime.com_position.x ? 3u : 7u) : 1u + draw(12u);
                held[i][key] ^= 1u;
                CHECK(sf2_fight_session_key(&session, i, (int32_t)key, held[i][key]) == SF2_ANIM_OK);
            }
            const Sf2AnimResult rc = sf2_fight_session_frame(&session);
            if (rc != SF2_ANIM_OK) {
                fprintf(stderr, "fight %u, frame %u: rc=%d\n", fight, f, (int)rc);
                return 1;
            }
            over += session.round.over;
            ++since;
            if (session.fight.round_stage != stage) since = session.fight.round_stage == SF2_ROUND_STAGE_FIGHT ? 0u : since;
            stage = session.fight.round_stage;
            const Sf2FightMove *move = session.fighters[1].model.current;
            makers += move && (move != before || session.fighters[1].model.animation.loop.player.ticks < ticks) && makes_one(move);
            ticks = session.fighters[1].model.animation.loop.player.ticks;
            if (move && move != before && move->names.count && move->names.items[0].length < 40u && is_ability(&move->names.items[0], ability)) {
                ++starts;
                if (since < soonest) soonest = since;
                since = 0u;
                uint32_t k = 0u;
                while (k < 7u && names[k][0] && (strlen(names[k]) != move->names.items[0].length || memcmp(names[k], move->names.items[0].data, move->names.items[0].length))) ++k;
                snprintf(names[k], sizeof(names[k]), "%.*s", (int)move->names.items[0].length, move->names.items[0].data);
                ++kinds[k];
            }
            before = move;
            Sf2FightChildView view[SF2_FIGHT_CHILDREN];
            const uint32_t n = makes ? sf2_fight_session_children(&session, view, SF2_FIGHT_CHILDREN) : 0u;
            for (uint32_t k = 0u; k < n; ++k) {
                CHECK(view[k].fighter == 1u);
                if (view[k].serial > serial) serial = view[k].serial, ++made;
            }
            CHECK(serial <= makers && n < 2u);
            if (n > most) most = n;
        }
        rounds += session.round.number;
        sf2_fight_session_destroy(&session);
        free(memory);
        free(children);
    }
    printf("%s: %u frames, 8 fights, %u rounds, %u hits; the ability %u times, soonest %u frames after the last one or the start of the round, %u hits of it, %u children, at most %u at once;",
           perk, frames, rounds, hits, starts, soonest, ability_hits, made, most);
    for (uint32_t k = 0u; k < 8u && names[k][0]; ++k) printf(" %s %u", names[k], kinds[k]);
    printf("\n");
    CHECK(starts && ability_hits && soonest >= 300u && (made != 0u) == (makes != 0u));
    for (int i = 0; i < 6; ++i) free(files[i]);
    free(child_model);
    free(block);
    return 0;
}
