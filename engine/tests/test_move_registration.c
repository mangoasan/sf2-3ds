#include "sf2/move_registration.h"

#include <stdio.h>
#include <string.h>

#define CHECK(cond) do { if (!(cond)) { fprintf(stderr, "line %d: %s\n", __LINE__, #cond); return 1; } } while (0)
#define TEXT(s) {s, (uint32_t)sizeof(s) - 1u}
#define MOVES 4u

static const Sf2MoveText none = {0, 0u};

typedef struct {
    Sf2MoveSelectMove select[MOVES];
    Sf2MoveProducerEventSpec specs[MOVES][2];
    Sf2MoveProducerMove moves[MOVES];
    Sf2MoveAlignNodes nodes[MOVES];
    Sf2MoveRegistryMove entries[MOVES];
    const Sf2MoveRegistryMove *all[MOVES];
    const Sf2MoveRegistryMove *list[MOVES];
    Sf2MoveProducerMove buckets[SF2_MOVE_SET_BUCKETS][2u * MOVES];
    const Sf2MoveRegistryTrigger *trigger_list[2];
    const Sf2MoveActionTrigger *trigger_buckets[SF2_MOVE_EVENT_BUCKET_COUNT][4];
    Sf2MoveSet set;
} World;

static void init(World *w, const uint32_t codes[MOVES][2])
{
    static const Sf2MoveText names[MOVES][2] = {{TEXT("A"), TEXT("Stance")}, {TEXT("B"), TEXT("Attack")},
                                                {TEXT("C"), TEXT("Attack")}, {TEXT("D"), TEXT("Fall")}};
    memset(w, 0, sizeof(*w));
    for (uint32_t i = 0u; i < MOVES; ++i) {
        for (uint32_t e = 0u; e < 2u; ++e) w->specs[i][e].spec.type = codes[i][e];
        w->moves[i].select = &w->select[i];
        w->moves[i].names = (Sf2MoveTextList){names[i], 2u};
        w->moves[i].events = w->specs[i];
        w->moves[i].event_count = 2u;
        w->nodes[i] = (Sf2MoveAlignNodes){TEXT("Heel_1"), TEXT("Heel_2"), 1u, 1u, 1u, 1u, -1, -1, -1, -1};
        w->entries[i] = (Sf2MoveRegistryMove){&w->moves[i], 0, 0u, &w->nodes[i], 0u, {0u, 0u, 0u}};
        w->all[i] = &w->entries[i];
    }
    w->set.moves = (Sf2MoveSetMoves){w->list, 0u, MOVES};
    w->set.triggers = (Sf2MoveSetTriggers){w->trigger_list, 0u, 2u};
    for (uint32_t b = 0u; b < SF2_MOVE_SET_BUCKETS; ++b)
        w->set.move_buckets[b] = (Sf2MoveSetMoveBucket){w->buckets[b], 0u, 2u * MOVES};
    for (uint32_t b = 0u; b < SF2_MOVE_EVENT_BUCKET_COUNT; ++b)
        w->set.trigger_buckets[b] = (Sf2MoveSetTriggerBucket){w->trigger_buckets[b], 0u, 4u};
}

static uint32_t holds(const Sf2MoveLock *lock, const Sf2MoveLockContext *x)
{
    const Sf2MoveLock *list[1] = {lock};
    uint32_t value = 77u;
    return sf2_move_locks_eval(list, 1u, x, &value, 0) == SF2_ANIM_OK ? value : 99u;
}

static int test_locks(void)
{
    const Sf2MoveLockItem items[2] = {{TEXT("Skeleton"), TEXT("Skeleton"), TEXT("S")}, {TEXT("Weapon"), TEXT("Fists"), TEXT("W")}};
    const Sf2MoveText mine[1] = {TEXT("P")}, theirs[2] = {TEXT("Q"), TEXT("P")};
    Sf2MoveLockContext x = {items, 2u, 10u, {mine, 1u}, {theirs, 2u}};
    Sf2MoveLock item = {0, 0u, TEXT("Weapon"), TEXT("Fists"), none, 0u, SF2_MOVE_LOCK_ITEM, 1u, 0u, 0u};
    CHECK(holds(&item, &x) == 1u);
    item.name = (Sf2MoveText)TEXT("S");     /* fields of two different items */
    CHECK(holds(&item, &x) == 0u);
    item.negate = 1u;
    CHECK(holds(&item, &x) == 1u);
    Sf2MoveLock any = {0, 0u, none, none, none, 0u, SF2_MOVE_LOCK_ITEM, 1u, 0u, 0u};
    CHECK(holds(&any, &x) == 1u);
    x.item_count = 0u;
    CHECK(holds(&any, &x) == 0u);
    x.item_count = 2u;

    Sf2MoveLock perk = {0, 0u, none, none, TEXT("P"), 0u, SF2_MOVE_LOCK_PERK, 5u, 0u, 0u};
    CHECK(holds(&perk, &x) == 1u);
    x.enemy_perks.count = 1u;
    CHECK(holds(&perk, &x) == 0u);          /* Both needs both sides */
    perk.player = 2u;
    CHECK(holds(&perk, &x) == 0u);
    perk.player = 1u;
    CHECK(holds(&perk, &x) == 1u);

    Sf2MoveLock screen = {0, 0u, none, none, none, sf2_move_lock_screen((Sf2MoveText)TEXT("Fight")), SF2_MOVE_LOCK_SCREEN, 1u, 0u, 0u};
    CHECK(screen.value == 10u && holds(&screen, &x) == 1u);
    CHECK(sf2_move_lock_screen((Sf2MoveText)TEXT("Figh")) == 0u && sf2_move_lock_screen(none) == 0u);
    x.screen = 2u;
    const Sf2MoveLock *children[2] = {&screen, &perk};
    Sf2MoveLock either = {children, 2u, none, none, none, 1u, SF2_MOVE_LOCK_OPERATOR, 1u, 0u, 0u};
    CHECK(holds(&either, &x) == 1u);
    either.value = 0u;                      /* And */
    CHECK(holds(&either, &x) == 0u);
    either.child_count = 0u;
    CHECK(holds(&either, &x) == 1u);
    either.value = 1u;
    CHECK(holds(&either, &x) == 0u);
    either.kind = 4u;
    CHECK(holds(&either, &x) == 99u);
    return 0;
}

static int test_reload(void)
{
    static World w;
    static const uint32_t codes[MOVES][2] = {{10u, 10u}, {2u, 12u}, {15u, 0u}, {15u, 6u}};
    init(&w, codes);
    const Sf2MoveText node_names[2] = {TEXT("Heel_2"), TEXT("Heel_1")};
    const Sf2ScenePair pair = {1u, 0u};
    const Sf2MoveNodeScene scene = {node_names, 2u, &pair, 1u};
    Sf2MoveNodeScenes scenes = {&scene, 0, 0};
    const Sf2MoveText attack[1] = {TEXT("Attack")};
    const Sf2MoveTextList excluded = {attack, 1u};
    const Sf2MoveLockContext x = {0, 0u, 10u, {0, 0u}, {0, 0u}};
    Sf2MoveSetStats st;

    w.entries[0].flag_58 = 1u;
    CHECK(sf2_move_set_reload(&w.set, w.all, MOVES, &x, 0, &scenes, &st) == SF2_ANIM_OK);
    CHECK(st.tested == 4u && st.added == 4u && st.excluded == 0u && st.diagnostics == 0u);
    CHECK(w.set.move_buckets[5].count == 1u);       /* two equal Events, one entry */
    CHECK(w.set.move_buckets[SF2_MOVE_SET_FLAGGED].count == 1u);
    CHECK(w.set.move_buckets[0].count == 5u);       /* C twice: code 0 and the tail */
    CHECK(w.set.move_buckets[0].items[2].select == &w.select[2] && w.set.move_buckets[0].items[3].select == &w.select[2]);
    CHECK(w.set.move_buckets[12].count == 2u);
    CHECK(w.nodes[0].pivot == 1 && w.nodes[0].pivot_mirror == 0 && w.nodes[0].position == 0 && w.nodes[0].position_mirror == 1);
    CHECK(w.set.moves_changed && w.set.info_changed && w.set.points_unbound);

    /* ModExpires keeps its Moves {C, D}. Without C, D is still last there
     * and is not repeated; with C both are added again. */
    CHECK(sf2_move_set_reload(&w.set, w.all, MOVES, &x, &excluded, &scenes, &st) == SF2_ANIM_OK);
    CHECK(st.excluded == 2u && w.set.moves.count == 2u && w.set.move_buckets[2].count == 0u);
    CHECK(w.set.move_buckets[12].count == 2u);
    CHECK(sf2_move_set_reload(&w.set, w.all, MOVES, &x, 0, &scenes, 0) == SF2_ANIM_OK);
    CHECK(w.set.move_buckets[12].count == 4u);

    /* A failed reload changes nothing. */
    static World copy;
    w.set.move_buckets[12].capacity = 5u;
    copy = w;
    CHECK(sf2_move_set_reload(&w.set, w.all, MOVES, &x, 0, &scenes, 0) == SF2_ANIM_RANGE);
    CHECK(!memcmp(&copy, &w, sizeof(w)));

    /* Position of a missing enemy: 0 and two messages, retried each time. */
    w.nodes[0].position_player = 2u;
    CHECK(sf2_move_set_resolve_nodes(&w.set, &scenes, &st) == SF2_ANIM_OK && w.nodes[0].position == 0 && st.diagnostics == 2u);
    scenes.enemy = &scene;
    w.nodes[0].position_name = (Sf2MoveText)TEXT("Heel_1");
    CHECK(sf2_move_set_resolve_nodes(&w.set, &scenes, &st) == SF2_ANIM_OK && w.nodes[0].position == 1 && st.diagnostics == 0u);
    w.nodes[1].pivot = -1;
    w.nodes[1].pivot_player = 3u;
    CHECK(sf2_move_set_resolve_nodes(&w.set, &scenes, &st) == SF2_ANIM_UNSUPPORTED && w.nodes[1].pivot == -1);

    Sf2MoveDispatchModel dispatch;
    memset(&dispatch, 0, sizeof(dispatch));
    sf2_move_set_publish(&w.set, &dispatch);
    CHECK(dispatch.move_buckets[12].count == 4u && dispatch.move_buckets[0].moves == w.buckets[0]);
    return 0;
}

static int test_triggers(void)
{
    static World w;
    static const uint32_t codes[MOVES][2] = {{0u, 0u}, {0u, 0u}, {0u, 0u}, {0u, 0u}};
    init(&w, codes);
    Sf2MoveProducerEventSpec specs[2];
    memset(specs, 0, sizeof(specs));
    specs[0].spec.type = 6u;
    specs[1].spec.type = 15u;
    const Sf2MoveActionTrigger a = {specs, 2u, 0, 0u, 1u}, b = {specs, 1u, 0, 0u, 2u};
    const Sf2MoveLock screen = {0, 0u, none, none, none, 2u, SF2_MOVE_LOCK_SCREEN, 1u, 0u, 0u};
    const Sf2MoveLock *locks[1] = {&screen};
    const Sf2MoveRegistryTrigger ta = {&a, 0, 0u}, tb = {&b, locks, 1u};
    const Sf2MoveRegistryTrigger *all[2] = {&ta, &tb};
    Sf2MoveLockContext x = {0, 0u, 10u, {0, 0u}, {0, 0u}};
    CHECK(sf2_move_set_select_triggers(&w.set, all, 2u, &x, 0) == SF2_ANIM_OK && w.set.triggers.count == 1u);
    CHECK(sf2_move_set_build_trigger_buckets(&w.set) == SF2_ANIM_OK);
    CHECK(w.set.trigger_buckets[8].count == 1u && w.set.trigger_buckets[12].count == 1u && w.set.trigger_buckets[0].count == 1u);
    x.screen = 2u;
    CHECK(sf2_move_set_select_triggers(&w.set, all, 2u, &x, 0) == SF2_ANIM_OK && w.set.triggers.count == 2u);
    /* Not cleared: A is already last in bucket 8 and stays single there. */
    CHECK(sf2_move_set_build_trigger_buckets(&w.set) == SF2_ANIM_OK);
    CHECK(w.set.trigger_buckets[8].count == 2u && w.set.trigger_buckets[8].items[1] == &b && w.set.trigger_buckets[0].count == 3u);
    w.set.triggers.capacity = 1u;
    CHECK(sf2_move_set_select_triggers(&w.set, all, 2u, &x, 0) == SF2_ANIM_RANGE && w.set.triggers.count == 2u);
    return 0;
}

static int test_register(void)
{
    static Sf2MoveUpdateModel a, b;
    static Sf2MoveContextOwnedModel oa, ob;
    Sf2MoveUpdateModel *models[1];
    Sf2MoveContextOwnedModel *owners[1];
    Sf2MoveContextManager contexts = {owners, 0u, 0, 0u, 0u};
    Sf2MoveEventSlot pool[2];
    const Sf2MoveProducerEvent *events[2], *pending[2];
    Sf2MoveManager m;
    memset(&m, 0, sizeof(m));
    memset(pool, 0, sizeof(pool));
    a.producer.owner = &oa;
    b.producer.owner = &ob;
    m.contexts = &contexts;
    m.models = models;
    m.pool = pool;
    m.pool_capacity = 2u;
    m.events = events;
    m.event_capacity = 2u;
    m.pending = pending;
    m.pending_capacity = 2u;
    Sf2MoveManagerModels grow = {&m, models, owners, 1u};
    uint32_t flag = 9u;
    CHECK(sf2_move_manager_register(&grow, &a, &flag) == SF2_ANIM_OK && flag == 1u && contexts.model_count == 1u);
    CHECK(sf2_move_manager_register(&grow, &a, &flag) == SF2_ANIM_OK && flag == 0u && m.model_count == 1u);
    CHECK(sf2_move_manager_register(&grow, &b, &flag) == SF2_ANIM_RANGE && m.model_count == 1u);

    Sf2MoveEventPayload p;
    memset(&p, 0, sizeof(p));
    p.first = &a;
    CHECK(sf2_move_manager_observe(&m, &a, 3u, &p, &flag) == SF2_ANIM_OK && flag == 1u && events[0]->base.type == 10u);
    CHECK(sf2_move_manager_observe(&m, &a, 1u, &p, &flag) == SF2_ANIM_OK && flag == 1u && pending[0]->base.type == 12u);
    CHECK(sf2_move_manager_observe(&m, &a, 4u, &p, &flag) == SF2_ANIM_RANGE && flag == 0u);
    CHECK(sf2_move_manager_observe(&m, &b, 3u, &p, &flag) == SF2_ANIM_OK && flag == 0u && m.event_count == 1u);
    CHECK(sf2_move_manager_observe(&m, &a, 6u, &p, &flag) == SF2_ANIM_UNSUPPORTED);
    return 0;
}

int main(void)
{
    if (test_locks() || test_reload() || test_triggers() || test_register()) return 1;
    puts("test_move_registration: PASS");
    return 0;
}
