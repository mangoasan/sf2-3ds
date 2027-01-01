#include "sf2/fight_hit.h"
#include "sf2/fight_child.h"
#include "sf2/fight_perks.h"
#include "sf2/fight_triggers.h"
#include "sf2/pow2.h"
#include "sf2/random.h"

#include <math.h>
#include <string.h>

/* SF2 1.9.38 0x4a499d68 / 0x4a499740 / 0x4a40fab0 and their formulas.
 * Freestanding, deterministic, zero heap allocation. Products and sums are
 * rounded separately, in the original order. */

typedef Sf2FightHits Hits;

static const Sf2ItemText NOTHING = {"", 0u};

static int same(const char *a, size_t na, const char *b, size_t nb)
{
    return na == nb && (!na || !memcmp(a, b, na));
}

static int is_word(Sf2ItemText text, const char *word)
{
    return same(text.data, text.length, word, strlen(word));
}

/* 0x4a251f5c: 1 and the value of an attribute of the fighter. */
static int attribute(const Sf2PerkRatingModel *info, Sf2ItemText name, int32_t *value)
{
    for (size_t i = 0u; i < info->attribute_count; ++i) {
        if (!same(info->attributes[i].name.data, info->attributes[i].name.length, name.data, name.length)) continue;
        *value = info->attributes[i].value;
        return 1;
    }
    return 0;
}

static float from_bits(uint32_t bits)
{
    float value;
    memcpy(&value, &bits, 4u);
    return value;
}

void sf2_fight_set_health(Sf2MoveContextModel *c, float value)
{
    uint32_t word, bits;
    memcpy(&word, &value, 4u);
    word ^= c->health_key;
    float number;
    memcpy(&number, &word, 4u);
    int32_t whole = number != number ? 0 : number >= 2147483648.0f ? INT32_MAX :
        number <= -2147483648.0f ? INT32_MIN : (int32_t)number;
    int32_t shifted = whole / 16;
    if (whole < 0 && whole % 16) --shifted;
    number = (float)shifted;
    memcpy(&bits, &number, 4u);
    c->health_words[0] = word;
    c->health_words[1] = (bits >> 24) | ((bits >> 8) & 0xff00u) | ((bits << 8) & 0xff0000u) | (bits << 24);
}

/* ------------------------------------------------------------ combo */

static uint32_t combo_shown(Sf2HitCombo *c, uint32_t hits, const Sf2FightHitSettings *s)
{
    return (int32_t)hits >= (int32_t)s->combo_hits && c ? 1u : 0u;
}

uint32_t sf2_hit_combo_tick(Sf2HitCombo *c, const Sf2FightHitSettings *s)
{
    if (!c || !s || !c->active) return 0u;
    ++c->time;
    if ((int32_t)c->time <= (int32_t)s->combo_time) return 0u;
    const uint32_t shown = c->shown;
    c->active = c->time = c->hits = c->shown = 0u;
    c->last = shown;
    return combo_shown(c, shown, s);
}

uint32_t sf2_hit_combo_add(Sf2HitCombo *c, const Sf2FightHitSettings *s)
{
    if (!c || !s) return 0u;
    c->active = 1u;
    c->time = 0u;
    ++c->hits;
    if (!combo_shown(c, c->hits, s)) return 0u;
    c->shown = c->last = c->hits;
    return 1u;
}

/* ------------------------------------------------------------ formulas */

/* 0x4a498234 and 0x4a4982ec: 2^(base * points), 1 when it does not apply. */
static float factor_of(const Sf2PerkRatingModel *info, const Sf2FightCoefficient *c, uint32_t applies)
{
    if (!applies) return 1.0f;
    int32_t points = 0;
    (void)attribute(info, c->attribute, &points);
    return sf2_pow2f(c->base * (float)points);
}

Sf2AnimResult sf2_hit_damage(const Hits *hits, const Sf2FightHitModel *attacker, const Sf2FightHitModel *target,
    const Sf2Attacks *attacks, const Sf2Attack *attack, Sf2ItemText defense, uint32_t block, uint32_t critical, float *damage)
{
    if (!hits || !hits->settings || !hits->rating || !attacker || !target || !attacks || !attack || !damage ||
        !attacker->info || !target->info)
        return SF2_ANIM_ARGUMENT;
    Sf2PerkRatingAttrShift shifts[4];
    if (attack->damage_factors.count > 4u) return SF2_ANIM_UNSUPPORTED;
    for (uint32_t i = 0u; i < attack->damage_factors.count; ++i) {
        Sf2AttackFactor f;
        const char *text;
        size_t length;
        if (sf2_attack_factor_at(attacks, attack->damage_factors.first + i, &f) != SF2_ANIM_OK ||
            sf2_attack_text(attacks, f.name, &text, &length) != SF2_ANIM_OK) return SF2_ANIM_FORMAT;
        if (is_word((Sf2ItemText){text, length}, "RaidChargeDamage")) return SF2_ANIM_UNSUPPORTED;   /* 4a498570 */
        shifts[i].name = (Sf2ItemText){text, length};
        memcpy(&shifts[i].shift_bits, &f.shift, 4u);
    }
    const Sf2FightHitSettings *s = hits->settings;
    int32_t points = 0;                                     /* 4a498614 */
    (void)attribute(attacker->info, s->damage_factor.attribute, &points);
    if (points > s->damage_factor_max) points = s->damage_factor_max;
    const float general = sf2_pow2f((float)points * s->damage_factor.base);
    const float guarded = factor_of(target->info, &s->block_damage, block);
    const float stronger = factor_of(attacker->info, &s->critical_damage, critical);

    const Sf2PerkRatingEnv env = {hits->eclipse, hits->raid};
    Sf2PerkRatingAlignOutput align;                         /* 0x4a6b7258 */
    Sf2AnimResult rc = sf2_perk_rating_attr_diff(attacker->info->is_player, attacker->info, target->info, shifts,
                                                 attack->damage_factors.count, defense, hits->rating, &env, &align);
    if (rc != SF2_ANIM_OK) return rc;
    const float rating = sf2_pow2f(from_bits(align.diff_bits) / from_bits(hits->rating->damage_doubling_range_bits));

    float value = attack->damage_value + attacker->extra_damage;
    value = rating * value;
    value = guarded * value;
    value = stronger * value;
    value = general * value;
    if (value < 0.0f) value = 0.0f;
    /* 0x4a470610: the Player / Enemy factor of the Attack, 1 in every pack (tools/sf2_fight_hits.py refuses others). A rule of the
     * battle makes it 0 (SF2_FIGHT_MOVE_VAIN): the callers know the Move. */
    value = value * attacker->damage_scale;
    value = value * attacker->rating_scale;
    *damage = value;
    return SF2_ANIM_OK;
}

/* 0x4a20ee98 without its factor: two steps of the generator. */
static float unit(uint32_t *state)
{
    const float scale = (float)0x80000000u;
    float a = (float)sf2_random_next(state);
    a = a / scale;
    float b = (float)sf2_random_next(state);
    b = b / scale;
    b = b / scale;
    return a + b;
}

/* 0x4a6b0480: the base alone when the fighter has no such attribute. */
static float chance_of(const Sf2PerkRatingModel *info, const Sf2FightCoefficient *c)
{
    int32_t points = 0;
    if (!attribute(info, c->attribute, &points) || !c->attribute.length) return c->base;
    return (float)points * c->base;
}

/* 0x4a498000 on the record of t. */
static uint32_t shock(const Hits *hits, const Sf2FightHitModel *a, const Sf2FightHitModel *t, Sf2FightModel *tm,
                      uint32_t *random)
{
    if (t->shocked) return 0u;
    const Sf2FightHitSettings *s = hits->settings;
    const float share = t->record.damage / a->rating_scale;
    float stored = t->invulnerable ? 0.0f : share;
    stored = stored + from_bits(tm->state.prelude.fade_bits);   /* +0x670 */
    memcpy(&tm->state.prelude.fade_bits, &stored, 4u);
    uint32_t stunned = !tm->runtime->shock_mode && stored > s->shock_threshold;
    int32_t critical = 0, head = 0;
    (void)attribute(a->info, s->shock_critical.attribute, &critical);
    (void)attribute(a->info, s->shock_head.attribute, &head);
    *random = hits->clock(hits->context);                   /* 4a4980e8: 0x4a20f120 */
    if (t->record.critical) {
        float limit = (float)critical * s->shock_critical.base;
        limit = limit * share;
        if (limit > unit(random)) stunned = 1u;
    }
    if (t->record.head && !t->record.block) {
        float limit = (float)head * s->shock_head.base;
        limit = limit * share;
        if (limit > unit(random)) stunned = 1u;
    }
    return stunned;
}

/* 0x4a497298 -> 0x4a6d541c, then 0x4a6d54b8. */
void sf2_fight_change_health(Sf2FightHitModel *h, Sf2FightModel *m, float by)
{
    Sf2MoveContextModel *c = &m->move.model.producer.owner->model;
    float value = h->health + by;
    if (value < 0.0f) value = 0.0f;
    else if (value > c->max_health) value = c->max_health;
    h->health = value;
    sf2_fight_set_health(c, value);
    if (h->health <= 0.0f) h->dead = 1u;
}

/* 0x4a6b0a50 / 0x4a6b0b48. */
static float recharge(const Sf2PerkRatingSettings *s, const Sf2PerkRatingModel *info, const char *name)
{
    for (size_t i = 0u; i < s->magic_entry_count; ++i) {
        const Sf2PerkRatingMagicEntry *e = &s->magic_entries[i];
        if (!is_word(e->name, name)) continue;
        int32_t points = 0;
        const float base = from_bits(e->base_bits);
        return attribute(info, e->attribute, &points) ? (float)points * base : base;
    }
    return 0.0f;
}

void sf2_fight_start_charge(const Sf2FightHits *hits, Sf2FightHitModel *h, Sf2FightModel *m)
{
    const float first = recharge(hits->rating, h->info, "InitialCharge");
    const uint32_t whole = !(first < 1.0f);
    m->move.model.producer.owner->model.bullets[0] = whole ? 1 : 0;
    h->magic = whole || first < 0.0f ? 0.0f : first;
}

/* 0x4a4983a4 and 0x4a496e1c: the charge of me after a hit of base between
 * hurt and striker. */
static void charge(const Hits *hits, Sf2FightHitModel *me, Sf2FightModel *mm, const Sf2FightHitModel *hurt,
                   const Sf2FightHitModel *striker, float base, uint32_t dealt)
{
    int32_t *count = &mm->move.model.producer.owner->model.bullets[0];
    if (*count) return;
    const Sf2FightHitSettings *s = hits->settings;
    const float value = recharge(hits->rating, me->info, dealt ? "DamageRecharge" : "PainRecharge");
    const float guarded = factor_of(hurt->info, &s->block_damage, hurt->record.block);
    const float stronger = factor_of(striker->info, &s->critical_damage, hurt->record.critical);
    float part = guarded * (float)pow(2.0, (double)value);
    part = part * stronger;
    part = part * base;
    float sum = me->magic + part;
    if (sum > 1.0f) sum = 1.0f;
    else if (sum < 0.0f) sum = 0.0f;
    me->magic = sum;
    if (!(me->magic < 1.0f)) {
        me->magic = 0.0f;
        *count = 1;
    }
}

/* ------------------------------------------------------------ the hit */

/* 0x4a494bc0. */
static int32_t source_frame(const Sf2FightModel *m)
{
    if (m->state.gates.physics_active) return (int32_t)m->state.members.visual_word_34;
    if (!m->current) return -1;
    const Sf2AnimPlayer *p = &m->animation.loop.player;
    return (int32_t)(p->first_frame + (p->working_index < 3u ? 0u : p->working_index - 2u));
}

static uint32_t live(const Sf2FightModel *m, uint32_t type)
{
    for (uint32_t i = 0u; m->current && i < m->animation.loop.active_count; ++i)
        if (m->current->intervals[m->storage.active[i]].type == type) return 1u;
    return 0u;
}

/* 0x4a44e518 as it walks: the element that moves into the place of a removed
 * one is skipped, and the old end of the vector is read again. */
static void drop_intervals(Sf2FightModel *m, uint32_t type)
{
    uint32_t *list = m->storage.active, at = 0u;
    const uint32_t end = m->current ? m->animation.loop.active_count : 0u;
    for (uint32_t i = 0u; i < end; ++i) {
        if (m->current->intervals[list[i]].type != type) {
            ++at;
            continue;
        }
        const uint32_t count = m->animation.loop.active_count;
        for (uint32_t k = at; k + 1u < count; ++k) list[k] = list[k + 1u];
        m->animation.loop.active_count = count - 1u;
    }
}

static Sf2AnimResult edge_text(const Sf2ModelRuntime *r, uint32_t edge, uint32_t defense, Sf2ItemText *out)
{
    *out = NOTHING;
    if (!edge) return SF2_ANIM_OK;
    if (edge > r->edge_count || !r->asset) return SF2_ANIM_RANGE;
    const Sf2SceneEdge *e = &r->edges[edge - 1u];
    const Sf2SceneText at = defense ? e->defense : e->body_part;
    if (sf2_model_scene_text(r->asset, at, &out->data, &out->length) != SF2_SCENE_OK) return SF2_ANIM_FORMAT;
    return SF2_ANIM_OK;
}

static Sf2AnimResult attack_text(const Sf2Attacks *attacks, Sf2SceneText at, Sf2ItemText *out)
{
    return sf2_attack_text(attacks, at, &out->data, &out->length);
}

/* 0x4a4708b0: the Hit window of the attacker's frame, "" without one. */
static Sf2AnimResult hit_name(const Sf2Attacks *attacks, const Sf2Attack *attack, int32_t frame, Sf2ItemText *out)
{
    uint32_t index;
    *out = NOTHING;
    Sf2AnimResult rc = sf2_attack_select_hit(attacks, attack, frame, &index);
    if (rc == SF2_ANIM_END) return SF2_ANIM_OK;
    if (rc != SF2_ANIM_OK) return rc;
    Sf2AttackHit hit;
    rc = sf2_attack_hit_at(attacks, index, &hit);
    return rc == SF2_ANIM_OK ? attack_text(attacks, hit.name, out) : rc;
}

static uint32_t has_perks(const Sf2PerkManager *perks)
{
    for (size_t i = 0u; perks && i < perks->actor_count; ++i)
        if (perks->actors[i] && perks->actors[i]->assoc_count) return 1u;
    return 0u;
}

static Sf2FightHitModel *root_of(const Sf2Fight *fight, Hits *hits, const Sf2FightModel *m, Sf2FightModel **model)
{
    const Sf2MoveProducerModel *root = &m->move.model.producer;
    while (root->parent) root = root->parent;
    for (uint32_t i = 0u; i < fight->model_count; ++i) {
        if (&fight->models[i]->move.model.producer != root) continue;
        *model = fight->models[i];
        return sf2_fight_hit_model_of(fight, hits, i);
    }
    return NULL;
}

static float speed_sum(float p1, float q1, float p2, float q2)
{
    float a = p1 - q1, b = p2 - q2;
    return a + b;
}

/* 4a40fbec..4a40fcec: the request of a HitEffect Action. */
static void request_effect(Sf2FightHitModel *t, const Sf2FightModel *am, const Sf2Attack *attack)
{
    const Sf2HitRecord *r = &t->record;
    if (!r->attacking_edge || !(attack->flags & SF2_ATTACK_EFFECT_ENABLED)) return;
    const Sf2SceneEdge *e = &am->runtime->edges[r->attacking_edge - 1u];
    const Sf2SceneNode *a = &am->runtime->nodes[e->end1], *b = &am->runtime->nodes[e->end2];
    t->effect.point = r->point;
    t->effect.direction.x = speed_sum(a->position.x, a->previous.x, b->position.x, b->previous.x);
    t->effect.direction.y = speed_sum(a->position.y, a->previous.y, b->position.y, b->previous.y);
    t->effect.direction.z = speed_sum(a->position.z, a->previous.z, b->position.z, b->previous.z);
    t->effect.speed = r->critical ? from_bits(0x3c888889u) : from_bits(0x3c088889u);
    t->effect.present = 1u;
}

/* Hit 6 and Strike 7, 4a40ff04..4a40ff5c. */
static Sf2AnimResult post_events(const Sf2Fight *fight, Sf2FightHitModel *t, Sf2FightModel *tm, Sf2FightModel *am)
{
    Sf2MoveProducerModel *hurt = &tm->move.model.producer;
    const Sf2MoveProducerModel *striker = &am->move.model.producer;
    /* The name is the one of this frame; the events are dispatched in it. */
    t->part = (Sf2MoveEventHitPart){t->record.name, INT32_MIN, INT32_MAX};
    t->interval = (Sf2MoveEventHitInterval){&t->part, 1u, 2u};
    t->hit = (Sf2MoveEventHitContext){&t->interval, 0, 0, 0u, 1u, 0u, hurt->critical, hurt->shock, 0u};
    t->strike = t->hit;
    t->strike.critical = striker->critical;
    t->strike.shock = striker->shock;
    Sf2MoveEventPayload payload = {0};
    payload.first = &tm->move.model;
    payload.second = &am->move.model;
    payload.hit = &t->hit;
    Sf2AnimResult rc = sf2_move_manager_post(fight->manager, 6u, &payload, 0u);
    payload.hit = &t->strike;
    return rc == SF2_ANIM_OK ? sf2_move_manager_post(fight->manager, 7u, &payload, 0u) : rc;
}

Sf2AnimResult sf2_fight_hit(const Sf2Fight *fight, const Sf2FightEnemies *enemies, Hits *hits,
    const Sf2FightContact *contact)
{
    if (!fight || !enemies || !hits || !contact || !hits->settings || !hits->rating || !hits->models || !hits->clock ||
        contact->attacker >= fight->model_count || contact->target >= fight->model_count)
        return SF2_ANIM_ARGUMENT;
    Sf2FightModel *am = fight->models[contact->attacker], *tm = fight->models[contact->target];
    Sf2FightHitModel *a = sf2_fight_hit_model_of(fight, hits, contact->attacker), *t = sf2_fight_hit_model_of(fight, hits, contact->target);
    if (!am->current || !a->info || !t->info || contact->interval >= am->current->pose->interval_count)
        return SF2_ANIM_ARGUMENT;
    Sf2FightTriggers *triggers = sf2_fight_triggers_of(fight->perks);
    if (!triggers && has_perks(fight->perks)) return SF2_ANIM_UNSUPPORTED;      /* events 5..7 of 0x4a700814 */
    const Sf2PoseMove *pose = am->current->pose;
    const uint32_t number = pose->interval_attack_index ? pose->interval_attack_index[contact->interval] :
        SF2_ATTACK_NOT_FOUND;
    Sf2Attack attack;
    if (!pose->attacks || number == SF2_ATTACK_NOT_FOUND) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult rc = sf2_attack_at(pose->attacks, number, &attack);
    if (rc != SF2_ANIM_OK) return rc;
    const uint32_t ignores = attack.flags & SF2_ATTACK_IGNORES_BLOCK;
    if (ignores && attack.ignore_block_names.count) return SF2_ANIM_UNSUPPORTED;    /* 0x4a498ae0 */

    /* Everything that can be refused, before the first write. */
    Sf2ItemText name, body, edge_defense, defense = NOTHING;
    rc = hit_name(pose->attacks, &attack, source_frame(am), &name);
    if (rc == SF2_ANIM_OK) rc = attack_text(pose->attacks, attack.body_part, &body);
    if (rc == SF2_ANIM_OK && !body.length) rc = edge_text(tm->runtime, contact->place.target_edge, 0u, &body);
    if (rc == SF2_ANIM_OK) rc = edge_text(tm->runtime, contact->place.target_edge, 1u, &edge_defense);
    if (rc == SF2_ANIM_OK && attack.defense_names.count) {
        Sf2SceneText at;
        rc = sf2_attack_name_at(pose->attacks, attack.defense_names.first, &at);
        if (rc == SF2_ANIM_OK) rc = attack_text(pose->attacks, at, &defense);
    }
    if (rc != SF2_ANIM_OK) return rc;
    if (contact->place.attacking_edge > am->runtime->edge_count) return SF2_ANIM_RANGE;
    Sf2FightModel *am_root, *tm_root;
    Sf2FightHitModel *a_root = root_of(fight, hits, am, &am_root);
    if (!a_root || !root_of(fight, hits, tm, &tm_root)) return SF2_ANIM_ARGUMENT;
    Sf2MoveTrackerList *theirs = NULL;
    for (uint32_t i = 0u; i < fight->model_count; ++i)
        if (fight->models[i] == tm_root) theirs = &enemies->move.trackers[i];

    /* 4a498518, 4a494e4c, 4a40fd10: who deals the damage is the enemy of the
     * target. It is the striker itself unless that is a child. */
    const uint32_t from_child = sf2_fight_is_child(am);
    Sf2FightModel *em = from_child ? am_root : am;
    Sf2FightHitModel *e = from_child ? a_root : a;

    const Sf2FightHitSettings *s = hits->settings;
    Sf2MoveProducerModel *hurt = &tm->move.model.producer;
    const uint32_t player = t->info->is_player & 0xffu;
    a->combo_time = attack.combo_time;                      /* 4a499e00 */
    ++tm->hits;                                             /* 4a499768 */
    if (ignores) drop_intervals(tm, SF2_INTERVAL_BLOCK);
    t->untouched = 0u;

    Sf2HitRecord *r = &t->record;
    const float turn = (float)(int32_t)(int8_t)(uint8_t)(uint32_t)am->animation.loop.wall.facing;
    r->name = (Sf2MoveText){name.data, (uint32_t)name.length};
    r->from_player = player ^ 1u;
    r->target_edge = contact->place.target_edge;
    r->attacking_edge = contact->place.attacking_edge;
    r->impulse.x = turn * attack.impulse.x;
    r->impulse.x = r->impulse.x * a->impulse_scale[0];
    r->impulse.y = attack.impulse.y * a->impulse_scale[1];
    r->impulse.z = attack.impulse.z * a->impulse_scale[2];
    r->move = am->animation.move;
    r->point = contact->place.point;
    r->nearest = contact->place.nearest;
    r->base = attack.damage_value;
    r->present = 1u;
    r->block = (uint8_t)(!(t->perks & SF2_FIGHT_PERK_NO_BLOCK) && live(tm, SF2_INTERVAL_BLOCK));     /* 0x4a496300 */
    hurt->block = r->block;
    const uint32_t named = attack.defense_names.count;
    const Sf2ItemText open_defense = edge_defense.length ? edge_defense : s->default_defense;
    if (!named) defense = r->block ? s->block_defense : open_defense;
    r->defense = defense;
    if (!r->block) {
        if (!a_root->combo.active) ++t->combo_received;
        (void)sf2_hit_combo_add(&a_root->combo, s);
    }
    r->combo = t->combo_received;
    if (triggers) {                                         /* 4a40efd8: event 5 */
        sf2_fight_triggers_hit_begins(triggers, from_child ? sf2_fight_root(fight, am) : contact->attacker, contact->target);
        rc = sf2_fight_triggers_hit(triggers, 5u);
        if (rc != SF2_ANIM_OK) return rc;
    }
    rc = sf2_fight_perks_before_critical(t->perks, &a_root->health, &r->block);
    if (rc != SF2_ANIM_OK) return rc;

    uint32_t *random = &fight->manager->random_state;
    r->critical = 0u;
    if (!r->block && !(attack.flags & SF2_ATTACK_NO_CRITICAL)) {    /* 0x4a6ad6c4 */
        const float limit = chance_of(e->info, &s->critical_chance) * 100.0f;
        r->critical = limit > 100.0f * unit(random);
    }
    if (triggers && (rc = sf2_fight_triggers_hit(triggers, 6u)) != SF2_ANIM_OK) return rc;      /* 4a40efe8 */
    /* 4a4985b8: the damage asks for the defense again; a guard that a Perk has opened leaves the one of the edge. The
     * record keeps the first answer. */
    if (!named) defense = r->block ? s->block_defense : open_defense;
    rc = sf2_hit_damage(hits, e, t, pose->attacks, &attack, defense, r->block, r->critical, &r->total);
    if (rc != SF2_ANIM_OK) return rc;
    if (hits->move_flags[r->move - 1u] & SF2_FIGHT_MOVE_VAIN(e->info->is_player & 0xffu)) r->total = 0.0f;
    r->fatal = t->health < r->total;
    r->damage = r->fatal ? (float)((double)t->health + 0.01) : r->total;
    r->head = (uint8_t)is_word(body, "Head");
    r->shock = r->disarm = (uint8_t)shock(hits, a, t, tm, random);
    ++t->received;
    tm->state.prelude.key_latch = 1u;                       /* +0x6f8 */
    if (!r->block) t->unhurt = 0u;

    /* 0x4a40fab0. */
    if (triggers) {                                         /* 4a40fae0: event 7 between two writes of +0x1c3 */
        if (attack.flags & SF2_ATTACK_NO_CRITICAL) r->critical = 0u;
        rc = sf2_fight_triggers_hit(triggers, 7u);
        if (rc != SF2_ANIM_OK) return rc;
        if (attack.flags & SF2_ATTACK_NO_CRITICAL) r->critical = 0u;
    }
    if (hits->no_damage) {
        r->critical = r->shock = r->disarm = 0u;
    } else {
        if (r->shock) {
            if (t->shocked) r->shock = 0u;
            else t->shocked = 1u;
        }
        if (r->disarm) {
            if (t->loosening || t->wears_shock_weapon) {
                r->disarm = 0u;
            } else {
                t->loosening = 1u;
                if (tm->state.prelude.idle_countdown < 0) tm->state.prelude.idle_countdown = s->loosening_delay;
            }
        }
    }
    r->first = (uint8_t)(hits->blood ^ 1u);
    request_effect(t, am, &attack);
    if (!r->block) {
        drop_intervals(tm, SF2_INTERVAL_BLOCK);
        hits->blood = 1u;
    }
    if (t->invulnerable) r->damage = 0.0f;
    if (!hits->no_damage) {
        sf2_fight_change_health(t, tm, -r->damage);
        int32_t points = 0;
        if (attribute(e->info, s->lifesteal.attribute, &points)) {      /* 0x4a40a34c */
            float gain = (float)points * s->lifesteal.base;
            gain = gain * r->damage;
            gain = gain * (t->rating_scale / e->rating_scale);
            if (gain != 0.0f) sf2_fight_change_health(e, em, gain);
        }
    }
    if (!(hits->move_flags[r->move - 1u] & SF2_FIGHT_MOVE_NO_CHARGE)) {
        const int32_t *const mine = &tm->move.model.producer.owner->model.bullets[0], *const his = &am->move.model.producer.owner->model.bullets[0];
        const uint32_t was_mine = *mine > 0, was_his = *his > 0;        /* 4a496e14 of the striker itself: a child holds no charge */
        charge(hits, t, tm, t, e, attack.damage_value, 0u);
        charge(hits, e, em, t, e, attack.damage_value, 1u);
        if (triggers && !was_mine && *mine > 0) rc = sf2_fight_triggers_charged(triggers, contact->target);
        if (triggers && rc == SF2_ANIM_OK && !was_his && *his > 0) rc = sf2_fight_triggers_charged(triggers, contact->attacker);
        if (rc != SF2_ANIM_OK) return rc;
    }
    hurt->block = r->block;                                 /* a Perk may have opened it */
    hurt->critical = r->critical;                           /* +0x215, +0x216 */
    hurt->shock = r->shock;
    tm->move.model.producer.owner->model.remaining = r->impulse.x;
    const Sf2MoveProducerModel *theirs_first = tm->move.model.event_other;
    tm->move.model.event_other = &am->move.model.producer;   /* 4a499b74: +0x150 for the two events only */
    rc = post_events(fight, t, tm, am);
    tm->move.model.event_other = theirs_first;
    if (rc != SF2_ANIM_OK) return rc;
    if (hits->drop_weak && t->received == s->counter_punches) (void)sf2_model_scene_drop_weak(tm->runtime);

    /* 4a499ba8. */
    const Sf2MoveUpdateMove *move = am->current->update;
    if (!theirs) return SF2_ANIM_ARGUMENT;
    rc = sf2_move_tracker_damage(theirs, move, r->damage, tm_root->hits, t->half_life);
    if (rc == SF2_ANIM_OK)
        rc = sf2_move_tracker_damage(&am_root->move.model.tracker_own, move, r->damage, am_root->hits, a_root->half_life);
    if (rc != SF2_ANIM_OK) return rc;
    if (!r->block) ++a_root->landed;
    if (r->critical) ++a_root->criticals;
    if (hits->notify) hits->notify(hits->context, contact->target, r);
    return SF2_ANIM_OK;
}

/* ------------------------------------------------------------ falling */

Sf2AnimResult sf2_fight_hit_model_enter(const Sf2Fight *fight, Sf2FightModel *m, Sf2FightHitModel *h, uint32_t pending)
{
    if (!fight || !m || !h || !m->runtime) return SF2_ANIM_ARGUMENT;
    const Sf2HitRecord *r = &h->record;
    if (!m->select.physical_move) {
        if (pending || !m->state.prelude.key_latch || !m->current || !m->animation.loop.player.physics) return SF2_ANIM_OK;
        if (sf2_model_scene_push(m->runtime, r->target_edge, r->nearest, r->impulse) != SF2_SCENE_OK ||
            sf2_model_scene_solve(m->runtime, &m->physics) != SF2_SCENE_OK) return SF2_ANIM_RANGE;
        m->state.prelude.key_latch = 0u;
        return SF2_ANIM_OK;
    }

    const uint32_t number = m->select.physical_move;
    if (number > fight->move_count) return SF2_ANIM_RANGE;
    const Sf2FightMove *f = &fight->moves[number - 1u];
    if (!f->update || !f->update->select.play || !f->update->select.play->fields || !f->pose) return SF2_ANIM_ARGUMENT;
    const Sf2ModelAnimationMove *fields = f->update->select.play->fields;

    Sf2PoseLoop *loop = &m->animation.loop;                 /* 0x4a4950d4 */
    m->state.gates.physics_active = 1u;                     /* 0x4a49f93c */
    m->state.members.visual_word_34 = 0u;
    m->physics.ragdoll_active = 1u;
    m->physics.physics_frames = 0u;
    m->move.model.producer.owner->model.names.physics_names = f->names;
    if (sf2_model_scene_loosen(m->runtime) != SF2_SCENE_OK) return SF2_ANIM_ARGUMENT;
    if (m->select.physical_byte) {
        if (sf2_model_scene_push(m->runtime, r->target_edge, r->nearest, r->impulse) != SF2_SCENE_OK ||
            sf2_model_scene_solve(m->runtime, &m->physics) != SF2_SCENE_OK) return SF2_ANIM_RANGE;
    }

    sf2_fight_model_stop(m);                                /* 0x4a44eeac */

    m->animation.move = number;                             /* 0x4a44efe8 */
    loop->player.mid_frames = fields->mid_frames;
    loop->player.physics = fields->physics;
    loop->wall.no_wall_repulsion = fields->no_wall_repulsion;
    loop->wall.inherit_parent = 0u;
    loop->active_count = loop->ending_count = 0u;           /* as a started Move: replaced in this update */
    m->current = f;
    m->move.model.current_move = f->update;

    m->select.physical_move = 0u;
    m->select.physical_ref = 0u;
    m->select.physical_byte = 0u;
    m->state.pending = (Sf2ModelPendingMove){0};
    m->state.pending.frame = -1;
    m->state.prelude.key_latch = 0u;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_hit_model_init(Sf2FightHitModel *h, Sf2FightModel *m, const Sf2PerkRatingModel *info,
    float health, uint32_t wears_shock_weapon)
{
    if (!h || !m || !info || !m->move.model.producer.owner) return SF2_ANIM_ARGUMENT;
    memset(h, 0, sizeof(*h));
    h->info = info;
    h->damage_scale = h->rating_scale = h->effect_scale = 1.0f;
    for (uint32_t i = 0u; i < 3u; ++i) h->impulse_scale[i] = 1.0f;
    h->untouched = h->unhurt = 1u;
    h->wears_shock_weapon = wears_shock_weapon != 0u;
    h->health = health;
    Sf2MoveContextModel *c = &m->move.model.producer.owner->model;
    c->max_health = health;
    sf2_fight_set_health(c, health);
    return SF2_ANIM_OK;
}

_Static_assert(sizeof(Sf2HitCombo) == 20, "HitCombo layout");
_Static_assert(sizeof(Sf2HitEffectRequest) == 32, "HitEffectRequest layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightCoefficient) == 12, "FightCoefficient ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightHitSettings) == 128, "FightHitSettings ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2HitRecord) == 92, "HitRecord ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightHits) == 52, "FightHits ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightHitModel) == 292, "FightHitModel ARM32");
