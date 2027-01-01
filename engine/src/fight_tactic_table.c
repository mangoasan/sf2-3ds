#include "sf2/fight_child.h"
#include "sf2/fight_tactic_table.h"
#include "sf2/pow2.h"

#include <string.h>

/* SF2 1.9.38 brain of a fighter with a "Tabular" Tactic. Numbers of Moves are
 * those of Sf2Fight.moves + 1, 0 is the original NULL. */

enum { VALUE_COUNTER, VALUE_DODGE, VALUE_BLOCK, VALUE_SAFE, VALUE_TABLE, VALUE_CAUTIOUS, VALUE_MISSILE, VALUE_MAGIC,
       VALUE_ANSWER_MIN, VALUE_ANSWER_MAX, VALUE_ROWS };
enum { TABLE_ATTACK, TABLE_MOVEMENT, TABLE_DODGE };
enum { DEFEND_NOT = 1, DEFEND_COUNTER, DEFEND_DODGE, DEFEND_BLOCK };
enum { DECIDED_ATTACK = 0, DECIDED_MOVEMENT = 1, DECIDED_DODGE = 2, DECIDED_CAUTIOUS = 5, DECIDED_QUICK = 6, DECIDED_EVADE = 9,
       DECIDED_BLOCK = 10, DECIDED_CHANCE = -2 };
#define LONG_WAIT (-2000000000)
#define FAR_AWAY 1e35f                  /* 0x799a130c */

static uint32_t checksum(const uint8_t *data, size_t count)
{
    static const uint32_t table[16] = {
        0x00000000u, 0x1db71064u, 0x3b6e20c8u, 0x26d930acu, 0x76dc4190u, 0x6b6b51f4u, 0x4db26158u, 0x5005713cu,
        0xedb88320u, 0xf00f9344u, 0xd6d6a3e8u, 0xcb61b38cu, 0x9b64c2b0u, 0x86d3d2d4u, 0xa00ae278u, 0xbdbdf21cu};
    uint32_t crc = 0xffffffffu;
    for (size_t i = 0u; i < count; ++i) {
        crc ^= data[i];
        crc = (crc >> 4) ^ table[crc & 15u];
        crc = (crc >> 4) ^ table[crc & 15u];
    }
    return ~crc;
}

Sf2AnimResult sf2_tactic_tables_open(Sf2TacticTables *t, const void *data, size_t size, uint32_t pack_checksum, uint32_t move_count)
{
    if (!t || !data || (uintptr_t)data % 4u) return SF2_ANIM_ARGUMENT;
    memset(t, 0, sizeof(*t));
    const Sf2TacticTablesHeader *h = data;
    if (size < sizeof(*h) || h->magic != SF2_TACTIC_TABLES_MAGIC || h->version != SF2_TACTIC_TABLES_VERSION || h->size != size ||
        h->pack_checksum != pack_checksum || h->move_count != move_count || !h->step || h->label_count > SF2_TACTIC_TABLE_LABELS ||
        h->quick_count > SF2_TACTIC_TABLE_ROWS || h->evade_count > SF2_TACTIC_TABLE_ROWS || h->value_count != VALUE_ROWS)
        return SF2_ANIM_FORMAT;
    const uint8_t *base = data;
    if (checksum(base + sizeof(*h), size - sizeof(*h)) != h->checksum) return SF2_ANIM_FORMAT;
    for (uint32_t k = 0u; k < SF2_TACTIC_SECTIONS; ++k)
        if (h->offsets[k] % 4u || h->offsets[k] < sizeof(*h) || h->offsets[k] > size) return SF2_ANIM_FORMAT;
#define AT(k) ((const void *)(base + h->offsets[k]))
    t->moves = AT(0);
    t->spans = AT(1);
    t->shifts = AT(2);
    t->sets = AT(3);
    t->parts = AT(4);
    t->frames = AT(5);
    t->rows = AT(6);
    t->pairs = AT(7);
    t->values = AT(8);
    t->factors = AT(9);
    t->lists = AT(10);
    t->ranges = AT(11);
    t->texts = AT(12);
#undef AT
    if (h->weapon_count > 1u) {
        const size_t sets = (size_t)(h->weapon_count - 1u) * move_count * 3u * sizeof(uint16_t);
        if (h->weapon_count > 16u || h->weapon_sets % 4u || h->weapon_sets < sizeof(*h) || h->weapon_sets > size || size - h->weapon_sets < sets)
            return SF2_ANIM_FORMAT;
        t->weapon_sets = (const void *)(base + h->weapon_sets);
    }
    t->list_count = (h->offsets[11] - h->offsets[10]) / 2u;
    t->first_weight = (uint32_t)VALUE_ROWS + h->wait_count + h->quick_count + h->evade_count;
    t->value_count = (h->offsets[9] - h->offsets[8]) / (uint32_t)sizeof(Sf2TableValue);
    if (h->offsets[9] < h->offsets[8] || t->value_count < t->first_weight) return SF2_ANIM_FORMAT;
    t->header = h;
    return SF2_ANIM_OK;
}

uint32_t sf2_tactic_tables_weapon(const Sf2TacticTables *t, uint32_t loadout)
{
    if (!t || !t->header) return 0u;
    if (t->header->loadout_weapons & SF2_TACTIC_BARE_FROM)
        return t->header->weapon_count > 1u && loadout >= (t->header->loadout_weapons & 0xffffu) ? 1u : 0u;
    if (loadout >= 8u) return 0u;
    const uint32_t n = t->header->loadout_weapons >> (4u * loadout) & 15u;
    return n < t->header->weapon_count ? n : 0u;
}

static int same_text(const Sf2MoveText *a, const char *b)
{
    return a->length < 32u && !memcmp(a->data, b, a->length) && !b[a->length];
}

static const char *text_at(const Sf2TacticTables *t, uint32_t n) { return t->texts + 32u * n; }

Sf2AnimResult sf2_table_mind_init(Sf2TableMind *d, const Sf2TacticTables *t, const Sf2FightModel *m)
{
    if (!d || !t || !t->header || !m || !m->runtime || !m->points || !d->owned || !d->seen) return SF2_ANIM_ARGUMENT;
    const Sf2MoveNodeScene *scene = m->points->names;
    d->tables = t;
    for (uint32_t k = 0u; k < t->header->label_count; ++k) {
        uint32_t n = 0u;
        while (n < scene->node_count && !same_text(&scene->names[n], text_at(t, k))) ++n;
        if (n == scene->node_count) return SF2_ANIM_UNSUPPORTED;
        d->label_node[k] = d->label_twin[k] = n;
        for (uint32_t p = 0u; scene->pairs && p < scene->pair_count; ++p) {     /* Node +0x8 */
            if (scene->pairs[p].first == n) { d->label_twin[k] = scene->pairs[p].second; break; }
            if (scene->pairs[p].second == n) { d->label_twin[k] = scene->pairs[p].first; break; }
        }
    }
    memset(d->seen, 0, t->list_count * sizeof(*d->seen));
    d->left_to_chance = 0;
    d->enemy_frame = d->own_frame = 0;
    d->wait = 1;
    d->answering = d->chance = d->off_step = d->evading = 0u;
    d->safe = d->attack = d->cautious = d->missile = d->magic = 0u;
    memset(d->quick, 0, sizeof(d->quick));
    memset(d->evade, 0, sizeof(d->evade));
    d->decision = -1;
    d->defense = DEFEND_NOT;
    memset(d->quick_chance, 0, sizeof(d->quick_chance));
    memset(d->evade_chance, 0, sizeof(d->evade_chance));
    d->answers = 0u;
    return SF2_ANIM_OK;
}

void sf2_table_mind_started(Sf2TableMind *d, uint32_t own_move)
{
    if (own_move && d->tables->moves[own_move - 1u].flags & SF2_TABLE_MOVE_UNEXPECTED) d->wait = 1;     /* 4a4423cc */
}

/* One possible answer: a Move (0: nothing) and how long it lasts. */
typedef struct {
    uint16_t move;
    int32_t wait;
} Answer;

typedef struct {
    Sf2FightAi *ai;
    const Sf2Fight *fight;
    const Sf2FightEnemies *enemies;
    const Sf2FightHits *hits;
    uint32_t i, e;                      /* this fighter and its enemy */
    Sf2FightModel *me, *enemy;
    Sf2FightMind *mind;
    Sf2TableMind *table;
    const Sf2TacticTables *t;
    Sf2TacticState state;
    Sf2AnimResult rc;                   /* the first refusal */
    uint32_t count;
    Answer answers[SF2_TACTIC_TABLE_ANSWERS];   /* +0xc4 */
} Decision;

static const Sf2TableMove *move_of(const Decision *c, uint32_t move) { return &c->t->moves[move - 1u]; }
static const Sf2AnimPlayer *player_of(const Sf2FightModel *m) { return &m->animation.loop.player; }
static uint32_t playing(const Sf2FightModel *m) { return player_of(m)->playing & 0xffu; }
static int32_t facing(const Sf2FightModel *m) { return (int32_t)(int8_t)(uint8_t)(uint32_t)m->animation.loop.wall.facing; }
static float target_x(const Sf2FightModel *m) { return playing(m) ? m->animation.target_x : 0.0f; }     /* 0x4a44efbc */
static uint32_t *random_of(const Decision *c) { return &c->fight->manager->random_state; }

static uint32_t current(const Decision *c, const Sf2FightModel *m)
{
    return m->current ? (uint32_t)(m->current - c->fight->moves) + 1u : 0u;
}

/* 0x4a44ef64. */
static int32_t source_frame(const Sf2FightModel *m)
{
    const Sf2AnimPlayer *p = player_of(m);
    if (p->physics) return (int32_t)p->groups;
    return (int32_t)((p->groups > 2u ? p->groups - 2u : 0u) + p->first_frame);
}

static void add(Decision *c, uint32_t move, int32_t wait)
{
    if (c->count == SF2_TACTIC_TABLE_ANSWERS) { c->rc = c->rc == SF2_ANIM_OK ? SF2_ANIM_RANGE : c->rc; return; }
    c->answers[c->count].move = (uint16_t)move;
    c->answers[c->count++].wait = wait;
}

/* ------------------------------------------------------------ numbers */

/* 0x4a4399d8 with the loop over AnimationFactors (0x4a4a0844): the damage memory
 * of every Move called so, each record aged and, the first time, appended. */
static float value_at(Decision *c, uint32_t n, const Sf2TacticState *state)
{
    const Sf2TableValue *v = &c->t->values[n];
    float sum = sf2_tactic_sum(&v->value, state);
    for (uint32_t f = v->factors.first; f < (uint32_t)v->factors.first + v->factors.count; ++f) {
        const Sf2TableFactor *factor = &c->t->factors[f];
        float counter = 0.0f, hit = 0.0f, damage = 0.0f;
        for (uint32_t k = factor->moves.first; k < (uint32_t)factor->moves.first + factor->moves.count; ++k) {
            const uint32_t move = c->t->lists[k];
            /* A Move outside of the pack has no object here; its place in the table of Moves is its name. */
            const Sf2MoveUpdateMove *about = move <= c->fight->move_count ? c->fight->moves[move - 1u].update :
                (const Sf2MoveUpdateMove *)(const void *)((const uint32_t *)(const void *)c->t->moves + move);
            Sf2MoveTrackerRecord known;
            const Sf2AnimResult rc = sf2_move_tracker_read_near(&c->enemies->move.trackers[c->i], about, c->me->hits,
                c->mind->tactic->half_life, &c->table->seen[k], &known);
            if (rc != SF2_ANIM_OK) { c->rc = c->rc == SF2_ANIM_OK ? rc : c->rc; return 0.0f; }
            counter = counter + known.f0c;
            hit = hit + known.f08;
            damage = damage + known.f14;
        }
        float more = factor->hit * hit;
        more = more + factor->counter * counter;
        more = more + factor->damage * damage;
        sum = sum + more;
    }
    return sf2_tactic_shape(&v->value, sum);
}

static float value_of(Decision *c, uint32_t n) { return value_at(c, n, &c->state); }

/* A weight of the Tactic with its AnimationFactors. The file holds those that have them behind its other numbers; a weight is found there by
 * its 60 bytes, so a Tactic SetTactic has given reads the same file. */
static float weight_of(Decision *c, const Sf2TacticValue *weight, const Sf2TacticState *state)
{
    const uint32_t end = c->t->value_count;
    for (uint32_t n = c->t->first_weight; n < end; ++n)
        if (!memcmp(&c->t->values[n].value, weight, sizeof(*weight))) return value_at(c, n, state);
    return sf2_tactic_value(weight, state);
}

/* sf2_tactic_pick (0x4a435a14) with such weights: every one is read twice, as there. */
static void pick_weighed(Decision *c, const Sf2TacticState *s, const uint8_t *row, uint32_t *picked)
{
    const Sf2Tactic *t = c->mind->tactic;
    if (c->t->first_weight == c->t->value_count) { sf2_tactic_pick(t, s, row, c->count, random_of(c), picked); return; }
    float sum = 0.0f;
    *picked = SF2_MOVE_SELECT_NONE;
    for (uint32_t i = 0u; i < c->count; ++i) sum = sum + (row[i] ? (float)sf2_tactic_int(weight_of(c, &t->weights[row[i] - 1u].value, s)) : 0.0f);
    if (!(sum > 0.0f)) return;
    float left = sum * sf2_tactic_unit(random_of(c));
    for (uint32_t i = 0u; i < c->count; ++i) {
        left = left - (row[i] ? weight_of(c, &t->weights[row[i] - 1u].value, s) : 0.0f);
        if (left < 0.0f) { *picked = i; return; }
    }
}

static uint32_t exceeds(Decision *c, uint32_t n, float chance) { return value_of(c, n) > chance; }

/* ------------------------------------------------------------ Conditions */

static Sf2MoveProducerEventSpec *key_event(const Sf2MoveProducerMove *move)     /* 0x4a46c1b4(move, 2) */
{
    for (uint32_t s = 0u; s < move->event_count; ++s)
        if (move->events[s].spec.type == 2u) return &move->events[s];
    return NULL;
}

static Sf2MoveProducerModel *enemy_producer(const Sf2FightModel *m)
{
    return (Sf2MoveProducerModel *)(uintptr_t)m->move.model.event_other;
}

/* 0x4a444f44(brain of fighter i, move): it owns the Move, its Conditions hold
 * with any keys, and no Move that excludes it could start. */
static uint32_t possible(Decision *c, uint32_t i, uint32_t move)
{
    if (c->rc != SF2_ANIM_OK || !c->ai->minds[i].table->owned[move - 1u]) return 0u;
    Sf2FightModel *m = c->fight->models[i];
    Sf2MoveProducerModel *model = &m->move.model.producer, *enemy = enemy_producer(m);
    const Sf2MoveProducerMove *producer = c->ai->registry[move - 1u]->move;
    Sf2MoveProducerEventSpec *event = key_event(producer);
    uint32_t value = 0u;
    c->rc = sf2_move_conditions_hold(model, enemy, &c->enemies->move.directions, producer, event, &value);
    if (c->rc != SF2_ANIM_OK || !value) return 0u;
    const Sf2MoveExclusionList *excluded = &c->fight->moves[move - 1u].update->inner.exclusions;
    for (uint32_t k = 0u; k < excluded->count; ++k) {
        const uint32_t other = excluded->items[k]->play->fields->id;
        if (!c->ai->minds[i].table->owned[other - 1u]) continue;
        c->rc = sf2_move_conditions_hold(model, enemy, &c->enemies->move.directions, c->ai->registry[other - 1u]->move, event, &value);
        if (c->rc != SF2_ANIM_OK || value) return 0u;
    }
    return 1u;
}

/* 0x4a445248: only the Tactics conditions. */
static uint32_t sensible(Decision *c, uint32_t move)
{
    if (c->rc != SF2_ANIM_OK || !c->table->owned[move - 1u]) return 0u;
    Sf2MoveProducerModel *model = &c->me->move.model.producer;
    model->owner->context.prepared.condition.keys_check = 0u;
    const Sf2MoveInnerInfo *inner = &c->fight->moves[move - 1u].update->inner;
    if (!inner->tactic_count) return 1u;
    const Sf2MoveProducerMove *producer = c->ai->registry[move - 1u]->move;
    const Sf2MoveProducerEventSpec *event = key_event(producer);
    uint32_t allowed = 0u;
    c->rc = sf2_move_tactics_allow(model, &c->enemies->move.directions, producer, inner->tactics, inner->tactic_count,
                                   event ? event->id : 0u, &allowed);
    return c->rc == SF2_ANIM_OK && allowed;
}

/* ------------------------------------------------------------ places */

static float pivot_x(const Decision *c, uint32_t i)
{
    return c->fight->models[i]->runtime->nodes[c->ai->minds[i].node].position.x;
}

static int32_t side(const Decision *c) { return pivot_x(c, c->i) < pivot_x(c, c->e) ? 1 : -1; }     /* 0x4a441f5c */

/* 0x4a441fe8 -> 0x4a44ed90: _1 is the heel nearer to the enemy, _2 the other one. */
static float label_place(const Decision *c, uint32_t label)
{
    const Sf2SceneNode *nodes = c->me->runtime->nodes;
    const float node = nodes[c->table->label_node[label]].position.x, twin = nodes[c->table->label_twin[label]].position.x;
    const char *name = text_at(c->t, label);
    const char last = name[strlen(name) - 1u];
    if (c->table->label_node[label] == c->table->label_twin[label] || (last != '1' && last != '2')) return node;
    if ((side(c) == 1) == (last == '1')) return twin <= node ? node : twin;
    return node < twin ? node : twin;
}

/* 0x4a4430b4: the Move ends between the walls. */
static uint32_t inside(const Decision *c, uint32_t move)
{
    const Sf2AnimWall *wall = &c->me->animation.loop.wall;
    const float x = pivot_x(c, c->i) + (float)side(c) * move_of(c, move)->pivot_shift;
    float margin = (float)wall->margin_at_d0;
    const float other = (float)wall->margin_at_d4;
    if (margin <= other) margin = other;
    if (wall->wall_at_e0 > x - margin) return 0u;
    return !(wall->wall_at_e4 < margin + x);
}

/* A column of the places of the labels, 0 outside of the Move. */
static float shift_at(const Decision *c, uint32_t move, uint32_t label, uint32_t frame)
{
    const Sf2TableMove *m = move_of(c, move);
    return frame < m->shift_frames ? c->t->shifts[m->shift + frame * c->t->header->label_count + label] : 0.0f;
}

/* ------------------------------------------------------------ tables */

static const Sf2TableRange *set_of(const Decision *c, uint32_t move, uint32_t kind)
{
    const uint32_t w = c->table->weapon;
    const uint32_t n = w ? c->t->weapon_sets[((size_t)(w - 1u) * c->t->header->move_count + move - 1u) * 3u + kind] : move_of(c, move)->tables[kind];
    return n ? &c->t->sets[n - 1u] : NULL;
}

static const Sf2TablePart *part_called(const Decision *c, const Sf2TableRange *set, uint32_t label)
{
    for (uint32_t p = set->first; p < (uint32_t)set->first + set->count; ++p)
        if (c->t->parts[p].label == label) return &c->t->parts[p];
    return NULL;
}

/* 0x4a43b888: column of a frame, -1 outside. */
static int32_t column(const Sf2TablePart *part, int32_t frame)
{
    const uint16_t at = (uint16_t)((uint32_t)frame - (uint32_t)(int32_t)part->first_frame);
    return at < part->frame_count ? (int32_t)(int16_t)at : -1;
}

/* 0x4a441670: frames of the span of distances that holds x, -1 without one. */
static int32_t frames_at(const Decision *c, const Sf2TableRow *row, float x)
{
    const Sf2TablePair *pair = &c->t->pairs[row->pair];
    const uint32_t n = row->count;
    if (n < 2u || x < (float)(10 * pair[0].tens) || !(x < (float)(10 * pair[n - 1u].tens))) return -1;
    for (uint32_t k = 1u; k < n; ++k)
        if (x < (float)(10 * pair[k].tens)) return pair[k - 1u].frames;
    return -1;
}

static int32_t up_to_step(const Decision *c, int32_t frame)     /* 4a446a08: the next column */
{
    const int32_t step = c->t->header->step, rest = frame % step;
    if (!rest) return frame;
    return frame < 1 ? frame - rest : frame + step - rest;
}

/* 0x4a443690: every row of the column whose span holds x; a foreign Move only counts. */
static uint32_t take_rows(Decision *c, const Sf2TableRange *set, uint32_t label, int32_t frame, float x, uint32_t *foreign)
{
    const Sf2TablePart *part = part_called(c, set, label);
    const int32_t at = part ? column(part, (int32_t)(int16_t)frame) : -1;
    const uint32_t before = c->count;
    if (at < 0) return 0u;
    for (uint32_t r = c->t->frames[part->frame + (uint32_t)at]; r < c->t->frames[part->frame + (uint32_t)at + 1u]; ++r) {
        const int32_t frames = frames_at(c, &c->t->rows[r], x);
        if (frames <= 0) continue;
        if (c->t->rows[r].move) add(c, c->t->rows[r].move, frames);
        else ++*foreign;
    }
    return c->count - before;
}

/* 0x4a4463b0: a safe attack for this frame of the enemy's Move; also answers "wait". */
static uint32_t movement_table(Decision *c)
{
    const int32_t own = c->table->own_frame, theirs = c->table->enemy_frame, step = c->t->header->step;
    const uint32_t move = c->mind->own_move;
    const float error = c->mind->distance_error, enemy_x = target_x(c->enemy), turn = (float)facing(c->enemy);
    const Sf2TableRange *set = set_of(c, c->mind->enemy_move, TABLE_MOVEMENT);
    uint32_t foreign = 0u;
    c->count = 0u;
    if (!set) return 0u;
    if (move_of(c, move)->flags & SF2_TABLE_MOVE_WAITS) {               /* 0x4a446248 */
        const int32_t apart = theirs - own, rounded = up_to_step(c, apart);
        if (move_of(c, move)->label)
            (void)take_rows(c, set, move_of(c, move)->label - 1u, rounded, error + turn * (target_x(c->me) - enemy_x), &foreign);
        for (uint32_t k = 0u; k < c->count; ++k) {
            const int32_t left = c->answers[k].wait - own + (rounded - apart);
            if (c->answers[k].move != move || left <= 0) continue;
            c->count = 0u;
            add(c, 0u, left);
            return 1u;
        }
    }
    const int32_t rest = theirs % step, frame = rest ? theirs + step - rest : theirs;
    const float my_turn = (float)facing(c->me);
    uint32_t total = 0u;
    c->count = 0u;
    foreign = 0u;
    for (uint32_t p = set->first; p < (uint32_t)set->first + set->count; ++p) {
        const uint32_t label = c->t->parts[p].label;
        float x = label_place(c, label);
        const float now = shift_at(c, move, label, (uint32_t)theirs);
        x = x + my_turn * (shift_at(c, move, label, (uint32_t)frame) - now);
        x = x - enemy_x;
        total += take_rows(c, set, label, frame, error + turn * x, &foreign);
    }
    total += foreign;
    if (frame == theirs || !total) return total;
    c->count = 0u;
    add(c, 0u, frame - theirs);
    return 1u;
}

/* 0x4a445140. */
static uint32_t keep_possible(Decision *c)
{
    c->me->move.model.producer.owner->context.prepared.condition.keys_check = 0u;       /* 4a445178 */
    uint32_t kept = 0u;
    for (uint32_t k = 0u; k < c->count; ++k)
        if (!c->answers[k].move || possible(c, c->i, c->answers[k].move)) c->answers[kept++] = c->answers[k];
    return c->count = kept;
}

/* 0x4a446b58. */
static uint32_t safe_attack(Decision *c)
{
    c->table->off_step = c->table->enemy_frame % (int32_t)c->t->header->step != 0;
    if (!c->mind->own_move || !c->mind->enemy_move || !movement_table(c) || !keep_possible(c)) return 0u;
    uint32_t kept = 0u;
    for (uint32_t k = 0u; k < c->count; ++k)
        if (!c->answers[k].move || inside(c, c->answers[k].move)) c->answers[kept++] = c->answers[k];
    return c->count = kept;
}

/* 0x4a445720. */
static uint32_t attack_table(Decision *c)
{
    const int32_t frame = c->table->enemy_frame;
    c->count = 0u;
    c->table->off_step = frame % (int32_t)c->t->header->step != 0;
    if (c->table->off_step) return 0u;
    const float low = value_of(c, VALUE_ANSWER_MIN), high = value_of(c, VALUE_ANSWER_MAX);     /* 0x4a435de0 */
    const int32_t latest = frame + sf2_tactic_int(low + sf2_tactic_unit(random_of(c)) * (high - low));
    const Sf2TableRange *set = set_of(c, c->mind->enemy_move, TABLE_ATTACK);
    if (!set) return 0u;
    const float error = c->mind->distance_error, enemy_x = target_x(c->enemy), turn = (float)facing(c->enemy);
    for (uint32_t p = set->first; p < (uint32_t)set->first + set->count; ++p) {
        const Sf2TablePart *part = &c->t->parts[p];
        const int32_t at = column(part, (int32_t)(int16_t)frame);
        if (at < 0) continue;
        const float x = error + turn * (label_place(c, part->label) - enemy_x);
        for (uint32_t r = c->t->frames[part->frame + (uint32_t)at]; r < c->t->frames[part->frame + (uint32_t)at + 1u]; ++r) {
            const int32_t frames = frames_at(c, &c->t->rows[r], x);
            if (frames > 0 && frames <= latest) add(c, c->t->rows[r].move, move_of(c, c->t->rows[r].move)->strict);
        }
    }
    if (!c->count || !keep_possible(c)) return 0u;                              /* 0x4a445358 */
    uint32_t kept = 0u;
    for (uint32_t k = 0u; k < c->count; ++k)
        if (inside(c, c->answers[k].move)) c->answers[kept++] = c->answers[k];
    return c->count = kept;
}

static uint32_t live_interval(const Sf2FightModel *m, uint32_t type)            /* 0x4a44e79c */
{
    for (uint32_t k = 0u; m->current && k < m->animation.loop.active_count; ++k)
        if (m->current->intervals[m->storage.active[k]].type == type) return 1u;
    return 0u;
}

/* 0x4a446d18(brain, enemy, 0): where the enemy's blow does not reach. */
static uint32_t dodge_table(Decision *c)
{
    const int32_t frame = c->table->enemy_frame;
    const uint32_t blow = current(c, c->enemy), move = c->mind->own_move;
    const float enemy_x = target_x(c->enemy), error = c->mind->distance_error, turn = (float)facing(c->enemy);
    c->count = 0u;
    c->table->off_step = frame % (int32_t)c->t->header->step != 0;
    const Sf2TableRange *set = blow ? set_of(c, blow, TABLE_DODGE) : NULL;
    if (!set) return 0u;                                                        /* "null dodge table" */
    const int32_t over = move_of(c, blow)->struck - frame + 1;
    if (playing(c->me) && move && move_of(c, move)->flags & SF2_TABLE_MOVE_WAITS && move_of(c, move)->label) {
        const Sf2TablePart *part = part_called(c, set, move_of(c, move)->label - 1u);
        const int32_t at = part ? column(part, (int32_t)(int16_t)up_to_step(c, frame - c->table->own_frame)) : -1;
        if (at >= 0) {
            const float x = error + turn * (target_x(c->me) - enemy_x);
            uint32_t struck = 0u;
            for (uint32_t r = c->t->frames[part->frame + (uint32_t)at]; r < c->t->frames[part->frame + (uint32_t)at + 1u] && !struck; ++r)
                struck = c->t->rows[r].move == move && frames_at(c, &c->t->rows[r], x) > 0;
            if (!struck) {                                                      /* 4a447094: it misses anyway */
                add(c, 0u, over);
                return 1u;
            }
        }
    }
    if (c->table->off_step) return 0u;
    const Sf2TableRange *known = &c->t->ranges[c->t->header->quick_count + c->t->header->evade_count + 3u];
    uint16_t list[SF2_TACTIC_TABLE_ANSWERS];                                    /* +0xd0 */
    uint32_t n = 0u;
    if (known->count > SF2_TACTIC_TABLE_ANSWERS) { c->rc = SF2_ANIM_RANGE; return 0u; }
    for (uint32_t k = 0u; k < known->count; ++k)
        if (inside(c, c->t->lists[known->first + k])) list[n++] = c->t->lists[known->first + k];
    for (uint32_t p = set->first; p < (uint32_t)set->first + set->count; ++p) {
        const Sf2TablePart *part = &c->t->parts[p];
        const int32_t at = column(part, (int32_t)(int16_t)frame);
        if (at < 0) { n = 0u; continue; }                                       /* 4a4473c4 */
        const float x = error + turn * (label_place(c, part->label) - enemy_x);
        for (uint32_t r = c->t->frames[part->frame + (uint32_t)at]; r < c->t->frames[part->frame + (uint32_t)at + 1u]; ++r) {
            if (frames_at(c, &c->t->rows[r], x) <= 0) continue;
            for (uint32_t k = 0u; k < n; ++k)
                if (list[k] == c->t->rows[r].move) { list[k] = list[--n]; break; }
        }
    }
    if (live_interval(c->enemy, 2u) && playing(c->enemy)) {                     /* 4a4478fc: not free before the enemy */
        const int32_t free = move_of(c, blow)->free - frame;
        for (uint32_t k = 0u; k < n;) {
            const Sf2TableMove *m = move_of(c, list[k]);
            if (free <= m->free && !(m->flags & SF2_TABLE_MOVE_SAFE)) list[k] = list[--n];
            else ++k;
        }
    }
    /* 0x4a445fec, once for the choice and once more for the count. */
    Sf2MoveConditionContext *ctx = &c->me->move.model.producer.owner->context.prepared.condition;
    for (uint32_t pass = 0u; pass < 2u; ++pass) {
        if (n) {
            uint32_t kept = 0u;
            ctx->keys_check = 0u;
            for (uint32_t k = 0u; k < n; ++k)
                if (possible(c, c->i, list[k])) list[kept++] = list[k];
            n = kept;
        }
        if (pass || n) continue;
        const Sf2TableRange *walls = known - 2;                                 /* 4a4477bc: EmergencyDodges */
        uint32_t kept = 0u;
        ctx->keys_check = 0u;
        for (uint32_t k = 0u; k < walls->count; ++k)
            if (sensible(c, c->t->lists[walls->first + k])) list[kept++] = c->t->lists[walls->first + k];
        n = kept;
    }
    for (uint32_t k = 0u; k < n; ++k) add(c, list[k], over);
    return c->count;
}

/* ------------------------------------------------------------ 0x4a447ac0 */

static uint32_t move_number(const Decision *c, const Sf2FightModel *m) { return current(c, m); }

/* 0x4a4428c4 of 0x4a442960 and 0x4a447ac0: kind 0 asks MissileAnimations, kind 1 MagicAnimations. */
static uint32_t flies(const Decision *c, const Sf2FightModel *child, uint32_t kind)
{
    const uint32_t move = move_number(c, child);
    return move && (move_of(c, move)->flags & (kind ? SF2_TABLE_MOVE_MAGIC : SF2_TABLE_MOVE_MISSILE)) != 0u;
}

/* 0x4a442960: something of the enemy flies towards this fighter or is nearer than 100. */
static uint32_t threatened(const Decision *c, uint32_t kind)
{
    const Sf2FightModel *child;
    if (!c->fight->children) return 0u;
    for (uint32_t k = 0u; (child = sf2_fight_child_of(c->fight->children, c->e, k)) != NULL; ++k) {
        if (!child->animation.origin_move || !flies(c, child, kind)) continue;
        const float me = pivot_x(c, c->i), it = child->runtime->nodes[0].position.x;        /* the first of +0x1c */
        const float apart = it - me;
        if ((me - it < 0.0f ? 1 : -1) * facing(child) < 0 || (apart < 0.0f ? -apart : apart) < 100.0f) return 1u;
    }
    return 0u;
}

/* 0x4a444010: those of a whose Move b has too, once for every time it has it. */
static uint32_t common(Decision *c, const Answer *a, uint32_t a_count, const Answer *b, uint32_t b_count, Answer *out)
{
    uint32_t n = 0u;
    for (uint32_t i = 0u; i < a_count; ++i)
        for (uint32_t k = 0u; k < b_count; ++k) {
            if (a[i].move != b[k].move) continue;
            if (n == SF2_TACTIC_TABLE_ANSWERS) { c->rc = SF2_ANIM_RANGE; return n; }
            out[n++] = a[i];
        }
    return n;
}

/* The body of the loop: the dodges the table of this missile leaves, in c->answers. */
static void dodge_missile(Decision *c, const Sf2FightModel *child, uint32_t blow)
{
    const Sf2TableRange *set = blow ? set_of(c, blow, TABLE_DODGE) : NULL;
    const int32_t frame = (int32_t)player_of(child)->update_count;              /* 0x4a44ee9c: since it was born */
    const float origin = child->animation.origin_x, error = c->mind->distance_error, turn = (float)facing(child);
    c->count = 0u;
    c->table->off_step = 0u;
    if (!set) return;                                                           /* "null dodge table" */
    const int32_t over = move_of(c, blow)->struck - c->table->enemy_frame + 1;  /* the frame of the enemy, not of the missile */
    const uint32_t move = c->mind->own_move;
    if (playing(c->me) && move && move_of(c, move)->flags & SF2_TABLE_MOVE_WAITS_MISSILE && move_of(c, move)->label) {
        const Sf2TablePart *part = part_called(c, set, move_of(c, move)->label - 1u);
        const int32_t at = part ? column(part, (int32_t)(int16_t)up_to_step(c, frame - c->table->own_frame)) : -1;
        if (at >= 0) {
            const float x = error + turn * (target_x(c->me) - origin);
            uint32_t struck = 0u;
            for (uint32_t r = c->t->frames[part->frame + (uint32_t)at]; r < c->t->frames[part->frame + (uint32_t)at + 1u] && !struck; ++r)
                struck = c->t->rows[r].move == move && frames_at(c, &c->t->rows[r], x) > 0;
            if (!struck) {
                add(c, 0u, over);
                return;
            }
        }
    }
    const Sf2TableRange *known = &c->t->ranges[c->t->header->quick_count + c->t->header->evade_count + 4u];
    uint16_t list[SF2_TACTIC_TABLE_ANSWERS];                                    /* +0xd0 */
    uint32_t n = 0u;
    if (known->count > SF2_TACTIC_TABLE_ANSWERS) { c->rc = SF2_ANIM_RANGE; return; }
    for (uint32_t k = 0u; k < known->count; ++k)
        if (inside(c, c->t->lists[known->first + k])) list[n++] = c->t->lists[known->first + k];
    for (uint32_t p = set->first; p < (uint32_t)set->first + set->count; ++p) {
        const Sf2TablePart *part = &c->t->parts[p];
        if (frame < 0) { n = 0u; continue; }
        if (!part->frame_count) continue;
        /* 4a448148: the frame itself is the column; behind the last one the original prints and takes the first. */
        const uint32_t at = (uint32_t)frame < part->frame_count ? (uint32_t)frame : 0u;
        const float x = error + turn * (label_place(c, part->label) - origin);
        for (uint32_t r = c->t->frames[part->frame + at]; r < c->t->frames[part->frame + at + 1u]; ++r) {
            if (frames_at(c, &c->t->rows[r], x) <= 0) continue;
            for (uint32_t k = 0u; k < n; ++k)
                if (list[k] == c->t->rows[r].move) { list[k] = list[--n]; break; }
        }
    }
    if (live_interval(child, 2u) && playing(child)) {                           /* 4a448404 */
        const int32_t free = move_of(c, blow)->free - c->table->enemy_frame;
        for (uint32_t k = 0u; k < n;) {
            const Sf2TableMove *m = move_of(c, list[k]);
            if (free <= m->free && !(m->flags & SF2_TABLE_MOVE_SAFE)) list[k] = list[--n];
            else ++k;
        }
    }
    Sf2MoveConditionContext *ctx = &c->me->move.model.producer.owner->context.prepared.condition;
    for (uint32_t pass = 0u; pass < 2u && n; ++pass) {                          /* 0x4a445fec, twice; no EmergencyDodges here */
        uint32_t kept = 0u;
        ctx->keys_check = 0u;
        for (uint32_t k = 0u; k < n; ++k)
            if (possible(c, c->i, list[k])) list[kept++] = list[k];
        n = kept;
    }
    for (uint32_t k = 0u; k < n; ++k) add(c, list[k], over);
}

/* 0x4a447ac0: what helps against every missile at once, as far as there is such an answer. */
static uint32_t dodge_missiles(Decision *c, uint32_t kind)
{
    Answer before[SF2_TACTIC_TABLE_ANSWERS], all[SF2_TACTIC_TABLE_ANSWERS], merged[SF2_TACTIC_TABLE_ANSWERS];
    const uint32_t before_count = c->count;
    uint32_t all_count = 0u;
    const Sf2FightModel *child;
    memcpy(before, c->answers, before_count * sizeof(*before));
    for (uint32_t k = 0u; (child = sf2_fight_child_of(c->fight->children, c->e, k)) != NULL && c->rc == SF2_ANIM_OK; ++k) {
        if (!flies(c, child, kind)) continue;
        dodge_missile(c, child, child->animation.origin_move);                  /* 0x4a44efe0: +0x24, the first Move of the missile */
        if (!all_count) {
            memcpy(all, c->answers, c->count * sizeof(*all));
            all_count = c->count;
        } else {
            all_count = common(c, all, all_count, c->answers, c->count, merged);
            memcpy(all, merged, all_count * sizeof(*all));
        }
    }
    if (before_count) {
        c->count = common(c, before, before_count, all, all_count, c->answers);
    } else {
        memcpy(c->answers, all, all_count * sizeof(*all));
        c->count = all_count;
    }
    return all_count;
}

/* ------------------------------------------------------------ 0x4a4488a4 */

/* 0x4a4951a8(model, 0) and the state that goes with it. */
static uint32_t leave_to_chance(Decision *c, int32_t how)
{
    Sf2MoveEventPayload payload = {0};
    payload.first = &c->me->move.model;
    const Sf2AnimResult rc = sf2_move_manager_post(c->fight->manager, 2u, &payload, 1u);
    if (c->rc == SF2_ANIM_OK) c->rc = rc;
    ++c->ai->decisions;
    c->table->decision = DECIDED_CHANCE;
    c->table->wait = LONG_WAIT;
    c->table->chance = 1u;
    c->table->left_to_chance = how;
    return 0u;
}

static uint32_t decided(Decision *c, int32_t how, uint32_t count)
{
    if (count) c->table->decision = how;
    return count;
}

/* 0x4a441d7c: the enemy's Move is free. */
static uint32_t enemy_free(const Decision *c)
{
    const uint32_t move = playing(c->enemy) ? current(c, c->enemy) : 0u;
    return !move || move_of(c, move)->free_frame < source_frame(c->enemy);
}

/* 0x4a441dcc: its last Attack is over. */
static uint32_t enemy_struck(const Decision *c)
{
    const uint32_t move = playing(c->enemy) ? current(c, c->enemy) : 0u;
    return !move || move_of(c, move)->struck_frame < source_frame(c->enemy);
}

/* 0x4a46c100(move, "Uninterrupt", frame). */
static uint32_t uninterrupted(const Decision *c, uint32_t move, int32_t frame)
{
    const Sf2TableMove *m = move_of(c, move);
    const int32_t at = m->first_frame - 1 + (frame - 1) / ((int32_t)m->mid_frames + 1);
    for (uint32_t k = m->span; k < (uint32_t)m->span + m->span_count; ++k)
        if (c->t->spans[k].first <= at && at <= c->t->spans[k].last) return 1u;
    return 0u;
}

static void add_strict(Decision *c, const Sf2TableRange *range)
{
    for (uint32_t k = range->first; k < (uint32_t)range->first + range->count; ++k)
        add(c, c->t->lists[k], move_of(c, c->t->lists[k])->strict);
}

/* Before the enemy can be answered, and behind its Move. */
static uint32_t choose_open(Decision *c)
{
    const Sf2TacticTablesHeader *h = c->t->header;
    const Sf2TableRange *ranges = c->t->ranges, *others = ranges + h->quick_count + h->evade_count;
    uint32_t found = 0u;
    for (uint32_t q = 0u; q < h->quick_count; ++q) {
        if (!c->table->quick[q]) continue;
        for (uint32_t k = ranges[q].first; k < (uint32_t)ranges[q].first + ranges[q].count; ++k)
            if (possible(c, c->i, c->t->lists[k])) {
                add(c, c->t->lists[k], move_of(c, c->t->lists[k])->strict);
                found = 1u;
            }
    }
    if (found) c->table->decision = DECIDED_QUICK;
    c->table->evading = 0u;
    for (uint32_t q = 0u; q < h->evade_count && !c->table->evading; ++q) {
        const Sf2TableRange *range = &ranges[h->quick_count + q];
        if (!c->table->evade[q]) continue;
        for (uint32_t k = range->first; k < (uint32_t)range->first + range->count && !c->table->evading; ++k)
            c->table->evading = possible(c, c->e, c->t->lists[k]) != 0u;        /* what the enemy could do */
    }
    c->rc = c->rc == SF2_ANIM_OK ? sf2_fight_ai_look(c->ai, c->fight, c->enemies, c->hits, c->i, 1u, &c->state) : c->rc;
    const uint32_t row = c->mind->own_move ? move_of(c, c->mind->own_move)->wait : h->wait_of_none;     /* 0x4a4358f8 */
    const float expected = row ? value_of(c, VALUE_ROWS + row - 1u) : 1.0f;
    const float still = expected < 1.0f ? 0.0f : 1.0f - 1.0f / expected;
    if (sf2_tactic_unit(random_of(c)) > still) c->table->answering = 1u;
    else if (!c->table->answering && !c->table->evading) return c->count;
    if (c->table->attack) {
        const uint32_t attacks = decided(c, DECIDED_ATTACK, attack_table(c));
        if (c->table->off_step && !c->table->evading) return c->count;
        if (attacks) return attacks;
    }
    if (c->table->evading) {
        c->count = 0u;
        add_strict(c, &others[2]);
        if (c->count) return decided(c, DECIDED_EVADE, c->count);
    } else if (c->table->cautious) {
        c->count = 0u;
        add_strict(c, &others[0]);
        if (c->count) return decided(c, DECIDED_CAUTIOUS, c->count);
    }
    return leave_to_chance(c, 3);
}

/* Behind the enemy's last Attack, inside its Uninterrupt. */
static uint32_t choose_punish(Decision *c)
{
    const Sf2TableRange *steps = &c->t->ranges[c->t->header->quick_count + c->t->header->evade_count];
    if (c->table->safe) {
        if (decided(c, DECIDED_MOVEMENT, safe_attack(c)) || c->table->off_step) return c->count;
    }
    if (c->table->attack) {
        if (decided(c, DECIDED_ATTACK, attack_table(c)) || c->table->off_step) return c->count;
    }
    if (!c->table->cautious) return leave_to_chance(c, 2);
    const uint32_t move = playing(c->enemy) ? current(c, c->enemy) : 0u;
    const int32_t left = move ? move_of(c, move)->free - c->table->enemy_frame + 1 : 0;
    c->count = 0u;
    for (uint32_t k = steps->first; k < (uint32_t)steps->first + steps->count; ++k) {
        const Sf2TableMove *m = move_of(c, c->t->lists[k]);
        const int32_t most = left <= m->extended ? left : m->extended;
        add(c, c->t->lists[k], m->strict >= most ? m->strict : most);
    }
    return decided(c, DECIDED_CAUTIOUS, c->count);
}

static uint32_t choose(Decision *c)
{
    const uint32_t theirs = c->enemy->animation.pivot_node, mine = c->me->animation.pivot_node;
    float ahead = 0.0f;
    c->count = 0u;
    if (playing(c->enemy) && playing(c->me) && theirs != SF2_MODEL_ANIM_NONE && mine != SF2_MODEL_ANIM_NONE)
        ahead = c->enemy->runtime->nodes[theirs].position.x - c->me->runtime->nodes[mine].position.x < 0.0f ? -1.0f : 1.0f;
    if ((float)facing(c->enemy) * ahead > 0.0f) return leave_to_chance(c, 3);   /* it looks the other way */
    uint32_t flown = 0u;
    for (uint32_t kind = 0u; kind < 2u; ++kind) {                               /* missiles, then magic */
        if (!(kind ? c->table->magic : c->table->missile) || !threatened(c, kind)) continue;
        (void)dodge_missiles(c, kind);
        c->table->decision = DECIDED_DODGE;
        flown = 1u;
    }
    if (flown || c->rc != SF2_ANIM_OK) return c->count;
    if ((int32_t)(playing(c->enemy) ? player_of(c->enemy)->ticks : 0u) <= c->mind->response || enemy_free(c)) return choose_open(c);
    if (!c->mind->enemy_move) { c->rc = SF2_ANIM_UNSUPPORTED; return 0u; }
    if (!uninterrupted(c, c->mind->enemy_move, c->table->enemy_frame)) return 0u;
    if (enemy_struck(c)) return choose_punish(c);
    uint32_t found = 0u;
    switch (c->table->defense) {
    case DEFEND_COUNTER:
        found = decided(c, DECIDED_MOVEMENT, safe_attack(c));
        return found ? found : decided(c, DECIDED_DODGE, dodge_table(c));
    case DEFEND_DODGE:
        return decided(c, DECIDED_DODGE, dodge_table(c));
    case DEFEND_BLOCK:
        c->table->decision = DECIDED_BLOCK;
        return 0u;
    default:
        return leave_to_chance(c, 1);
    }
}

/* ------------------------------------------------------------ 0x4a449898 */

/* 4a449c64: how long a decision left to chance lasts, now that its Move plays. */
static void measure_wait(Decision *c)
{
    Sf2TableMind *d = c->table;
    const uint32_t mine = playing(c->me) ? current(c, c->me) : 0u, theirs = playing(c->enemy) ? current(c, c->enemy) : 0u;
    d->chance = 0u;
    if (!mine || !theirs) return;
    const Sf2TableMove *m = move_of(c, mine);
    int32_t until;
    switch (d->left_to_chance) {
    case 1: until = move_of(c, theirs)->struck; break;
    case 2: until = move_of(c, theirs)->free; break;
    case 3: d->wait = m->strict - 1; return;
    default: return;
    }
    until = until - d->enemy_frame + 1;
    if (until > m->extended) until = m->extended;
    if (until <= m->strict) until = m->strict;
    d->wait = until - 1;
}

/* 0x4a441c88. */
static uint32_t may_decide(const Decision *c)
{
    const Sf2TacticTablesHeader *h = c->t->header;
    const Sf2FightModel *m = c->me;
    for (uint32_t n = 0u; n < h->interval_count; ++n)
        for (uint32_t k = 0u; m->current && k < m->animation.loop.active_count; ++k)
            if (same_text(&m->current->intervals[m->storage.active[k]].name, text_at(c->t, SF2_TACTIC_TABLE_LABELS + n))) return 0u;
    return playing(m) && c->mind->own_move && !(move_of(c, c->mind->own_move)->flags & SF2_TABLE_MOVE_NO_DECISION);
}

/* 0x4a4427f4. */
static uint32_t choose_defense(Decision *c)
{
    const float u = sf2_tactic_unit(random_of(c));
    const float counter = value_of(c, VALUE_COUNTER), dodge = value_of(c, VALUE_DODGE), block = value_of(c, VALUE_BLOCK);
    if (u < counter) return DEFEND_COUNTER;
    const float both = counter + dodge;
    if (u < both) return DEFEND_DODGE;
    return u < block + both ? DEFEND_BLOCK : DEFEND_NOT;
}

static uint32_t decide(Decision *c)
{
    const Sf2TacticTablesHeader *h = c->t->header;
    Sf2TableMind *d = c->table;
    Sf2FightMind *mind = c->mind;
    d->enemy_frame = d->own_frame = -1;
    if (playing(c->enemy)) {
        const int32_t frame = (int32_t)player_of(c->enemy)->ticks + c->enemy->animation.frame_offset;
        d->enemy_frame = frame + sf2_tactic_int(sf2_tactic_between(mind->tactic->frame_error, &c->state, random_of(c)));
    }
    if (playing(c->me)) d->own_frame = (int32_t)player_of(c->me)->ticks + c->me->animation.frame_offset;
    if (d->chance) measure_wait(c);
    d->left_to_chance = 0;
    if (d->wait > 1) {
        --d->wait;
        return 0u;
    }
    const uint32_t theirs = current(c, c->enemy);
    if (theirs && move_of(c, theirs)->flags & SF2_TABLE_MOVE_RANDOMIZES) {
        c->rc = sf2_fight_ai_draw(c->ai, c->fight, c->enemies, c->hits, c->i);
        if (c->rc != SF2_ANIM_OK) return 0u;
    }
    for (uint32_t k = 0u; k < h->quick_count; ++k) d->quick_chance[k] = sf2_tactic_unit(random_of(c));
    for (uint32_t k = 0u; k < h->evade_count; ++k) d->evade_chance[k] = sf2_tactic_unit(random_of(c));
    if (!may_decide(c)) return 0u;
    d->defense = choose_defense(c);
    d->safe = (uint8_t)exceeds(c, VALUE_SAFE, mind->chances[1]);
    d->attack = (uint8_t)exceeds(c, VALUE_TABLE, mind->chances[2]);
    const uint32_t rows = VALUE_ROWS + h->wait_count;
    for (uint32_t k = 0u; k < h->quick_count; ++k) d->quick[k] = (uint8_t)exceeds(c, rows + k, d->quick_chance[k]);
    for (uint32_t k = 0u; k < h->evade_count; ++k) d->evade[k] = (uint8_t)exceeds(c, rows + h->quick_count + k, d->evade_chance[k]);
    d->cautious = (uint8_t)exceeds(c, VALUE_CAUTIOUS, mind->chances[3]);
    d->missile = (uint8_t)exceeds(c, VALUE_MISSILE, mind->chances[4]);
    d->magic = (uint8_t)exceeds(c, VALUE_MAGIC, mind->chances[5]);
    if (c->rc != SF2_ANIM_OK) return 0u;
    const uint32_t found = choose(c);
    if (c->rc != SF2_ANIM_OK || (!found && !d->chance)) return 0u;
    d->answering = 0u;
    if (!found) return 0u;
    (void)keep_possible(c);
    uint8_t weights[SF2_TACTIC_TABLE_ANSWERS];                                  /* 0x4a443e40, 0x4a442298 */
    for (uint32_t k = 0u; k < c->count; ++k) weights[k] = mind->rows[(c->answers[k].move ? c->answers[k].move : mind->own_move) - 1u];
    if (c->rc == SF2_ANIM_OK) c->rc = sf2_fight_ai_look(c->ai, c->fight, c->enemies, c->hits, c->i, 1u, &mind->seen);
    uint32_t picked;
    if (c->rc != SF2_ANIM_OK) return 0u;
    pick_weighed(c, &mind->seen, weights, &picked);
    if (c->rc != SF2_ANIM_OK || picked == SF2_MOVE_SELECT_NONE) return 0u;
    d->wait = c->answers[picked].wait;
    return c->answers[picked].move;
}

/* 4a495248: the direct keys of the Move are pressed at once. */
static Sf2AnimResult press(Decision *c, uint32_t move)
{
    const Sf2MoveInnerInfo *inner = &c->fight->moves[move - 1u].update->inner;
    const Sf2MoveCondition *found;
    Sf2AnimResult rc = sf2_move_keys_find(inner->conditions, inner->condition_count, &found);
    if (rc != SF2_ANIM_OK) return rc;
    if (!found || !found->keys) return SF2_ANIM_UNSUPPORTED;
    const Sf2KeyInfo *keys = &found->keys->direct;
    Sf2InputHistory *input = c->me->move.model.producer.owner->model.input;
    if (keys->tap.count > SF2_INPUT_BUTTONS || keys->hold.count > SF2_INPUT_BUTTONS || keys->release.count > SF2_INPUT_BUTTONS) return SF2_ANIM_RANGE;
    c->me->animation.priority_move = move;                                      /* 4a49538c */
    Sf2InputFrame *frame = &input->published;
    for (uint32_t k = 0u; k < 2u; ++k, frame = &input->current) {               /* 0x4a48d644 */
        for (uint32_t n = 0u; n < keys->tap.count; ++n) frame->tap[n] = keys->tap.values[n];
        for (uint32_t n = 0u; n < keys->hold.count; ++n) frame->hold[n] = keys->hold.values[n];
        for (uint32_t n = 0u; n < keys->release.count; ++n) frame->release[n] = keys->release.values[n];
        frame->tap_count = keys->tap.count;
        frame->hold_count = keys->hold.count;
        frame->release_count = keys->release.count;
        frame->disjoint = keys->disjoint;
        for (uint32_t n = 0u; n < 6u; ++n) frame->opaque[n] = c->t->header->opaque[n];
        frame->orientation = 1u;
    }
    Sf2MoveEventPayload payload = {0};
    payload.first = &c->me->move.model;
    return sf2_move_manager_observe(c->fight->manager, &c->me->move.model, 10u, &payload, NULL);
}

Sf2AnimResult sf2_fight_table_think(Sf2FightAi *ai, const Sf2Fight *fight, const Sf2FightEnemies *enemies,
    const Sf2FightHits *hits, uint32_t i)
{
    if (!ai || !fight || !enemies || !hits || i >= fight->model_count || !ai->minds[i].table || !ai->minds[i].table->tables) return SF2_ANIM_ARGUMENT;
    Decision c;
    c.ai = ai;
    c.fight = fight;
    c.enemies = enemies;
    c.hits = hits;
    c.i = i;
    c.me = fight->models[i];
    c.enemy = (Sf2FightModel *)(void *)enemy_producer(c.me);
    c.mind = &ai->minds[i];
    c.table = c.mind->table;
    c.t = c.table->tables;
    c.count = 0u;
    if (!c.enemy) return SF2_ANIM_UNSUPPORTED;
    for (c.e = 0u; c.e < fight->model_count && fight->models[c.e] != c.enemy; ++c.e) { }
    if (c.e == fight->model_count || !ai->minds[c.e].table) return SF2_ANIM_ARGUMENT;
    c.rc = sf2_fight_ai_look(ai, fight, enemies, hits, i, 1u, &c.state);
    if (c.rc != SF2_ANIM_OK) return c.rc;
    const uint32_t move = decide(&c);
    if (c.rc != SF2_ANIM_OK) return c.rc;
    Sf2AnimResult rc = sf2_input_history_reset(c.me->move.model.producer.owner->model.input);  /* 4a495398, 4a49546c */
    if (rc != SF2_ANIM_OK || !move) return rc;
    ++c.table->answers;
    return press(&c, move);
}

_Static_assert(sizeof(Sf2TacticTablesHeader) == 128, "TacticTablesHeader layout");
_Static_assert(sizeof(Sf2TableMove) == 44, "TableMove layout");
_Static_assert(sizeof(Sf2TablePart) == 12, "TablePart layout");
_Static_assert(sizeof(Sf2TableRow) == 8, "TableRow layout");
_Static_assert(sizeof(Sf2TablePair) == 4, "TablePair layout");
_Static_assert(sizeof(Sf2TableValue) == 64, "TableValue layout");
_Static_assert(sizeof(Sf2TableFactor) == 16, "TableFactor layout");
