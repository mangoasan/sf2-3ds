/* test_battle_rules STAGES_TREE: the reader of src/battle_rules.c on the real stages.xml (romfs/game/stages.sf2, unpacked), and its rules frame
 * by frame. The session has only what the module reads: seven nodes, healths, the Move. Heights, places and hits are the test's own; this is
 * a test of the port against the numbers of the file, not a comparison with the original. */
#include "../src/battle_rules.c"
#include "sf2/quest.h"
#include <stdio.h>

enum { NODES = 7 };
static const char *const names[NODES] = {"NToeTip_1", "NToeTip_2", "NKnee_1", "NKnee_2", "NPivot", "NNeck", "NTop"};       /* all that a HotGround names */
static uint32_t forbidden[2], forbidden_all[2];
Sf2AnimResult sf2_fight_weapon_forbid(Sf2FightWeapons *w, const Sf2Fight *f, struct Sf2FightAi *a, uint32_t i, const Sf2MoveText *n, uint32_t c) {
    (void)w; (void)f; (void)a;
    forbidden[i] += c == 1u && n->length == 4u && !memcmp(n->data, "Jump", 4u);
    forbidden_all[i] = c;
    return SF2_ANIM_OK;
}
static uint32_t heard[2][2];
Sf2AnimResult sf2_fight_triggers_area(Sf2FightTriggers *t, uint32_t fighter, uint32_t inside) { (void)t; ++heard[fighter][inside]; return SF2_ANIM_OK; }
void sf2_fight_change_health(Sf2FightHitModel *h, Sf2FightModel *m, float by) { (void)m; h->health += by; }
Sf2SceneResult sf2_model_scene_text(const Sf2ModelScene *a, Sf2SceneText t, const char **d, size_t *l) {
    (void)a;
    *d = names[t.offset];
    *l = strlen(*d);
    return SF2_SCENE_OK;
}

static uint32_t charged[2];
void sf2_fight_start_charge(const Sf2FightHits *hits, Sf2FightHitModel *h, Sf2FightModel *m);

static Sf2FightSession s;
static Sf2BattleRules b;
static Sf2SceneNode nodes[2][NODES];
static Sf2FightModel models[2];
static Sf2FightMove moves[3];
static Sf2ModelScene scene;
static Sf2ModelRuntime body[2];
static Sf2PerkRatingIntAttr factors[2][2];
static Sf2MoveText called[3] = {{"JumpKick", 8u}, {"Jump", 4u}, {"Fall", 4u}};
static Sf2MoveText striking[5] = {{"Throw", 5u}, {"Punch", 5u}, {"Magic", 5u}, {"Weapon", 6u}, {"Dodge", 5u}};
static Sf2FightMove strikes[6];
static uint8_t marks[6];
static int bad, checks;
static uint32_t mode, turn;                 /* of the eclipse; the round of EachRound */
void sf2_fight_start_charge(const Sf2FightHits *hits, Sf2FightHitModel *h, Sf2FightModel *m) { (void)hits; (void)m; ++charged[h == &s.hurt[1]]; }
#define CHECK(what) do { ++checks; if (!(what)) { ++bad; printf("line %d: %s\n", __LINE__, #what); } } while (0)

static void stand(uint32_t fighter, float height, float x) {
    for (uint32_t k = 0u; k < NODES; ++k) nodes[fighter][k].position = (Sf2Vec3){x, -(height + (k > 3u ? 100.0f : k > 1u ? 60.0f : 0.0f)), 0.0f};
}
static Sf2HitRecord blow(float damage, uint32_t block, uint32_t critical) {
    Sf2HitRecord r;
    memset(&r, 0, sizeof(r));
    r.damage = damage;
    r.block = (uint8_t)block;
    r.critical = (uint8_t)critical;
    return r;
}
static Sf2AnimResult begin(const Sf2Tree *t, const char *fight, const uint32_t *drawn) {
    memset(&s, 0, sizeof(s));
    memset(forbidden, 0, sizeof(forbidden));
    memset(forbidden_all, 0, sizeof(forbidden_all));
    moves[1].names = (Sf2MoveTextList){called, 2u};
    moves[2].names = (Sf2MoveTextList){called + 2, 1u};
    for (uint32_t k = 0u; k < 6u; ++k) {                        /* Throw, Punch, Magic, Weapon, Dodge, and one that is Throw and Punch */
        strikes[k].names = k < 5u ? (Sf2MoveTextList){striking + k, 1u} : (Sf2MoveTextList){striking, 2u};
        marks[k] = (uint8_t)((marks[k] & ~1u) | (k & 1u));      /* what an earlier fight has left stays */
    }
    s.fight.moves = strikes;
    s.fight.move_count = 6u;
    s.hits.move_flags = marks;
    s.round.running = 1u;
    s.rules.rounds = 2u;
    s.rules.seconds = 99;
    s.armed = s.staged = s.fight.factor = 1u;
    for (uint32_t i = 0u; i < 2u; ++i) {
        for (uint32_t k = 0u; k < NODES; ++k) nodes[i][k].name.offset = k;
        s.fighters[i].runtime.nodes = nodes[i];
        s.fighters[i].runtime.node_count = NODES;
        s.fighters[i].runtime.asset = &scene;
        models[i].current = &moves[0];
        models[i].runtime = &body[i];
        models[i].state.gates.physics_active = 0u;
        body[i].com_position = (Sf2Vec3){0.0f, -90.0f, 0.0f};
        factors[i][0] = (Sf2PerkRatingIntAttr){{"WeaponDamage", 12u}, 500};
        factors[i][1] = (Sf2PerkRatingIntAttr){{"DamageFactor", 12u}, 100};
        s.hit_data.fighters[i].attributes = factors[i];
        s.hit_data.fighters[i].attribute_count = 2u;
        s.live[i] = &models[i];
        models[i].animation.loop.wall.wall_at_e0 = 200.0f;
        models[i].animation.loop.wall.wall_at_e4 = 1800.0f;
        body[i].nodes = nodes[i];
        body[i].node_count = NODES;
        body[i].primary_node = 4u;
        s.hurt[i].health = 0.5f;
        stand(i, 0.0f, 1000.0f);
    }
    uint32_t battle = SF2_TREE_NONE;
    const uint32_t row = sf2_stage_fight(t, fight, &battle);
    if (turn) return sf2_battle_rules_begin_round(&b, &s, t, battle, row, 1000.0f, drawn, mode, turn);
    return mode ? sf2_battle_rules_begin_mode(&b, &s, t, battle, row, 1000.0f, drawn, 1u) : sf2_battle_rules_begin(&b, &s, t, battle, row, 1000.0f, drawn);
}
/* Frames until a rule ends the round, at most. */
static uint32_t last(uint32_t most) {
    uint32_t n = 0u;
    while (n < most && !s.round.reserved[0]) { sf2_battle_rules_frame(&b); ++n; }
    return n;
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 2;
    static uint8_t file[1u << 20];
    const size_t size = fread(file, 1, sizeof(file), f);
    fclose(f);
    const uint8_t *payload;
    uint32_t bytes;
    Sf2Tree t;
    if (sf2_data_check(file, size, "TREE", SF2_TREE_VERSION, &payload, &bytes) || sf2_tree_open(&t, payload, bytes)) return 3;

    /* The mode of the eclipse: Attributes Eclipse="1" WarriorPower="5" of a tournament, 32 of a bodyguard, DamageFactor of a survival. */
    static const struct { const char *fight; int32_t damage, mine, his; } powers[] = {
        {"ZONE_2|Tournament|5", 5, 0, 0}, {"ZONE_1|BOSS_LYNX|2", 32, 0, 0}, {"ZONE_2|Survival|1", 0, -4000, 4000}, {"ZONE_1|Tournament_ECLIPSEMODE|1", 0, 0, 0}};
    for (size_t k = 0u; k < sizeof(powers) / sizeof(powers[0]); ++k) for (mode = 0u; mode < 2u; ++mode) {
        const int32_t on = (int32_t)mode;
        CHECK(begin(&t, powers[k].fight, NULL) == SF2_ANIM_OK && s.hits.eclipse == mode);
        CHECK(factors[1][0].value == 500 + on * powers[k].damage && factors[1][1].value == 100 + on * powers[k].his);
        CHECK(factors[0][0].value == 500 && factors[0][1].value == 100 + on * powers[k].mine);
    }
    /* Round="6": the sixth opponent of the bosses of the interlude and of Hyperion (0x4a4bdf54), and nobody else. */
    static const struct { const char *fight; int32_t mine, his; } sixth[] = {{"ZONE_1|BOSS_LYNX_INTERMISSION|1", -3000, -3000}, {"ZONE_6|BOSS_SAMURAI_INTERMISSION|1", -3000, -3000},
                                                                             {"ZONE_7|MINIBOSS_HYPERION|1", -4219, -719}};
    mode = 0u;
    for (size_t k = 0u; k < sizeof(sixth) / sizeof(sixth[0]); ++k) for (turn = 0u; turn < 6u; ++turn) {
        const int32_t on = turn == 5u;
        CHECK(begin(&t, sixth[k].fight, NULL) == SF2_ANIM_OK);
        CHECK(factors[0][1].value == 100 + on * sixth[k].mine && factors[1][1].value == 100 + on * sixth[k].his);
    }
    turn = 0u;
    /* Invulnerability Eclipse="0": only without the eclipse. */
    mode = 0u;
    for (uint32_t z = sf2_tree_child(&t, sf2_tree_child(&t, 0u, "Zones"), "Zone"); z != SF2_TREE_NONE; z = sf2_tree_next(&t, z, "Zone"))
        for (uint32_t e = sf2_tree_child(&t, z, "Battle"); e != SF2_TREE_NONE; e = sf2_tree_next(&t, e, "Battle"))
            for (uint32_t row = sf2_tree_child(&t, e, "Fight"); row != SF2_TREE_NONE; row = sf2_tree_next(&t, row, "Fight")) {
                const uint32_t rules = sf2_tree_child(&t, row, "Rules"), one = rules == SF2_TREE_NONE ? rules : sf2_tree_child(&t, rules, "Invulnerability");
                if (one == SF2_TREE_NONE || strcmp(sf2_tree_attribute_or(&t, one, "Eclipse", ""), "0") || sf2_tree_next(&t, one, "Invulnerability") != SF2_TREE_NONE) continue;
                char name[96];
                snprintf(name, sizeof(name), "%s|%s|%s", sf2_tree_attribute(&t, z, "Name"), sf2_tree_attribute(&t, e, "Name"), sf2_tree_attribute(&t, row, "Name"));
                for (mode = 0u; mode < 2u; ++mode) CHECK(begin(&t, name, NULL) == SF2_ANIM_OK && (b.invulnerable[0] || b.invulnerable[1]) == !mode);
                mode = 0u;
            }

    CHECK(begin(&t, "ZONE_2|Challenge|3", NULL) == SF2_ANIM_OK && forbidden[0] == 1u && forbidden[1] == 1u && !b.count && !s.weapons.rules);     /* no ApplyTo: both */
    CHECK(begin(&t, "ZONE_2|Challenge|5", NULL) == SF2_ANIM_OK && b.removed_buttons == SF2_BATTLE_BUTTON_PUNCH);
    CHECK(begin(&t, "ZONE_2|Challenge|11", NULL) == SF2_ANIM_OK && b.removed_buttons == SF2_BATTLE_BUTTON_KICK);
    CHECK(begin(&t, "ZONE_2|Challenge|13", NULL) == SF2_ANIM_OK && (s.hurt[0].perks & SF2_FIGHT_PERK_NO_BLOCK) && !s.hurt[1].perks);
    CHECK(begin(&t, "ZONE_3|Challenge|6", NULL) == SF2_ANIM_OK && forbidden_all[0] == 15u && forbidden_all[1] == 15u && !b.unknown);

    /* Perks of a drawn rule: 18 sets of the Ascension, all for the opponent with Aspect 100000; the contest of the eclipse of ZONE_2 has one of 8 rules with
     * PERK_ANTI_SHOCK for both, and it is the one whose <ChangeFight RoundTime="20"> the fight itself draws with the same number. */
    {
        uint32_t battle, row = sf2_stage_fight(&t, "ZONE_2|Ascension|1", &battle), nodes[8], sets[18] = {0}, set_count = 0, with = 0;
        for (uint32_t n = 0; n < 4000u; ++n) {
            const uint32_t many = sf2_battle_rules_perks(&t, battle, row, n * 2654435761u, 0u, 1u, nodes, 8u);
            CHECK(many >= 2u && many <= 3u && !sf2_battle_rules_perks(&t, battle, row, n * 2654435761u, 0u, 0u, nodes + many, 1u));
            for (uint32_t i = 0; i < many; ++i) CHECK(sf2_tree_integer(&t, sf2_tree_child(&t, nodes[i], "Set"), "Aspect", 0) == 100000);
            uint32_t k = 0;
            while (k < set_count && sets[k] != nodes[0]) ++k;
            if (k == set_count) { CHECK(set_count < 18u); sets[set_count++] = nodes[0]; }
        }
        CHECK(set_count == 18u);
        row = sf2_stage_fight(&t, "ZONE_2|Challenge_ECLIPSEMODE|3", &battle);
        mode = 1u;
        for (uint32_t n = 0; n < 400u; ++n) {
            const uint32_t number = n * 2654435761u, theirs = sf2_battle_rules_perks(&t, battle, row, number, 1u, 1u, nodes, 8u);
            CHECK(theirs == sf2_battle_rules_perks(&t, battle, row, number, 1u, 0u, nodes, 8u));
            CHECK(begin(&t, "ZONE_2|Challenge_ECLIPSEMODE|3", &number) == SF2_ANIM_OK && (s.rules.seconds == 20) == (theirs == 1u));
            with += theirs;
        }
        mode = 0u;
        CHECK(with > 20u && with < 90u);
        row = sf2_stage_fight(&t, "ZONE_4|Challenge|16", &battle);
        CHECK(!sf2_battle_rules_perks(&t, battle, row, 1u, 0u, 0u, nodes, 8u));         /* in <Rules> itself: moves/warriors.sf2 has it */
    }

    /* HotGround: 420 frames on the ground are the end, the player has lost; a jump begins them anew. */
    CHECK(begin(&t, "ZONE_2|Challenge|6", NULL) == SF2_ANIM_OK && b.count == 1u && s.weapons.rules == &b && b.rows[0].seconds == 7 && b.rows[0].node_count == NODES);
    CHECK(last(1000u) == 420u && s.round.reserved[0] == 2u && s.round.reserved[1] == 1u);
    CHECK(begin(&t, "ZONE_2|Challenge|6", NULL) == SF2_ANIM_OK && last(400u) == 400u && b.rows[0].seconds == 1);
    stand(0u, 80.0f, 1000.0f);                                  /* high up, but in no Move of the list: nothing begins anew */
    CHECK(last(5u) == 5u && b.rows[0].seconds == 1);
    models[0].current = &moves[1];                              /* a Move with the name Jump */
    CHECK(last(5u) == 5u && b.rows[0].seconds == 7);
    stand(0u, 0.0f, 1000.0f);
    CHECK(last(1000u) == 420u);
    CHECK(begin(&t, "ZONE_2|Challenge|19", NULL) == SF2_ANIM_OK && last(1000u) == 360u);
    sf2_battle_rules_round(&b);
    s.round.reserved[0] = 0u;
    CHECK(b.rows[0].seconds == 6 && last(1000u) == 360u);

    /* Ringout: 600 to each side of the middle, only the player. */
    CHECK(begin(&t, "ZONE_2|Challenge|8", NULL) == SF2_ANIM_OK && b.count == 1u && last(50u) == 50u);
    stand(1u, 0.0f, 1700.0f);
    stand(0u, 0.0f, 1600.0f);
    CHECK(last(5u) == 5u);
    stand(0u, 0.0f, 1601.0f);
    CHECK(last(5u) == 1u && s.round.reserved[0] == 4u && s.round.reserved[1] == 1u);
    CHECK(begin(&t, "ZONE_2|Challenge|8", NULL) == SF2_ANIM_OK);
    stand(0u, 0.0f, 399.0f);
    CHECK(last(5u) == 1u);

    /* Regeneration of the opponent: from frame 180 without a hit, 0.001 each. */
    CHECK(begin(&t, "ZONE_2|Challenge|21", NULL) == SF2_ANIM_OK && last(179u) == 179u && s.hurt[1].health == 0.5f);
    CHECK(last(10u) == 10u && s.hurt[1].health > 0.5099f && s.hurt[1].health < 0.5101f && s.hurt[0].health == 0.5f);
    const Sf2HitRecord light = blow(0.1f, 0u, 0u);
    sf2_battle_rules_hit(&b, 1u, &light);
    const float kept = s.hurt[1].health;
    CHECK(last(179u) == 179u && s.hurt[1].health == kept);

    /* Points: who has more when the time is over; both the same: the opponent. Nobody can be hurt, nobody has a bar, no guard. */
    for (uint32_t zone = 0u; zone < 2u; ++zone) {
        CHECK(begin(&t, zone ? "ZONE_4|Challenge|16" : "ZONE_2|Challenge|10", NULL) == SF2_ANIM_OK && !b.unknown && b.has_points && b.point_rule.type == SF2_BATTLE_CONTEST);
        CHECK(s.weapons.rules == &b && s.hurt[0].invulnerable && s.hurt[1].invulnerable && b.no_bar[0] && b.no_bar[1] && s.hurt[0].perks && s.hurt[1].perks);
        sf2_battle_rules_time_over(&b);
        CHECK(s.round.reserved[0] == 2u && s.round.reserved[1] == 1u);
        s.round.reserved[0] = 0u;
        const Sf2HitRecord guarded = blow(0.0f, 1u, 0u);
        sf2_battle_rules_hit(&b, 1u, &light);
        sf2_battle_rules_hit(&b, 1u, &guarded);                 /* Block="0": a guarded hit is none */
        CHECK(b.points[0] == 1 && !b.points[1] && !s.round.reserved[0]);
        sf2_battle_rules_time_over(&b);
        CHECK(s.round.reserved[0] == 2u && s.round.reserved[1] == 0u);
        sf2_battle_rules_hit(&b, 0u, &light);
        sf2_battle_rules_hit(&b, 0u, &light);
        sf2_battle_rules_time_over(&b);
        CHECK(b.points[1] == 2 && s.round.reserved[1] == 1u);
        sf2_battle_rules_round(&b);
        CHECK(!b.points[0] && !b.points[1]);
    }
    CHECK(begin(&t, "ZONE_4|Challenge|22", NULL) == SF2_ANIM_OK && b.no_bar[0] && b.no_bar[1] && !b.count && !s.weapons.rules && !s.hurt[0].invulnerable);

    /* LoseFall: only in a Move of its list, or when the physics let him fall, and as long as he is not down yet. */
    CHECK(begin(&t, "ZONE_3|Challenge|5", NULL) == SF2_ANIM_OK && b.count == 1u && !b.unknown && b.rows[0].with_center && b.rows[0].move_count == 4u && last(50u) == 50u);
    models[1].current = &moves[2];                              /* the opponent may fall */
    CHECK(last(5u) == 5u);
    models[0].current = &moves[2];
    CHECK(last(5u) == 1u && s.round.reserved[0] == 2u && s.round.reserved[1] == 1u);
    CHECK(begin(&t, "ZONE_3|Challenge|5", NULL) == SF2_ANIM_OK);
    models[0].state.gates.physics_active = 1u;
    body[0].com_position.y = -20.0f;
    CHECK(last(5u) == 5u);
    body[0].com_position.y = -31.0f;
    CHECK(last(5u) == 1u);
    CHECK(begin(&t, "ZONE_4|Challenge|6", NULL) == SF2_ANIM_OK && b.count == 1u && s.hurt[0].perks && !s.hurt[1].perks);

    /* Styles and combos win the round for the player. */
    static const struct { const char *fight; int32_t style; } styles[4] = {{"ZONE_3|Challenge|3", 2}, {"ZONE_3|Challenge|13", 3}, {"ZONE_3|Challenge|19", 4}, {"ZONE_4|Challenge|13", 3}};
    for (uint32_t k = 0u; k < 4u; ++k) {
        CHECK(begin(&t, styles[k].fight, NULL) == SF2_ANIM_OK && b.count == 1u && !b.unknown);
        sf2_battle_rules_style(&b, 0u, styles[k].style - 1);
        sf2_battle_rules_style(&b, 1u, 5);
        CHECK(!s.round.reserved[0]);
        sf2_battle_rules_style(&b, 0u, styles[k].style);
        CHECK(s.round.reserved[0] == 2u && s.round.reserved[1] == 0u);
    }
    CHECK(begin(&t, "ZONE_4|Challenge|19", NULL) == SF2_ANIM_OK && b.count == 1u);
    s.hurt[0].combo.shown = 3u;
    s.hurt[1].combo.shown = 9u;
    sf2_battle_rules_hit(&b, 0u, &light);
    sf2_battle_rules_hit(&b, 1u, &light);
    CHECK(!s.round.reserved[0]);
    s.hurt[0].combo.shown = 4u;
    sf2_battle_rules_hit(&b, 1u, &light);
    CHECK(s.round.reserved[0] == 2u && s.round.reserved[1] == 0u);

    /* TimeOutWin beside a Ringout of 600. */
    CHECK(begin(&t, "ZONE_3|Challenge|10", NULL) == SF2_ANIM_OK && b.count == 2u && !b.unknown && last(50u) == 50u);
    sf2_battle_rules_time_over(&b);
    CHECK(s.round.reserved[0] == 2u && s.round.reserved[1] == 0u);

    /* Lifesteal: a quarter of the blow, to the opponent; a Regeneration below 0 kills the player, the healths name the winner. */
    CHECK(begin(&t, "ZONE_4|Challenge|15", NULL) == SF2_ANIM_OK && b.count == 1u);
    const Sf2HitRecord hard = blow(0.2f, 0u, 1u);
    sf2_battle_rules_hit(&b, 1u, &hard);
    CHECK(s.hurt[0].health == 0.5f && s.hurt[1].health == 0.5f);
    sf2_battle_rules_hit(&b, 0u, &hard);
    CHECK(s.hurt[1].health > 0.5499f && s.hurt[1].health < 0.5501f);
    CHECK(begin(&t, "ZONE_4|Challenge|5", NULL) == SF2_ANIM_OK && last(2000u) > 1050u && s.round.reserved[0] == 5u && s.round.reserved[1] == 1u && s.hurt[0].health <= 0.0f);
    CHECK(begin(&t, "ZONE_4|Challenge|21", NULL) == SF2_ANIM_OK && b.count == 2u);
    CHECK(begin(&t, "ZONE_4|Challenge|8", NULL) == SF2_ANIM_OK && last(100u) == 100u && s.hurt[0].health > 0.5f && s.hurt[1].health == 0.5f);
    CHECK(begin(&t, "ZONE_4|Challenge|3", NULL) == SF2_ANIM_OK && b.count == 2u && b.rows[0].kind == SF2_BATTLE_RINGOUT && b.rows[0].most[0] == 450.0f);

    /* Darkness: 30 frames of light, 60 to the dark, 180 in it, 60 back. */
    CHECK(begin(&t, "ZONE_4|Challenge|10", NULL) == SF2_ANIM_OK && b.has_dark && s.weapons.rules == &b && last(30u) == 30u && b.darkness == 0.0f);
    CHECK(last(30u) == 30u && b.darkness > 127.4f && b.darkness < 127.6f);
    CHECK(last(31u) == 31u && b.darkness == 255.0f && last(179u) == 179u && b.darkness == 255.0f);
    CHECK(last(60u) == 60u && b.darkness < 0.01f && last(1u) == 1u && b.darkness == 0.0f && !b.dark_frame);

    /* DamageFactor: only throws hurt. The first rule that names a Move is the one that counts. */
    CHECK(begin(&t, "ZONE_5|Challenge|11", NULL) == SF2_ANIM_OK && !b.unknown && !b.count);
    for (uint32_t k = 0u; k < 6u; ++k) {
        CHECK((marks[k] & 1u) == (k & 1u) && !(marks[k] & (SF2_FIGHT_MOVE_VAIN(0u) | SF2_FIGHT_MOVE_TOLD(0u))));
        CHECK(!(marks[k] & SF2_FIGHT_MOVE_VAIN(1u)) == (k == 0u || k > 3u) && !(marks[k] & SF2_FIGHT_MOVE_TOLD(1u)) == (k == 4u));
    }
    /* WinShock: his weapon is lost, by a hit of the player alone; the next fight has none of the marks above. */
    CHECK(begin(&t, "ZONE_5|Challenge|21", NULL) == SF2_ANIM_OK && !b.unknown && b.count == 2u && b.rows[0].kind == SF2_BATTLE_WIN_SHOCK);
    for (uint32_t k = 0u; k < 6u; ++k) CHECK(marks[k] == (k & 1u));
    Sf2HitRecord knocked = blow(0.1f, 0u, 0u);
    sf2_battle_rules_hit(&b, 1u, &knocked);
    CHECK(!s.round.reserved[0]);
    knocked.shock = 1u;
    sf2_battle_rules_hit(&b, 0u, &knocked);
    CHECK(!s.round.reserved[0]);
    sf2_battle_rules_hit(&b, 1u, &knocked);
    CHECK(s.round.reserved[0] == 2u && !s.round.reserved[1]);

    /* Nothing of acts 2 to 5 is unknown, but for what is drawn. */
    uint32_t fights = 0u;
    for (uint32_t zone = 2u; zone <= 5u; ++zone)
        for (uint32_t k = 1u; k <= 24u; ++k, ++fights) {
            char name[48];
            snprintf(name, sizeof(name), "ZONE_%u|Challenge|%u", zone, k);
            const uint32_t one = 5u;
            CHECK(begin(&t, name, &one) == SF2_ANIM_OK && !b.unknown);
        }
    /* The interlude: every fight of it, whatever is drawn; the boss comes with the round 6 of its rules. */
    uint32_t interlude = 0u, pointed = 0u, zoned = 0u;
    static const char *const kinds[] = {"Tournament", "Challenge", "Survival", "Duel"}, *const lords[] = {"BOSS_LYNX", "BOSS_HERMIT", "BOSS_BUTCHER", "BOSS_WASP", "BOSS_HUNTRESS", "BOSS_SAMURAI"};
    for (uint32_t zone = 1u; zone <= 6u; ++zone)
        for (uint32_t kind = 0u; kind < 5u; ++kind)
            for (uint32_t k = 1u; k <= (kind < 2u ? 8u : 1u); ++k) {
                char name[64];
                if (kind == 1u && zone == 1u) continue;
                snprintf(name, sizeof(name), "ZONE_%u|%s_INTERMISSION|%u", zone, kind < 4u ? kinds[kind] : lords[zone - 1u], k);
                for (uint32_t draw = 0u; draw < (kind == 3u ? 1000u : 1u); ++draw) for (turn = 0u; turn < (kind == 4u ? 6u : 1u); ++turn) {
                    const uint32_t drawn = draw * 7919u + 5u;
                    const int ok = begin(&t, name, &drawn) == SF2_ANIM_OK && !b.unknown;
                    if (!ok) printf("%s draw %u: unknown %u\n", name, draw, b.unknown);
                    CHECK(ok);
                    pointed += b.has_points;
                    zoned += b.area.present;
                    ++interlude;
                }
                turn = 0u;
            }
    CHECK(pointed > 8u && zoned >= 5u);
    printf("interlude: %u beginnings of 107 fights, points %u, areas %u\n", interlude, pointed, zoned);
    /* RechargeMagicEachRound of the Hermit: at the beginning and with every new round, the opponent alone. */
    memset(charged, 0, sizeof(charged));
    CHECK(begin(&t, "ZONE_2|BOSS_HERMIT|6", NULL) == SF2_ANIM_OK && !b.count && s.weapons.rules == &b && !charged[0] && charged[1] == 1u);
    sf2_battle_rules_round(&b);
    CHECK(!charged[0] && charged[1] == 2u && last(50u) == 50u);

    /* The duel draws one of five sets: without a draw it is named as unknown, with one it is read. */
    CHECK(begin(&t, "ZONE_2|Duel|1", NULL) == SF2_ANIM_OK && b.unknown == 4u);
    /* The later duels also change the fight, the Tactic and the damage of both. */
    uint32_t single = 0u, brains = 0u, harder = 0u, falls = 0u, shaped = 0u;
    for (uint32_t k = 0u; k < 2000u; ++k) {
        const uint32_t drawn = k * 7919u;
        const uint32_t four = k & 1u;
        CHECK(begin(&t, four ? "ZONE_4|Duel|1" : "ZONE_3|Duel|1", &drawn) == SF2_ANIM_OK && !b.unknown && factors[0][0].value == 500);
        const char *words = sf2_stage_description(&t, sf2_stage_battle(&t, four ? "ZONE_4|Duel" : "ZONE_3|Duel"), sf2_stage_fight(&t, four ? "ZONE_4|Duel|1" : "ZONE_3|Duel|1", NULL), drawn);
        const int endures = !strcmp(words, "ENDURANCE"), styled = !strncmp(words, "STYLE", 5u), out = !strcmp(words, "RING_OUT"), fall = !strcmp(words, "NO_FALLS");
        CHECK((s.rules.rounds == 1u) == (endures || styled || fall) && (!out || (b.count == 1u && b.rows[0].kind == SF2_BATTLE_RINGOUT)) && (!fall || b.rows[0].kind == SF2_BATTLE_LOSE_FALL));
        CHECK(!endures || (factors[0][1].value == -19900 && factors[1][1].value == -19900));
        CHECK(!out || (b.tactic && !strcmp(b.tactic, "Aggressive") && factors[0][1].value == 3100 && factors[1][1].value == -2900));
        CHECK(!styled || (b.count == 1u && b.rows[0].kind == SF2_BATTLE_WIN_STYLE));
        single += s.rules.rounds == 1u;
        brains += b.tactic != NULL;
        harder += factors[0][1].value != 100;
        falls += fall;
        shaped += styled;
    }
    CHECK(single && brains && harder && falls && shaped);
    /* The Ascension draws the perks first and then one of eight rules: the words before the fight name the one that holds in it. */
    static const char *const told[8] = {"NO_WEAPON", "KICKS_ONLY", "HOT_GROUND", "RING_OUT", "NO_BLOCKS", "ENEMY_REGENERATES", "NO_JUMPS", "HEAD_HIT"};
    uint32_t ascended[8] = {0};
    for (uint32_t k = 0u; k < 2000u; ++k) {
        const uint32_t drawn = k * 7919u;
        char name[32];
        snprintf(name, sizeof(name), "ZONE_2|Ascension|%u", k % 5u + 1u);
        CHECK(begin(&t, name, &drawn) == SF2_ANIM_OK && !b.unknown);
        const char *words = sf2_stage_description(&t, sf2_stage_battle(&t, "ZONE_2|Ascension"), sf2_stage_fight(&t, name, NULL), drawn);
        uint32_t which = 0u;
        while (which < 8u && strcmp(told[which], words)) ++which;
        CHECK(which < 8u);
        if (which == 8u) continue;
        ++ascended[which];
        CHECK((b.removed_buttons == SF2_BATTLE_BUTTON_PUNCH) == (which == 1u) && (which == 1u || !b.removed_buttons));
        CHECK((b.count && b.rows[0].kind == SF2_BATTLE_HOT_GROUND) == (which == 2u) && (b.count && b.rows[0].kind == SF2_BATTLE_RINGOUT) == (which == 3u));
        CHECK((s.hurt[0].perks != 0u) == (which == 4u) && (b.count && b.rows[0].kind == SF2_BATTLE_REGENERATION) == (which == 5u) && (forbidden[0] != 0) == (which == 6u));
    }
    for (uint32_t k = 0u; k < 8u; ++k) CHECK(ascended[k] > 100u);
    uint32_t jumps = 0u, buttons = 0u, blocks = 0u, plain = 0u;
    for (uint32_t k = 0u; k < 400u; ++k) {
        const uint32_t drawn = k * 7919u;
        CHECK(begin(&t, "ZONE_2|Duel|1", &drawn) == SF2_ANIM_OK && !b.unknown);
        jumps += forbidden[0];
        buttons += b.removed_buttons != 0u;
        blocks += s.hurt[0].perks != 0u;
        plain += !forbidden[0] && !b.removed_buttons && !s.hurt[0].perks;
    }
    CHECK(jumps && buttons && blocks && plain && jumps + buttons + blocks + plain == 400u);
    /* FINAL_BATTLE: another rule for each of the six opponents, all of them known. */
    uint32_t areas = 0u, turned = 0u, deadly = 0u, changed = 0u, dark = 0u;
    for (uint32_t k = 0u; k < 1200u; ++k) {
        const uint32_t drawn = k / 6u * 7919u;
        static uint32_t before;
        turn = k % 6u;
        CHECK(begin(&t, "ZONE_6|FINAL_BATTLE|1", &drawn) == SF2_ANIM_OK && !b.unknown);
        uint32_t what = b.area.present | b.inverted << 1 | b.has_dark << 2 | b.removed_buttons << 3 | (b.count ? b.rows[0].kind : 0u) << 8;
        changed += turn && what != before;
        before = what;
        turned += b.inverted;
        dark += b.has_dark;
        for (uint32_t i = 0u; i < b.count; ++i) if (b.rows[i].death) {
            ++deadly;
            CHECK(b.rows[i].kind == SF2_BATTLE_HOT_GROUND || b.rows[i].kind == SF2_BATTLE_RINGOUT);
        }
        if (!b.area.present) continue;
        ++areas;
        const int32_t *u = b.area.until;
        const float from = b.area.position;
        CHECK(from == 0.0f && b.area.width == 600.0f && u[0] == 3 && b.area.least == -500.0f && b.area.most == 500.0f && s.weapons.rules == &b);
        memset(heard, 0, sizeof(heard));
        stand(0u, 0.0f, 1299.0f);
        stand(1u, 0.0f, 1301.0f);
        for (int32_t n = 1; n <= u[3] + 1; ++n) {
            sf2_battle_rules_frame(&b);
            CHECK(b.area.on == (n > u[0] && n <= u[3]) && b.area.alpha >= 0.0f && b.area.alpha <= 255.01f && (n <= u[1] || n > u[2] || b.area.alpha == 255.0f));
            CHECK(sf2_battle_rules_area(&b, NULL) == SF2_ANIM_OK && b.area.inside[0] == b.area.on && !b.area.inside[1]);
        }
        CHECK(b.area.position >= -500.0f && b.area.position <= 500.0f && !b.area.frame);
        const float place = b.area.position;
        sf2_battle_rules_round(&b);
        CHECK(b.area.position == place);
        for (int32_t n = 0; n < 10; ++n) sf2_battle_rules_frame(&b);
        stand(0u, 0.0f, 1000.0f + place);
        CHECK(sf2_battle_rules_area(&b, (struct Sf2FightTriggers *)&s) == SF2_ANIM_OK && sf2_battle_rules_area(&b, (struct Sf2FightTriggers *)&s) == SF2_ANIM_OK && heard[0][1] == 1u && !heard[0][0]);
        stand(0u, 0.0f, 1000.0f + place + 301.0f);
        CHECK(sf2_battle_rules_area(&b, (struct Sf2FightTriggers *)&s) == SF2_ANIM_OK && heard[0][0] == 1u);
    }
    turn = 0u;
    CHECK(areas > 100u && turned > 20u && deadly > 40u && dark > 20u && changed > 700u);
    printf("final battle: areas %u, turned %u, deadly rules %u, dark %u, another rule %u of 1000\n", areas, turned, deadly, dark, changed);
    CHECK(begin(&t, "ZONE_1|Tournament|1", NULL) == SF2_ANIM_OK && !b.count && !b.unknown && !b.removed_buttons && !s.weapons.rules);
    printf("%s: %d checks, %u contests of acts 2 to 5 without an unknown rule; later duels: one round %u, own Tactic %u, other damage %u, no falls %u, style %u; duel sets: no jump %u, no button %u, no block %u, only fists %u\n", bad ? "FAIL" : "PASS", checks, fights, single, brains, harder, falls, shaped, jumps, buttons, blocks, plain);
    return bad != 0;
}
