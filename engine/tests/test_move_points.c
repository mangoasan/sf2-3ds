#include "sf2/move_points.h"
#include "sf2/move_model_conditions.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

#define CHECK(cond) do { if (!(cond)) { fprintf(stderr, "line %d: %s\n", __LINE__, #cond); return 1; } } while (0)
#define TEXT(s) {s, (uint32_t)sizeof(s) - 1u}
#define NODES 5u

/* Two fighters and a child of the first one. */
typedef struct {
    Sf2SceneNode nodes[3][NODES];
    Sf2Vec3 com[3][2];
    Sf2MoveNodeScene names[3];
    Sf2MovePointScene scenes[3];
    Sf2MoveContextPrepared prepared[3];
    Sf2MovePointLink links[8][2];
    Sf2MovePointPair pair, facing;
    Sf2MoveCondition distance, direction, either;
    const Sf2MoveCondition *children[2];
} World;

static const Sf2MoveText node_names[NODES] = {TEXT("NPivot"), TEXT("Macro"), TEXT("NHeel_1"), TEXT("NHeel_2"), TEXT("NPivot")};
static const Sf2ScenePair pairs[1] = {{2u, 3u}};

static Sf2MovePoint point(World *w, uint32_t k, uint32_t player, uint32_t object, Sf2MoveText part)
{
    Sf2MovePoint p;
    memset(&p, 0, sizeof(p));
    p.player = player;
    p.object = object;
    p.frame = SF2_MOVE_POINT_FRAME_CURRENT;
    p.part = part;
    p.children[0] = (Sf2MovePointLinks){w->links[2u * k], 0u, 2u};
    p.children[1] = (Sf2MovePointLinks){w->links[2u * k + 1u], 0u, 2u};
    return p;
}

static void init(World *w)
{
    static const float at[3] = {100.0f, 180.0f, 400.0f};
    memset(w, 0, sizeof(*w));
    for (uint32_t m = 0u; m < 3u; ++m) {
        for (uint32_t i = 0u; i < NODES; ++i) {
            w->nodes[m][i].position = (Sf2Vec3){at[m] + 10.0f * (float)i, 5.0f * (float)i, 1.0f};
            w->nodes[m][i].previous = (Sf2Vec3){at[m] - 1.0f, 0.0f, 2.0f};
        }
        w->nodes[m][1].source_kind = SF2_MACRO_NODE;
        w->com[m][0] = (Sf2Vec3){at[m] + 3.0f, 50.0f, 7.0f};
        w->com[m][1] = (Sf2Vec3){at[m] + 4.0f, 51.0f, 8.0f};
        w->names[m] = (Sf2MoveNodeScene){node_names, NODES, pairs, 1u};
        w->scenes[m] = (Sf2MovePointScene){&w->names[m], w->nodes[m], &w->com[m][0], &w->com[m][1]};
        Sf2MoveContextPrepared *x = &w->prepared[m];
        x->condition.direction = 1;
        x->condition.player_one = m != 1u;
        x->signs[0] = x->signs[1] = x->signs[2] = 1;
        for (uint32_t d = 0u; d < 3u; ++d) {
            const float walls[2] = {-200.0f, 300.0f};
            memcpy(&x->data[d].word_260, &walls[0], 4u);
            memcpy(&x->data[d].word_264, &walls[1], 4u);
        }
        x->data[0].field_3f8 = &w->scenes[m];
    }
    w->prepared[2].model_kind = 1u;
    w->pair.a = point(w, 0u, 1u, SF2_MOVE_POINT_PIVOT, (Sf2MoveText){"", 0u});
    w->pair.b = point(w, 1u, 2u, SF2_MOVE_POINT_NODES, (Sf2MoveText)TEXT("NPivot"));
    w->facing.a = point(w, 2u, 2u, SF2_MOVE_POINT_NODES, (Sf2MoveText)TEXT("NPivot"));
    w->facing.b = point(w, 3u, 1u, SF2_MOVE_POINT_NODES, (Sf2MoveText)TEXT("NPivot"));
    w->distance.kind = SF2_MOVE_CONDITION_DISTANCE;
    w->distance.player = 1u;
    w->distance.points = &w->pair;
    w->distance.value_min = -1000000.0f;
    w->distance.value_max = 100.0f;
    w->direction.kind = SF2_MOVE_CONDITION_DIRECTION;
    w->direction.player = 2u;
    w->direction.points = &w->facing;
    w->children[0] = &w->distance;
    w->children[1] = &w->direction;
    w->either.kind = SF2_MOVE_CONDITION_OPERATOR;
    w->either.player = 1u;
    w->either.children = w->children;
    w->either.child_count = 2u;
}

static int test_bind(void)
{
    World w;
    init(&w);
    Sf2MovePoint *a = &w.pair.a, *b = &w.pair.b;
    CHECK(sf2_move_point_bind(a, &w.scenes[0], 1u, 1u, 0u) == SF2_ANIM_OK);
    CHECK(sf2_move_point_bind(b, &w.scenes[1], 0u, 0u, 0u) == SF2_ANIM_OK);
    CHECK(a->base[1].pivot == 1u && a->base[1].node == 0u && !a->base[0].scene);
    CHECK(b->base[0].node == 1u && b->base[0].pivot == 0u);     /* first of two equal names */
    b->part = (Sf2MoveText)TEXT("NHeel");
    CHECK(sf2_move_point_bind(b, &w.scenes[1], 0u, 0u, 0u) == SF2_ANIM_OK && b->base[0].node == 0u);

    /* One link per child scene; the third scene does not fit. */
    for (uint32_t k = 0u; k < 2u; ++k) {
        CHECK(sf2_move_point_bind(a, &w.scenes[0], 7u, 2u + k, 1u) == SF2_ANIM_OK);
        CHECK(sf2_move_point_bind(a, &w.scenes[2], 1u, 4u, 1u) == SF2_ANIM_OK);
    }
    CHECK(a->children[1].count == 2u && a->children[1].items[0].pivot == 3u && a->children[0].count == 0u);
    Sf2MovePoint before = *a;
    CHECK(sf2_move_point_bind(a, &w.scenes[1], 1u, 0u, 1u) == SF2_ANIM_RANGE);
    CHECK(sf2_move_point_bind(a, &w.scenes[1], 0u, NODES + 1u, 0u) == SF2_ANIM_ARGUMENT);
    CHECK(sf2_move_point_bind(a, 0, 0u, 0u, 0u) == SF2_ANIM_ARGUMENT && sf2_move_point_bind(0, &w.scenes[0], 0u, 0u, 0u) == SF2_ANIM_ARGUMENT);
    CHECK(!memcmp(&before, a, sizeof(before)));
    sf2_move_point_unbind(a);
    sf2_move_point_unbind(0);
    CHECK(a->children[1].count == 0u && a->base[1].pivot == 1u);
    return 0;
}

static int test_resolve(void)
{
    World w;
    init(&w);
    Sf2MovePointContext x = {&w.prepared[0], 0u}, child = {&w.prepared[2], 0u};
    Sf2MovePoint p = point(&w, 0u, 1u, SF2_MOVE_POINT_PIVOT, (Sf2MoveText){"", 0u});
    Sf2Vec3 v;
    uint32_t logs = 0u;
    /* No bound and no live pivot: the shift alone. */
    p.shift_x = 2.0f;
    p.shift_y = 3.0f;
    w.prepared[0].condition.direction = -1;
    CHECK(sf2_move_point_resolve(&x, &p, &v, &logs) == SF2_ANIM_OK && v.x == -2.0f && v.y == -3.0f && v.z == 0.0f);
    w.prepared[0].frames[0] = 3u;                               /* live pivot, node 2 */
    CHECK(sf2_move_point_resolve(&x, &p, &v, &logs) == SF2_ANIM_OK && v.x == 118.0f && v.y == 7.0f && v.z == 1.0f);
    w.prepared[0].frames[0] = NODES + 1u;
    CHECK(sf2_move_point_resolve(&x, &p, &v, &logs) == SF2_ANIM_ARGUMENT);

    /* Bound heel: side 1 takes the rear, side 2 the front one. */
    w.prepared[0].condition.direction = 1;
    p.shift_x = p.shift_y = 0.0f;
    CHECK(sf2_move_point_bind(&p, &w.scenes[0], 1u, 3u, 0u) == SF2_ANIM_OK);
    static const float by_side[2][4] = {{120.0f, 130.0f, 120.0f, 120.0f}, {120.0f, 120.0f, 130.0f, 120.0f}};
    for (uint32_t d = 0u; d < 2u; ++d)
        for (x.pivot_side = 0u; x.pivot_side < 4u; ++x.pivot_side) {
            w.prepared[0].condition.direction = d ? -1 : 1;
            CHECK(sf2_move_point_resolve(&x, &p, &v, 0) == SF2_ANIM_OK && v.x == by_side[d][x.pivot_side]);
        }
    x.pivot_side = 0u;
    p.frame = SF2_MOVE_POINT_FRAME_PREVIOUS;
    CHECK(sf2_move_point_resolve(&x, &p, &v, 0) == SF2_ANIM_OK && v.x == 99.0f && v.z == 2.0f);
    p.frame = 0u;
    CHECK(logs == 0u && sf2_move_point_resolve(&x, &p, &v, &logs) == SF2_ANIM_OK && v.x == 120.0f && logs == 1u);

    /* Walls: Back names the rear edge; the shift follows the model itself. */
    p.object = SF2_MOVE_POINT_WALL;
    p.shift_x = 4.0f;
    w.prepared[0].signs[0] = -1;
    for (uint32_t d = 0u; d < 2u; ++d) {
        w.prepared[0].condition.direction = d ? 0 : 1;
        for (uint32_t back = 0u; back < 2u; ++back) {
            p.back = (uint8_t)back;
            CHECK(sf2_move_point_resolve(&x, &p, &v, 0) == SF2_ANIM_OK && v.x == (back != (d ^ 1u) ? 296.0f : -204.0f));
        }
    }
    p.object = SF2_MOVE_POINT_ABSOLUTE;
    p.shift_y = 6.0f;
    CHECK(sf2_move_point_resolve(&x, &p, &v, 0) == SF2_ANIM_OK && v.x == 4.0f && v.y == -6.0f);
    p.object = SF2_MOVE_POINT_MASS_CENTER;
    p.frame = SF2_MOVE_POINT_FRAME_CURRENT;
    CHECK(sf2_move_point_resolve(&x, &p, &v, 0) == SF2_ANIM_OK && v.x == 99.0f && v.y == 44.0f && v.z == 7.0f);
    p.player = 2u;                                              /* the enemy has no scene */
    CHECK(sf2_move_point_resolve(&x, &p, &v, 0) == SF2_ANIM_UNSUPPORTED);
    p.object = 9u;
    logs = 0u;
    CHECK(sf2_move_point_resolve(&x, &p, &v, &logs) == SF2_ANIM_OK && v.x == 0.0f && logs == 2u);

    /* Children look up their own scene, Parent needs the child byte. */
    p = point(&w, 1u, 3u, SF2_MOVE_POINT_NODES, (Sf2MoveText)TEXT("NHeel_2"));
    CHECK(sf2_move_point_bind(&p, &w.scenes[0], 1u, 0u, 0u) == SF2_ANIM_OK);
    CHECK(sf2_move_point_resolve(&x, &p, &v, 0) == SF2_ANIM_UNSUPPORTED);
    CHECK(sf2_move_point_resolve(&child, &p, &v, 0) == SF2_ANIM_OK && v.x == 130.0f);
    p.player = 1u;
    CHECK(sf2_move_point_resolve(&child, &p, &v, 0) == SF2_ANIM_UNSUPPORTED);
    CHECK(sf2_move_point_bind(&p, &w.scenes[2], 1u, 0u, 1u) == SF2_ANIM_OK);
    CHECK(sf2_move_point_resolve(&child, &p, &v, 0) == SF2_ANIM_OK && v.x == 430.0f);
    p.player = 4u;
    CHECK(sf2_move_point_resolve(&child, &p, &v, 0) == SF2_ANIM_UNSUPPORTED);
    CHECK(sf2_move_point_resolve(0, &p, &v, 0) == SF2_ANIM_ARGUMENT && sf2_move_point_resolve(&x, &p, 0, 0) == SF2_ANIM_ARGUMENT);
    return 0;
}

static int test_predicates(void)
{
    World w;
    init(&w);
    Sf2MovePointContext me = {&w.prepared[0], 0u}, parent = {&w.prepared[1], 0u};
    uint32_t value = 9u;
    CHECK(sf2_move_point_bind(&w.pair.a, &w.scenes[0], 1u, 1u, 0u) == SF2_ANIM_OK);
    CHECK(sf2_move_point_bind(&w.pair.b, &w.scenes[1], 0u, 0u, 0u) == SF2_ANIM_OK);
    for (uint32_t k = 0u; k < 2u; ++k) {
        Sf2MovePoint *p = k ? &w.facing.b : &w.facing.a;
        CHECK(sf2_move_point_bind(p, &w.scenes[k ? 0u : 1u], k, 0u, 0u) == SF2_ANIM_OK);
    }
    CHECK(sf2_move_distance_eval(&me, &w.distance, &value, 0) == SF2_ANIM_OK && value == 1u);       /* 80 */
    w.distance.value_max = 79.0f;
    CHECK(sf2_move_distance_eval(&me, &w.distance, &value, 0) == SF2_ANIM_OK && value == 0u);
    w.distance.negate = 1u;
    CHECK(sf2_move_distance_eval(&me, &w.distance, &value, 0) == SF2_ANIM_OK && value == 1u);
    w.distance.negate = 0u;
    w.nodes[0][0].position.x = nanf("");
    CHECK(sf2_move_distance_eval(&me, &w.distance, &value, 0) == SF2_ANIM_OK && value == 0u);
    w.nodes[0][0].position.x = 100.0f;

    /* The plane formula multiplies the heights instead of squaring. */
    w.pair.mode = SF2_MOVE_DISTANCE_PLANE;
    w.nodes[0][0].position.y = 2.0f;
    w.nodes[1][0].position.y = 3.0f;
    w.distance.value_min = sqrtf(6.0f + 6400.0f);
    w.distance.value_max = w.distance.value_min;
    CHECK(sf2_move_distance_eval(&me, &w.distance, &value, 0) == SF2_ANIM_OK && value == 1u);
    w.pair.mode = SF2_MOVE_DISTANCE_Y;
    w.distance.value_min = w.distance.value_max = -1.0f;
    CHECK(sf2_move_distance_eval(&me, &w.distance, &value, 0) == SF2_ANIM_OK && value == 1u);
    w.pair.mode = 3u;
    w.distance.value_min = w.distance.value_max = 0.0f;
    CHECK(sf2_move_distance_eval(&me, &w.distance, &value, 0) == SF2_ANIM_OK && value == 1u);
    w.pair.mode = SF2_MOVE_DISTANCE_X;
    w.distance.value_max = 1000.0f;

    /* From the enemy to me is -1: equal only to an enemy facing back. */
    CHECK(sf2_move_direction_eval(&me, &w.direction, &value, 0) == SF2_ANIM_OK && value == 0u);
    w.prepared[0].signs[1] = -1;
    CHECK(sf2_move_direction_eval(&me, &w.direction, &value, 0) == SF2_ANIM_OK && value == 1u);
    w.facing.mode = 2u;
    w.prepared[0].remaining = INT32_MIN;
    CHECK(sf2_move_direction_eval(&me, &w.direction, &value, 0) == SF2_ANIM_OK && value == 1u);
    w.prepared[0].remaining = -4;
    CHECK(sf2_move_direction_eval(&me, &w.direction, &value, 0) == SF2_ANIM_OK && value == 0u);
    w.facing.mode = SF2_MOVE_DIRECTION_POINTS;
    CHECK(sf2_move_direction_eval(&me, &w.distance, &value, 0) == SF2_ANIM_ARGUMENT);

    /* Lists: refused without points, evaluated through the model entry. */
    const Sf2MoveCondition *list[2] = {&w.direction, &w.either};
    Sf2MoveConditionResult r = {7u, 7u, 7u};
    CHECK(sf2_move_conditions_eval(list, 2u, &w.prepared[0].condition, &r) == SF2_ANIM_UNSUPPORTED && r.value == 7u);
    CHECK(sf2_move_conditions_eval_points(list, 2u, &me, &r) == SF2_ANIM_OK && r.value == 1u && r.predicates == 4u);
    CHECK(sf2_move_conditions_eval_points(list, 2u, 0, &r) == SF2_ANIM_ARGUMENT);
    uint32_t link = 0u, other = 0u;
    Sf2MoveConditionModel up = {&w.prepared[1].condition, 0, 0, 0, &other};
    Sf2MoveConditionModel model = {&w.prepared[0].condition, 0, &up, 0, &link};
    Sf2MoveConditionPoints points = {&me, 0, &parent, 0};
    Sf2MoveModelConditionsResult m;
    CHECK(sf2_move_conditions_eval_model(list, 2u, &model, 5u, &m) == SF2_ANIM_UNSUPPORTED && link == 0u);
    CHECK(sf2_move_conditions_eval_model_points(list, 2u, &model, 0, 5u, &m) == SF2_ANIM_ARGUMENT);
    /* Direction names the enemy's sign but stays on the caller. */
    CHECK(sf2_move_conditions_eval_model_points(list, 2u, &model, &points, 5u, &m) == SF2_ANIM_OK);
    CHECK(m.value == 1u && m.evaluated == 2u && m.event_model == &model && link == 5u && other == 0u);
    points.self = &parent;
    CHECK(sf2_move_conditions_eval_model_points(list, 2u, &model, &points, 6u, &m) == SF2_ANIM_ARGUMENT && link == 5u);
    points.self = &me;
    w.distance.player = 2u;     /* no enemy: false, not refused */
    const Sf2MoveCondition *far[1] = {&w.distance};
    CHECK(sf2_move_conditions_eval_model_points(far, 1u, &model, &points, 6u, &m) == SF2_ANIM_OK && m.value == 0u && link == 5u);
    /* A NULL access of the original refuses before the link write. */
    w.distance.player = 1u;
    w.pair.b.player = 3u;
    CHECK(sf2_move_conditions_eval_model_points(far, 1u, &model, &points, 6u, &m) == SF2_ANIM_UNSUPPORTED && link == 5u);
    w.direction.points = 0;
    CHECK(sf2_move_conditions_eval_points(list, 2u, &me, &r) == SF2_ANIM_UNSUPPORTED);
    return 0;
}

static int test_models(void)
{
    World w;
    init(&w);
    const Sf2MoveCondition *conditions[1] = {&w.either};
    const Sf2MoveProducerMove produced = {0, {0, 0u}, 0, 0u, conditions, 1u, 0u};
    Sf2MoveAlignNodes nodes = {TEXT("NHeel_1"), TEXT("NHeel_2"), 1u, 1u, 1u, 1u, 1, -1, -1, -1};
    Sf2MovePoint extra = point(&w, 0u, 1u, SF2_MOVE_POINT_NODES, (Sf2MoveText)TEXT("NHeel_1"));
    Sf2MovePointLink own_links[2][2];
    memset(own_links, 0, sizeof(own_links));
    extra.children[0].items = own_links[0];
    extra.children[1].items = own_links[1];
    Sf2MovePoint *extras[1] = {&extra};
    Sf2MovePointMove move = {{&produced, 0, 0u, &nodes, 0u, {0u, 0u, 0u}}, 0, 0u, extras, 1u};
    const Sf2MoveActionTrigger action = {0, 0u, conditions, 1u, 1u};
    Sf2MovePointTrigger trigger = {{&action, 0, 0u}, 0, 0u};
    const Sf2MoveRegistryMove *moves[1] = {&move.registry};
    const Sf2MoveRegistryTrigger *triggers[1] = {&trigger.registry};
    Sf2MoveSet sets[3];
    Sf2MovePointModel models[3];
    memset(sets, 0, sizeof(sets));
    for (uint32_t i = 0u; i < 3u; ++i) {
        sets[i].points_unbound = 1u;
        models[i] = (Sf2MovePointModel){&sets[i], &w.scenes[i], (uint8_t)(i != 1u), (uint8_t)(i == 2u), {0u, 0u}};
    }
    sets[0].moves = (Sf2MoveSetMoves){moves, 1u, 1u};
    sets[1].triggers = (Sf2MoveSetTriggers){triggers, 1u, 1u};
    const Sf2MovePointModel *all[3] = {&models[0], &models[1], &models[2]};
    Sf2MovePointStats st = {0u, 0u};
    CHECK(sf2_move_points_bind_models(&models[0], all, 1u, &st) == SF2_ANIM_OK && st.bound == 10u && st.appended == 0u);
    CHECK(!sets[0].points_unbound && sets[1].points_unbound);
    /* Pivot 1 skips the MacroNode: node 2 of the scene. */
    CHECK(w.pair.a.base[1].pivot == 3u && w.pair.b.base[1].node == 1u && extra.base[1].node == 3u && !extra.base[1].pivot);
    CHECK(!w.pair.a.base[0].scene);
    /* The Trigger of model 1 is bound last and has no pivot. */
    CHECK(sf2_move_points_bind_models(&models[1], all, 2u, &st) == SF2_ANIM_OK && st.bound == 5u + 4u + 4u + 4u);
    CHECK(w.pair.a.base[0].scene == &w.scenes[1] && w.pair.a.base[0].pivot == 0u && w.pair.a.base[1].pivot == 0u);
    CHECK(sf2_move_points_bind_models(&models[2], all, 3u, &st) == SF2_ANIM_OK && st.appended == 5u);
    CHECK(extra.children[1].count == 1u && extra.children[1].items[0].scene == &w.scenes[2] && !extra.children[0].count);

    /* A child that is gone leaves its links; they go when room is needed, those of the living stay. */
    CHECK(sf2_move_points_forget(&models[0], all, 3u) == SF2_ANIM_OK && extra.children[1].count == 1u);
    CHECK(sf2_move_points_forget(&models[0], all, 2u) == SF2_ANIM_OK && !extra.children[1].count);
    CHECK(sf2_move_points_bind_models(&models[2], all, 3u, &st) == SF2_ANIM_OK && st.appended == 5u && extra.children[1].count == 1u);

    /* Refusals leave every link alone. */
    World before = w;
    w.pair.b.children[1].count = w.pair.b.children[1].capacity = 0u;
    before.pair.b.children[1] = w.pair.b.children[1];
    CHECK(sf2_move_points_bind_models(&models[2], all, 3u, &st) == SF2_ANIM_RANGE && !memcmp(&before, &w, sizeof(w)));
    models[1].scene = 0;
    CHECK(sf2_move_points_bind_models(&models[0], all, 3u, &st) == SF2_ANIM_ARGUMENT);
    models[1].scene = &w.scenes[1];
    w.direction.points = 0;
    CHECK(sf2_move_points_bind_models(&models[0], all, 1u, &st) == SF2_ANIM_ARGUMENT);
    CHECK(sf2_move_points_bind_models(&models[0], 0, 0u, &st) == SF2_ANIM_OK && st.bound == 0u);
    CHECK(sf2_move_points_bind_models(0, 0, 0u, &st) == SF2_ANIM_ARGUMENT);
    return 0;
}

int main(void)
{
    if (test_bind() || test_resolve() || test_predicates() || test_models()) return 1;
    puts("test_move_points: OK");
    return 0;
}
