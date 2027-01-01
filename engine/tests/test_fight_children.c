#include "sf2/fight_child.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Whole fights of two fighters that throw, for the sanitizers: random keys, many rounds, missiles that hit, miss, fly into the next
 * round and slow motion. Refusals, the memory around the block and a fight without children on the same pack are checked too.
 * Arguments: pack, two models, turn file, hit file, the models of the missiles of both; loadouts 4 and 5 are the missiles. */

#define CHECK(cond) do { if (!(cond)) { fprintf(stderr, "line %d: %s\n", __LINE__, #cond); return 1; } } while (0)

static Sf2FightSession session;
static uint32_t now, hits, thrown_hits, blocked, effects, by[12];

static uint32_t read_clock(void *context) { (void)context; return now; }
static void on_hit(void *context, uint32_t target, const Sf2HitRecord *r)
{
    (void)context;
    ++hits;
    const Sf2MoveText name = session.pack->moves[r->move - 1u].names.items[0];
    static const char *const missiles[] = {"RangedShurikenWeapon", "RangedKunaiWeapon", "ShurikenFly", "KunaiFly", "RangedHeavyWeapon", "ChakramFly",
        "RangedNeedlesWeaponUp", "RangedNeedlesWeaponMiddle", "RangedNeedlesWeaponDown", "NeedlesFlyUp", "NeedlesFlyMiddle", "NeedlesFlyDown"};
    uint32_t thrown = 0u;
    for (uint32_t i = 0u; i < sizeof(missiles) / sizeof(*missiles); ++i) {
        const uint32_t one = name.length == strlen(missiles[i]) && !memcmp(name.data, missiles[i], name.length);
        by[i] += one;
        thrown |= one;
    }
    thrown_hits += thrown;
    blocked += thrown && r->block;
    if (getenv("TRACE") && thrown) printf("  hit of %u by %.*s: damage %g, block %u, name %.*s\n", target, (int)name.length, name.data, (double)r->damage, r->block, (int)r->name.length, r->name.data);
}
static void on_effect(void *context, uint32_t target, const Sf2HitEffectRequest *e, float scale, const Sf2MoveUpdateAction *a)
{
    (void)context; (void)target; (void)e; (void)scale; (void)a;
    ++effects;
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

static uint32_t notices;
static void notice(void *context, Sf2MoveUpdateModel *model, uint32_t channel, Sf2MoveUpdateAction *action, Sf2MoveUpdateModel *target)
{
    (void)context; (void)model; (void)action; (void)target;
    notices += channel == 5u;
}

int main(int argc, char **argv)
{
    CHECK(argc == 8);
    size_t sizes[7];
    void *files[7];
    for (int i = 0; i < 7; ++i) CHECK((files[i] = read_all(argv[i + 1], &sizes[i])) != NULL);
    Sf2FightPack *pack;
    CHECK(sf2_fight_pack_open(&pack, files[0], sizes[0]) == SF2_ANIM_OK && pack);
    const Sf2MoveAudio audio = {NULL, NULL};
    const Sf2FightSessionConfig config = {
        {{files[1], sizes[1], NULL, {"Player", 6u}, {"Male", 4u}, 0.0f, 1, 1u, {0u, 0u, 0u}},
         {files[2], sizes[2], NULL, {"Enemy", 5u}, {"Male", 4u}, 0.0f, 1, 0u, {0u, 0u, 0u}}},
        {200.0f, 1736.0f, 100, 30}, &audio, notice, NULL, 0x53463221u, 0x12345678u};
    const Sf2FightSessionEnemies enemies = {files[0], files[3], sizes[3], NULL, NULL};
    const Sf2FightSessionHits struck = {files[4], sizes[4], read_clock, on_hit, on_effect, NULL};
    const Sf2FightRules rules = {3u, 99, 1.0f, 7u, 0.1f, {{700.0f, -94.0f, 0.0f}, {1200.0f, -94.0f, 0.0f}}, 8u, 6u, {0.0f, 0.5f}};
    const Sf2FightSessionRounds staged = {&rules, NULL, NULL};
    /* Nobody has a brain: this only chooses the loadouts. */
    const Sf2FightAiRules shared = {((const Sf2FightPackHeader *)files[0])->checksum, NULL, 0u, {"NPivot", 6u}, 0.4f};
    const Sf2FightSessionAi minds = {&shared, {NULL, NULL}, {0u, 0u}, {0u, 1u}, NULL, 0u};
    size_t size = 0u, need = 0u;
    CHECK(sf2_fight_session_size_ai(pack, &config, &struck, &staged, &minds, &size) == SF2_ANIM_OK);
    void *block = malloc(size);
    CHECK(block);
    Sf2FightChildSpec specs[2] = {{files[5], sizes[5], NULL, {"Ranged", 6u}, 4u, 0u}, {files[6], sizes[6], NULL, {"Ranged", 6u}, 5u, 1u}};
    uint32_t frames = 0u, alive = 0u, most = 0u, rounds = 0u, serial = 0u, turned[2] = {0u, 0u};
    for (uint32_t fight = 0u; fight < 6u; ++fight) {
        memset(block, 0xcd, size);
        CHECK(sf2_fight_session_build_ai(&session, pack, &config, &enemies, &struck, &staged, &minds, block, size) == SF2_ANIM_OK);
        CHECK(sf2_fight_children_size(&session, specs, 0u, &need) == SF2_ANIM_OK && !need);
        CHECK(sf2_fight_session_give_children(&session, NULL, 0u, NULL, 0u) == SF2_ANIM_OK && !session.fight.children);
        specs[0].loadout = 99u;
        CHECK(sf2_fight_children_size(&session, specs, 2u, &need) == SF2_ANIM_ARGUMENT);
        specs[0].loadout = 4u;
        CHECK(sf2_fight_children_size(&session, specs, 2u, &need) == SF2_ANIM_OK && need);
        unsigned char *memory = malloc(need);                               /* exact: the sanitizer sees one byte more */
        CHECK(memory);
        memset(memory, 0xcd, need);
        CHECK(sf2_fight_session_give_children(&session, specs, 2u, memory, need - 1u) == SF2_ANIM_RANGE);
        CHECK(sf2_fight_session_give_children(&session, specs, 2u, NULL, need) == SF2_ANIM_ARGUMENT);
        CHECK(sf2_fight_session_give_children(&session, specs, 2u, memory, need) == SF2_ANIM_OK);
        CHECK(sf2_fight_session_give_children(&session, specs, 2u, memory, need) == SF2_ANIM_ARGUMENT);      /* once */

        state = 4242u + fight;
        uint8_t held[2][19] = {{0}};
        uint32_t over = 0u;
        for (uint32_t f = 0u; f < 9000u && over < 60u; ++f, ++frames) {
            now = 0x5f000000u + f * 16u + (fight << 20);
            for (uint32_t i = 0u; i < 2u; ++i) {
                if (draw(6u)) continue;
                const uint32_t key = draw(3u) ? (draw(3u) ? 15u : 13u) : draw(4u) ? (session.fighters[i].runtime.com_position.x <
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
            Sf2FightChildView views[SF2_FIGHT_CHILDREN];
            const uint32_t n = sf2_fight_session_children(&session, views, SF2_FIGHT_CHILDREN);
            CHECK(n + 2u == session.fight.model_count && session.manager.model_count >= session.fight.model_count);
            for (uint32_t k = 0u; k < n; ++k) {
                CHECK(views[k].fighter < 2u && views[k].spec == views[k].fighter && views[k].runtime->node_count);
                if (views[k].serial > serial) serial = views[k].serial;
                if (getenv("TRACE") && fight == 0u && f < 1200u) printf("%u: child %u of %u, move %.*s, x %.1f y %.1f\n", f, views[k].serial, views[k].fighter,
                    views[k].model->current ? (int)views[k].model->current->names.items[0].length : 1, views[k].model->current ? views[k].model->current->names.items[0].data : "-",
                    (double)views[k].runtime->nodes[1].position.x, (double)views[k].runtime->nodes[1].position.y);
            }
            /* The needles of one throw turn by -5, 0 and 5 degrees around their own node. */
            for (uint32_t k = 0u; k < n; ++k) {
                const int8_t turn = views[k].model->animation.loop.player.step.turn;
                turned[0] += views[k].shown && turn < 0;
                turned[1] += views[k].shown && turn > 0;
                CHECK(turn == 0 || turn == 5 || turn == -5);
            }
            alive += n;
            if (n > most) most = n;
        }
        rounds += session.round.number;
        sf2_fight_session_destroy(&session);
        free(memory);
    }
    CHECK(hits && alive && thrown_hits && effects && notices);
    /* The same pack without children: the Move that throws is refused, as before. */
    CHECK(sf2_fight_session_build_ai(&session, pack, &config, &enemies, &struck, &staged, &minds, block, size) == SF2_ANIM_OK);
    Sf2AnimResult last = SF2_ANIM_OK;
    for (uint32_t f = 0u; f < 2000u && last == SF2_ANIM_OK; ++f) {
        CHECK(sf2_fight_session_key(&session, 0u, 15, f % 20u < 5u) == SF2_ANIM_OK);
        last = sf2_fight_session_frame(&session);
    }
    CHECK(last == SF2_ANIM_UNSUPPORTED);
    sf2_fight_session_destroy(&session);
    printf("test_fight_children: PASS, %u frames, 6 fights, %u rounds, %u hits, %u by missiles (%u blocked), %u children in the last fight, at most %u alive, "
           "%u deleted, block %zu, children %zu\n", frames, rounds, hits, thrown_hits, blocked, serial, most, notices, size, need);
    printf("frames of turned missiles: up %u, down %u; hits of shuriken %u, kunai %u, chakram %u, needles up %u, middle %u, down %u\n", turned[0], turned[1],
           by[0] + by[2], by[1] + by[3], by[4] + by[5], by[6] + by[9], by[7] + by[10], by[8] + by[11]);
    for (int i = 0; i < 7; ++i) free(files[i]);
    free(block);
    return 0;
}
