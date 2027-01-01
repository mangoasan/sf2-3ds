#include "sf2/fight_ai.h"
#include "sf2/fight_child.h"
#include "sf2/fight_tactic_table.h"
#include "sf2/move_registration.h"
#include "sf2/pow2.h"
#include "sf2/random.h"

#include <string.h>

/* SF2 1.9.38 brain of a fighter with a "Random" Tactic, and what a "Tabular" one shares with it. */

/* vcvt.s32.f32. */
int32_t sf2_tactic_int(float f)
{
    if (!(f >= -2147483648.0f)) return f < 0.0f ? INT32_MIN : 0;
    return f >= 2147483648.0f ? INT32_MAX : (int32_t)f;
}

/* 0x4a20ee30 (two steps). */
float sf2_tactic_unit(uint32_t *state)
{
    const float scale = (float)0x80000000u;
    const float a = (float)sf2_random_next(state) / scale;
    const float b = (float)sf2_random_next(state) / scale;
    return a + b / scale;
}

float sf2_tactic_sum(const Sf2TacticValue *v, const Sf2TacticState *s)
{
    float sum = s->hit * v->hit;                                /* 4a4399e8.. in this order, no FMA */
    sum = sum + s->counter * v->counter;
    sum = sum + (1.0f - s->health) * v->health;
    sum = sum + (1.0f - s->enemy_health) * v->enemy_health;
    sum = sum + (float)s->enemy_frame * v->enemy_frame;
    sum = sum + (float)s->magic * v->magic;
    sum = sum + (float)s->ranged * v->ranged;
    sum = sum + s->damage * v->damage;
    sum = sum + (float)s->child_frame * v->child_frame;
    sum = sum + s->distance * v->distance;
    return sum + v->shift;
}

float sf2_tactic_shape(const Sf2TacticValue *v, float sum)
{
    sum = sum + 0.0f;                                           /* the lists +0x48 and +0x54 are empty */
    sum = sum + 0.0f;
    if (v->linear == 1u) {
        if (sum >= 0.0f) return v->base + (v->limit - v->base) * (sum <= 1.0f ? sum : 1.0f);
        return v->base + (v->antilimit - v->base) * (sum < -1.0f ? 1.0f : -sum);
    }
    if (v->linear) return 0.0f;
    if (sum >= 0.0f) return v->limit + (v->base - v->limit) * sf2_pow2f(-sum);
    return v->antilimit + (v->base - v->antilimit) * sf2_pow2f(sum);
}

float sf2_tactic_value(const Sf2TacticValue *v, const Sf2TacticState *s)
{
    return sf2_tactic_shape(v, sf2_tactic_sum(v, s));
}

void sf2_tactic_pick(const Sf2Tactic *t, const Sf2TacticState *s, const uint8_t *row, uint32_t count,
    uint32_t *random_state, uint32_t *picked)
{
    float sum = 0.0f;
    *picked = SF2_MOVE_SELECT_NONE;
    for (uint32_t i = 0u; i < count; ++i)                       /* 4a435c64: whole numbers here */
        sum = sum + (row[i] ? (float)sf2_tactic_int(sf2_tactic_value(&t->weights[row[i] - 1u].value, s)) : 0.0f);
    if (!(sum > 0.0f)) return;
    float left = sum * sf2_tactic_unit(random_state);                      /* 0x4a20ee98 */
    for (uint32_t i = 0u; i < count; ++i) {                     /* and the weights as they are here */
        left = left - (row[i] ? sf2_tactic_value(&t->weights[row[i] - 1u].value, s) : 0.0f);
        if (left < 0.0f) { *picked = i; return; }
    }
}

static int same_text(const Sf2MoveText *a, const Sf2MoveText *b)
{
    return a->length == b->length && (!a->length || !memcmp(a->data, b->data, a->length));
}

/* The first weight without a name or with one of the Move's (0x4a46bc84). */
static uint32_t weight_row(const Sf2Tactic *t, const Sf2MoveTextList *names)
{
    for (uint32_t w = 0u; w < t->weight_count; ++w) {
        if (!t->weights[w].animation.length) return w + 1u;
        for (uint32_t n = 0u; n < names->count; ++n)
            if (same_text(&t->weights[w].animation, &names->items[n])) return w + 1u;
    }
    return 0u;
}

Sf2AnimResult sf2_fight_ai_weigh(const Sf2Fight *fight, Sf2FightMind *mind)
{
    const Sf2Tactic *t = mind ? mind->tactic : NULL;
    if (!fight || !fight->moves || !t || !mind->rows || (!t->weights && t->weight_count)) return SF2_ANIM_ARGUMENT;
    if (t->weight_count > 254u) return SF2_ANIM_UNSUPPORTED;
    for (uint32_t n = 0u; n < fight->move_count; ++n) {
        if (!fight->moves[n].names.count) return SF2_ANIM_ARGUMENT;
        mind->rows[n] = (uint8_t)weight_row(t, &fight->moves[n].names);
    }
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_ai_init(Sf2FightAi *ai, const Sf2Fight *fight, Sf2MoveText node)
{
    if (!ai || !ai->minds || !ai->registry || !fight || !fight->models || !fight->moves || !node.length ||
        (!ai->equivalents && ai->equivalent_count))
        return SF2_ANIM_ARGUMENT;
    ai->decisions = 0u;
    for (uint32_t i = 0u; i < fight->model_count; ++i) {
        Sf2FightMind *mind = &ai->minds[i];
        const Sf2MoveNodeScene *scene = fight->models[i]->points->names;
        mind->node = 0u;
        while (mind->node < scene->node_count && !same_text(&scene->names[mind->node], &node)) ++mind->node;
        if (mind->node == scene->node_count) return SF2_ANIM_UNSUPPORTED;
        if (!mind->tactic) continue;
        Sf2AnimResult rc = sf2_fight_ai_weigh(fight, mind);
        if (rc != SF2_ANIM_OK) return rc;
        mind->enemy_move = mind->own_move = 0u;
        memset(mind->chances, 0, sizeof(mind->chances));
        mind->distance_error = 0.0f;
        mind->frame_error = mind->response = 0;
        memset(&mind->seen, 0, sizeof(mind->seen));
    }
    return SF2_ANIM_OK;
}

static uint32_t number_of(const Sf2Fight *fight, const Sf2FightModel *m)
{
    uint32_t i = 0u;
    while (i < fight->model_count && fight->models[i] != m) ++i;
    return i;
}

static uint32_t move_number(const Sf2Fight *fight, const Sf2FightModel *m)
{
    return m->current ? (uint32_t)(m->current - fight->moves) + 1u : 0u;
}

/* 0x4a46be80. */
static uint32_t instead_of(const Sf2FightAi *ai, uint32_t move)
{
    for (uint32_t k = 0u; k < ai->equivalent_count; ++k)
        if (ai->equivalents[k].move == move) return ai->equivalents[k].instead;
    return move;
}

/* 0x4a44218c, and the shorter one built inside 0x4a442428 and 0x4a442580:
 * whole is 0 there, the distance and the playing Moves stay empty. */
Sf2AnimResult sf2_fight_ai_look(const Sf2FightAi *ai, const Sf2Fight *fight, const Sf2FightEnemies *enemies,
    const Sf2FightHits *hits, uint32_t i, uint32_t whole, Sf2TacticState *s)
{
    const Sf2FightModel *m = fight->models[i];
    const Sf2FightMind *mind = &ai->minds[i];
    const Sf2MoveProducerModel *them = m->move.model.event_other;
    if (!them || !them->owner || them->parent) return SF2_ANIM_UNSUPPORTED;
    const Sf2FightModel *enemy = (const Sf2FightModel *)(const void *)them;
    const uint32_t e = number_of(fight, enemy);
    if (e == fight->model_count) return SF2_ANIM_ARGUMENT;
    if (mind->enemy_move > fight->move_count) return SF2_ANIM_RANGE;
    *s = (Sf2TacticState){0.0f, 0.0f, 0.0f, 0.0f, 0, 0, 0, 0u, 0.0f, 0, 0.0f, 0u, 0u};
    const Sf2MoveUpdateMove *about = mind->enemy_move ? fight->moves[mind->enemy_move - 1u].update : NULL;
    Sf2MoveTrackerRecord known;
    Sf2AnimResult rc = sf2_move_tracker_read(&enemies->move.trackers[i], about, m->hits, mind->tactic->half_life, &known);
    if (rc != SF2_ANIM_OK) return rc;                           /* 0x4a4a067c */
    s->counter = known.f0c;
    s->hit = known.f08;
    s->damage = known.f14;
    s->health = hits->models[i].health;
    s->enemy_health = hits->models[e].health;
    const Sf2AnimPlayer *player = &enemy->animation.loop.player;
    s->enemy_frame = player->playing & 0xffu ? (int32_t)player->ticks : 0;      /* 0x4a44ef50 */
    s->ranged = mind->ranged;
    s->magic = m->move.model.producer.owner->model.bullets[0];
    if (fight->children) s->child_frame = sf2_fight_children_frame(fight->children, enemy);     /* 0x4a441e1c */
    if (!whole) return SF2_ANIM_OK;
    /* 0x4a4420a0: NPivot has no mirrored twin, so no side is chosen. */
    const float apart = m->runtime->nodes[mind->node].position.x - enemy->runtime->nodes[ai->minds[e].node].position.x;
    s->distance = apart < 0.0f ? -apart : apart + 0.0f;
    s->own_move = move_number(fight, m);
    s->enemy_move = move_number(fight, enemy);
    return SF2_ANIM_OK;
}

float sf2_tactic_between(const Sf2TacticValue value[2], const Sf2TacticState *s, uint32_t *random_state)
{
    const float low = sf2_tactic_value(&value[0], s), high = sf2_tactic_value(&value[1], s);
    return low + sf2_tactic_unit(random_state) * (high - low);
}

/* 0x4a442428. */
Sf2AnimResult sf2_fight_ai_draw(Sf2FightAi *ai, const Sf2Fight *fight, const Sf2FightEnemies *enemies, const Sf2FightHits *hits, uint32_t i)
{
    Sf2FightMind *mind = &ai->minds[i];
    uint32_t *random_state = &fight->manager->random_state;
    Sf2AnimResult rc = sf2_fight_ai_look(ai, fight, enemies, hits, i, 0u, &mind->seen);
    if (rc != SF2_ANIM_OK) return rc;
    for (uint32_t k = 0u; k < 6u; ++k) mind->chances[k] = sf2_tactic_unit(random_state);
    mind->distance_error = sf2_tactic_between(mind->tactic->distance_error, &mind->seen, random_state);
    mind->frame_error = sf2_tactic_int(sf2_tactic_between(mind->tactic->frame_error, &mind->seen, random_state));
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_ai_started(Sf2FightAi *ai, const Sf2Fight *fight, const Sf2FightEnemies *enemies,
    const Sf2FightHits *hits, uint32_t starter)
{
    if (!ai || !fight || !enemies || !hits || starter >= fight->model_count) return SF2_ANIM_ARGUMENT;
    const Sf2FightModel *m = fight->models[starter];
    const Sf2MoveProducerModel *them = m->move.model.event_other;
    if (!m->move.model.producer.owner->model.enemy || !them) return SF2_ANIM_OK;
    const uint32_t e = number_of(fight, (const Sf2FightModel *)(const void *)them);
    if (e == fight->model_count) return SF2_ANIM_ARGUMENT;
    const uint32_t playing = m->animation.loop.player.playing & 0xffu;
    const uint32_t move = move_number(fight, m);
    if (ai->minds[e].tactic && playing && move) {               /* 0x4a442580 */
        Sf2FightMind *mind = &ai->minds[e];
        uint32_t *random_state = &fight->manager->random_state;
        mind->enemy_move = instead_of(ai, move);
        Sf2AnimResult rc = sf2_fight_ai_draw(ai, fight, enemies, hits, e);
        if (rc != SF2_ANIM_OK) return rc;
        /* 4a442698: the same state once more. */
        mind->response = sf2_tactic_int(sf2_tactic_between(mind->tactic->response_delay, &mind->seen, random_state)) + 1;
    }
    if (ai->minds[starter].tactic) {                            /* 0x4a4422f0 */
        Sf2FightMind *mind = &ai->minds[starter];
        mind->own_move = playing && move ? instead_of(ai, move) : 0u;
        if (mind->table && mind->table->tables) sf2_table_mind_started(mind->table, mind->own_move);
    }
    return SF2_ANIM_OK;
}

void sf2_fight_ai_recall(const Sf2FightAi *ai, const Sf2Fight *fight, uint32_t i, Sf2FightMind *mind)
{
    const Sf2FightModel *m = fight->models[i], *enemy = (const Sf2FightModel *)(const void *)m->move.model.event_other;
    const uint32_t mine = m->animation.loop.player.playing & 0xffu ? move_number(fight, m) : 0u;
    const uint32_t theirs = enemy && enemy->animation.loop.player.playing & 0xffu ? move_number(fight, enemy) : 0u;
    mind->own_move = mine ? instead_of(ai, mine) : 0u;
    mind->enemy_move = theirs ? instead_of(ai, theirs) : 0u;
}

uint32_t sf2_fight_ai_reads(const Sf2FightAi *ai, uint32_t model_count)
{
    uint32_t any = 0u;
    for (uint32_t i = 0u; i < model_count && i < SF2_FIGHT_SESSION_FIGHTERS; ++i) any |= ai->minds[i].table && ai->minds[i].table->tables && ai->minds[i].tactic;
    return any;
}

Sf2AnimResult sf2_fight_ai_think(Sf2FightAi *ai, const Sf2Fight *fight, const Sf2FightEnemies *enemies, const Sf2FightHits *hits)
{
    if (!ai || !fight || !hits) return SF2_ANIM_ARGUMENT;
    for (uint32_t i = 0u; i < fight->model_count; ++i) {
        if (sf2_fight_is_child(fight->models[i])) continue;     /* attributes +0x8e is 0 */
        Sf2FightModel *m = fight->models[i];
        Sf2MoveProducerModel *me = &m->move.model.producer;
        const Sf2MoveContextModel *enemy = me->owner->model.enemy;
        const uint32_t e = enemy && m->move.model.event_other ?
            number_of(fight, (const Sf2FightModel *)(const void *)m->move.model.event_other) : fight->model_count;
        const uint32_t weak = e < fight->model_count && hits->models[e].health / enemy->max_health <= ai->threshold;
        me->spare = ai->minds[i].tactic && ai->minds[i].cheat && weak ? SF2_MOVE_SPARE_YES : SF2_MOVE_SPARE_NO;
        if (!ai->minds[i].tactic || me->owner->model.round_stage != 2) continue;
        if (ai->minds[i].table && ai->minds[i].table->tables) { /* 4a495540: Type Tabular */
            Sf2AnimResult rc = sf2_fight_table_think(ai, fight, enemies, hits, i);
            if (rc != SF2_ANIM_OK) return rc;
            continue;
        }
        if (m->delay) {                                         /* 4a495554; nothing sets the byte +0x674 */
            if (m->delay > 0) --m->delay;
            continue;
        }
        m->delay = -1;
        Sf2MoveEventPayload payload = {0};
        payload.first = &m->move.model;
        Sf2AnimResult rc = sf2_move_manager_post(fight->manager, 2u, &payload, 1u);
        if (rc != SF2_ANIM_OK) return rc;
        ++ai->decisions;
    }
    return SF2_ANIM_OK;
}

/* ------------------------------------------------------------ 0x4a4872c0 */

static uint32_t id_of(const Sf2Fight *fight, const Sf2MoveCandidate *c)
{
    const Sf2ModelPlayMove *play = c->move ? c->move->play : NULL;
    return play && play->fields && play->fields->id <= fight->move_count ? play->fields->id : 0u;
}

static Sf2AnimResult allow(void *context, uint32_t i, const Sf2MoveCandidate *candidate, const Sf2MoveInnerInfo *info,
                           uint32_t *allowed)
{
    const Sf2FightAiFrame *f = context;
    const uint32_t id = id_of(f->fight, candidate);
    if (!id || i >= f->fight->model_count) return SF2_ANIM_ARGUMENT;
    return sf2_move_tactics_allow(&f->fight->models[i]->move.model.producer, &f->enemies->move.directions,
                                  f->ai->registry[id - 1u]->move, info->tactics, info->tactic_count, candidate->word_14, allowed);
}

/* 0x4a485b80 -> 0x4a442298. */
static Sf2AnimResult pick(void *context, uint32_t i, const Sf2MoveCandidate *candidates, const uint32_t *work,
                          uint32_t count, uint32_t *random_state, uint32_t *picked)
{
    const Sf2FightAiFrame *f = context;
    uint8_t row[SF2_FIGHT_AI_CANDIDATES];
    if (i >= f->fight->model_count) return SF2_ANIM_ARGUMENT;
    Sf2FightMind *mind = &f->ai->minds[i];
    if (!mind->tactic) return SF2_ANIM_UNSUPPORTED;
    if (count > SF2_FIGHT_AI_CANDIDATES) return SF2_ANIM_RANGE;
    for (uint32_t k = 0u; k < count; ++k) {
        const uint32_t id = id_of(f->fight, &candidates[work[k]]);
        if (!id) return SF2_ANIM_ARGUMENT;
        row[k] = mind->rows[id - 1u];
    }
    Sf2AnimResult rc = sf2_fight_ai_look(f->ai, f->fight, f->enemies, f->hits, i, 1u, &mind->seen);
    if (rc == SF2_ANIM_OK) sf2_tactic_pick(mind->tactic, &mind->seen, row, count, random_state, picked);
    return rc;
}

Sf2MoveMinds sf2_fight_ai_minds(Sf2FightAiFrame *frame)
{
    return (Sf2MoveMinds){allow, pick, frame};
}

_Static_assert(sizeof(Sf2TacticValue) == 60, "TacticValue layout");
_Static_assert(sizeof(Sf2TacticState) == 52, "TacticState layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2TacticWeight) == 68, "TacticWeight ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2Tactic) == 376, "Tactic ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightMind) == 120, "FightMind ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightAi) == 24, "FightAi ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightAiFrame) == 16, "FightAiFrame ARM32");
