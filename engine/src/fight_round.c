#include "sf2/fight_round.h"
#include "sf2/fight_child.h"
#include "sf2/battle_rules.h"
#include "sf2/fight_triggers.h"
#include "sf2/fight_weapon.h"

#include <string.h>

/* SF2 1.9.38 rounds: stages 0x4a409e4c, round check 0x4a4162c4 and what it
 * calls, labels, round timer, slow motion. Freestanding, no allocation. */

static Sf2MoveContextModel *owner(const Sf2FightRound *r, uint32_t i)
{
    return &r->fight->models[i]->move.model.producer.owner->model;
}

static int ready(const Sf2FightRound *r)
{
    if (!r || !r->rules || !r->fight || !r->fight->manager || !r->fight->models || r->fight->model_count < 2u || !r->enemies ||
        !r->enemies->move.trackers || !r->hits || !r->hits->models || !r->hits->settings || !r->keys || !r->input ||
        r->input_count < 2u || !r->rules->slow_factor || !r->rules->rounds)
        return 0;
    for (uint32_t i = 0u; i < 2u; ++i) {
        const Sf2FightModel *m = r->fight->models[i];
        if (!m || !m->runtime || !m->move.model.producer.owner || !owner(r, i)->enemy) return 0;
    }
    return 1;
}

/* ------------------------------------------------------------ labels */

static void show_label(Sf2FightRound *r, uint32_t label, uint32_t value)
{
    r->label = label;
    r->label_frames = label == SF2_ROUND_LABEL_ROUND ? r->rules->round_frames : r->rules->label_frames;
    r->label_time = 0;
    r->label_shown = 1u;
    if (r->notify) r->notify(r->context, label, value);
}

/* ------------------------------------------------------------ stages */

/* 0x4a409e4c: event 1 of the Perks, then RoundStageStart per model. */
static Sf2AnimResult set_stage(Sf2FightRound *r, uint32_t stage)
{
    r->fight->round_stage = stage;
    r->keys->mode = (int32_t)stage;
    for (uint32_t i = 0u; i < r->fight->model_count; ++i) {
        Sf2MoveEventPayload payload = {0};
        owner(r, i)->round_stage = (int32_t)stage;
        Sf2FightTriggers *triggers = i < 2u ? sf2_fight_triggers_of(r->fight->perks) : NULL;
        if (triggers) {
            Sf2AnimResult rc = sf2_fight_triggers_stage(triggers, i);
            if (rc != SF2_ANIM_OK) return rc;
        }
        payload.first = &r->fight->models[i]->move.model;
        payload.stage = (int32_t)stage;
        Sf2AnimResult rc = sf2_move_manager_post(r->fight->manager, 1u, &payload, 0u);
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

/* 0x4a40a010: the fight itself begins. */
static Sf2AnimResult start_fight(Sf2FightRound *r)
{
    Sf2AnimResult rc = set_stage(r, SF2_ROUND_STAGE_FIGHT);
    if (rc != SF2_ANIM_OK) return rc;
    r->running = r->clock = 1u;                                 /* 0x4a405de8 */
    for (uint32_t i = 0u; i < 2u; ++i) r->input[i].magic_word = (uint32_t)owner(r, i)->bullets[0];
    Sf2InputRoundStart start;
    rc = sf2_input_fight_round_start(r->keys, r->input, r->input_count, &r->controls, &start);
    if (rc != SF2_ANIM_OK) return rc;
    for (uint32_t i = 0u; i < 2u; ++i) r->fight->models[i]->delay = 0;      /* 0x4a495138 */
    for (uint32_t i = 0u; i < r->keys->roster_count; ++i) {
        if (!start.notification[i].emitted || r->keys->roster[i] >= 2u) continue;
        Sf2MoveEventPayload payload = {0};
        payload.first = &r->fight->models[r->keys->roster[i]]->move.model;
        rc = sf2_move_manager_observe(r->fight->manager, payload.first, 10u + start.notification[i].channel, &payload, NULL);
        if (rc != SF2_ANIM_OK) return rc;
    }
    return SF2_ANIM_OK;
}

/* ------------------------------------------------------------ slow motion */

/* 0x4a494c9c(model, 1 / SlowMode): 0x4a48c498 does not use the number. */
static void settle_speed(Sf2FightModel *m)
{
    Sf2ModelRuntime *s = m->runtime;
    for (uint32_t i = 0u; i < s->node_count; ++i) {
        Sf2SceneNode *n = &s->nodes[i];
        if (n->flags[5] || !(m->state.gates.physics_active || n->flags[3] || (s->shock_mode && n->flags[8]))) continue;
        const Sf2Vec3 by = {n->position.x - n->previous.x, n->position.y - n->previous.y, n->position.z - n->previous.z};
        n->previous = (Sf2Vec3){n->position.x - by.x, n->position.y - by.y, n->position.z - by.z};
    }
}

void sf2_fight_round_slow(Sf2FightRound *r, uint32_t on)
{
    if (r->slow == on) return;
    r->slow = (uint8_t)on;
    r->fight->factor = on ? r->rules->slow_factor : 1u;
    if (on) r->slow_next = 0u;
    for (uint32_t i = 0u; i < r->fight->model_count; ++i) settle_speed(r->fight->models[i]);
}

/* 0x4a407f34 and 0x4a40a1d0: the Fight hears of an interval before the
 * MoveManager. Both fighters are roots, the vector +0x164 is always empty. */
Sf2AnimResult sf2_fight_round_interval_model(Sf2FightRound *r, const Sf2FightModel *m, uint32_t interval, uint32_t begins)
{
    if (!m || !m->current || m->current->intervals[interval].type != SF2_INTERVAL_ATTACK) return SF2_ANIM_OK;
    const uint32_t i = sf2_fight_is_child(m) ? sf2_fight_root(r->fight, m) : (m == r->fight->models[0] ? 0u : 1u);
    if (!begins) {
        if (r->slow) sf2_fight_round_slow(r, 0u);
        return SF2_ANIM_OK;
    }
    if (!r->running || r->slow || r->slow_next || !r->slow_left[i]) return SF2_ANIM_OK;
    const Sf2PoseMove *pose = m->current->pose;
    const uint32_t number = pose->interval_attack_index ? pose->interval_attack_index[interval] : SF2_ATTACK_NOT_FOUND;
    Sf2Attack attack;
    if (!pose->attacks || number == SF2_ATTACK_NOT_FOUND || sf2_attack_at(pose->attacks, number, &attack) != SF2_ANIM_OK)
        return SF2_ANIM_ARGUMENT;
    Sf2ItemText defense = r->hits->settings->default_defense;
    if (attack.defense_names.count) {
        Sf2SceneText at;
        const char *text;
        size_t length;
        if (sf2_attack_name_at(pose->attacks, attack.defense_names.first, &at) != SF2_ANIM_OK ||
            sf2_attack_text(pose->attacks, at, &text, &length) != SF2_ANIM_OK) return SF2_ANIM_FORMAT;
        defense = (Sf2ItemText){text, length};
    }
    float damage;
    const Sf2FightHitModel *enemy = &r->hits->models[i ^ 1u];
    Sf2AnimResult rc = sf2_hit_damage(r->hits, &r->hits->models[i], enemy, pose->attacks, &attack, defense, 0u, 0u, &damage);
    if (rc != SF2_ANIM_OK) return rc;
    if (r->hits->move_flags[m->animation.move - 1u] & SF2_FIGHT_MOVE_VAIN(r->hits->models[i].info->is_player & 0xffu)) damage = 0.0f;
    if (enemy->health <= damage) {
        r->slow_left[i] = 0u;
        r->slow_next = 1u;
    }
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_round_interval(Sf2FightRound *r, uint32_t i, uint32_t interval, uint32_t begins)
{
    return sf2_fight_round_interval_model(r, i < r->fight->model_count ? r->fight->models[i] : NULL, interval, begins);
}

/* ------------------------------------------------------------ end of a round */

/* 0x4a4090c0: a rule of the battle names the winner, but not one that took the health (reason 5). */
static uint32_t leader(const Sf2FightRound *r, uint32_t best)
{
    if (r->reserved[0] && r->reserved[0] != 5u) return best ? r->reserved[1] : r->reserved[1] ^ 1u;
    const uint32_t player_leads = r->hits->models[1].health < r->hits->models[0].health;
    return player_leads == best ? 0u : 1u;
}

void sf2_fight_round_move_started(Sf2FightRound *r)
{
    if (r->fight->round_stage != SF2_ROUND_STAGE_END || r->announced) return;
    const uint32_t best = leader(r, 1u);
    const Sf2MoveContextModel *c = owner(r, best);
    if (c->round_end == 3) {
        show_label(r, SF2_ROUND_LABEL_TIME, 0u);
    } else if (c->player_one) {
        const Sf2FightHitModel *h = &r->hits->models[best];
        if (h->untouched) show_label(r, SF2_ROUND_LABEL_PERFECT, 0u);
        else if (h->health / c->max_health <= r->rules->great) show_label(r, SF2_ROUND_LABEL_GREAT, 0u);
    }
    r->announced = 1u;
}

/* 0x4a495bcc: its Move of the stage is over, or it has no animations at all (the punching bag). */
static uint32_t stage_over(const Sf2FightModel *m) { return m->ended_9b || !m->state.gates.pose_enabled; }

Sf2AnimResult sf2_fight_round_move_ended_model(Sf2FightRound *r, const Sf2FightModel *one)
{
    Sf2FightModel *const *m = r->fight->models;
    const uint32_t side = sf2_fight_is_child(one) ? sf2_fight_root(r->fight, one) : (one == m[0] ? 0u : 1u);
    if (!stage_over(one) || !stage_over(m[side ^ 1u])) return SF2_ANIM_OK;
    const uint32_t stage = r->fight->round_stage;
    if (stage != SF2_ROUND_STAGE_START && stage != SF2_ROUND_STAGE_END) return SF2_ANIM_OK;
    for (uint32_t k = 0u; k < r->fight->model_count; ++k) m[k]->ended_9b = 0u;
    if (stage == SF2_ROUND_STAGE_START) show_label(r, SF2_ROUND_LABEL_FIGHT, 0u);       /* battle type is not 0 */
    else r->ended = 1u;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_round_move_ended(Sf2FightRound *r, uint32_t i)
{
    return i < r->fight->model_count ? sf2_fight_round_move_ended_model(r, r->fight->models[i]) : SF2_ANIM_OK;
}

/* 0x4a40b66c: one Move of the round stage started in each fighter. */
Sf2AnimResult sf2_fight_round_recenter(Sf2FightRound *r)
{
    Sf2Vec3 sum = {0.0f, 0.0f, 0.0f};
    float mass = 0.0f;
    for (uint32_t i = 0u; i < 2u; ++i) {
        const Sf2ModelRuntime *s = r->fight->models[i]->runtime;
        const float part = s->com_position.x * s->total_mass;
        sum.x = sum.x + part;
        mass = mass + s->total_mass;
    }
    const float middle = sum.x * (1.0f / mass);
    const float by = r->center.x - middle;
    for (uint32_t i = 0u; i < 2u; ++i) {                        /* 0x4a495a3c(model, by, 1) */
        Sf2FightModel *m = r->fight->models[i];
        if (sf2_model_scene_translate(m->runtime, (Sf2Vec3){by, 0.0f, 0.0f}) != SF2_SCENE_OK ||
            sf2_model_scene_solve(m->runtime, &m->physics) != SF2_SCENE_OK || sf2_model_scene_update_com(m->runtime) != SF2_SCENE_OK ||
            sf2_model_scene_update_macros(m->runtime) != SF2_SCENE_OK || sf2_model_scene_sync_previous(m->runtime) != SF2_SCENE_OK)
            return SF2_ANIM_ARGUMENT;
        const size_t points = (size_t)m->working.frame_count * m->working.node_count;
        for (size_t k = 0u; k < points; ++k) {
            m->working.points[k].x += by;
            m->working.points[k].y += 0.0f;
            m->working.points[k].z += 0.0f;
        }
        const size_t samples = (size_t)m->animation.loop.player.curve_samples * m->working.node_count;
        for (size_t k = 0u; k < samples && k < m->storage.curve_capacity; ++k) {
            m->storage.curves[k].x += by;
            m->storage.curves[k].y += 0.0f;
            m->storage.curves[k].z += 0.0f;
        }
    }
    return SF2_ANIM_OK;
}

/* 0x4a409154. */
static void clear_flags(Sf2FightRound *r)
{
    for (uint32_t i = 0u; i < 2u; ++i) {
        Sf2FightHitModel *h = &r->hits->models[i];
        Sf2MoveContextModel *c = owner(r, i);
        h->loosening = h->shocked = 0u;
        if (!r->recovered) {                                    /* 0x4a6d54dc */
            float health = r->rules->recovery + h->health;
            if (c->max_health <= health) health = c->max_health;
            if (health < 0.0f) health = 0.0f;
            h->health = health;
            sf2_fight_set_health(c, health);
        }
        c->round_won = c->round_over = 0u;
        c->round_end = 0;
        h->dead = 0u;
        h->untouched = h->unhurt = 1u;
    }
    r->recovered = 1u;
}

/* 0x4a49b4f0. */
static Sf2AnimResult reset_model(Sf2FightRound *r, struct Sf2FightAi *ai, Sf2FightWeapons *weapons, uint32_t i)
{
    Sf2FightModel *m = r->fight->models[i];
    if (weapons) {                                              /* 4a49b440: 0x4a49adcc(model, +0x61c) */
        Sf2AnimResult rc = sf2_fight_weapon_return(weapons, r->fight, r->hits, ai, i);
        if (rc != SF2_ANIM_OK) return rc;
    }
    m->state.prelude.idle_countdown = -1;                       /* 0x4a49b424 */
    m->state.prelude.fade_bits = 0u;
    r->hits->models[i].received = 0u;
    m->hits = 0u;
    sf2_fight_model_stop(m);
    if (sf2_model_scene_reload(m->runtime) != SF2_SCENE_OK ||
        sf2_model_scene_shift(m->runtime, r->rules->start[i], SF2_MODEL_NODE_NONE) != SF2_SCENE_OK ||
        sf2_model_scene_solve(m->runtime, &m->physics) != SF2_SCENE_OK || sf2_model_scene_update_com(m->runtime) != SF2_SCENE_OK ||
        sf2_model_scene_update_macros(m->runtime) != SF2_SCENE_OK || sf2_model_scene_sync_previous(m->runtime) != SF2_SCENE_OK)
        return SF2_ANIM_ARGUMENT;
    return SF2_ANIM_OK;
}

/* 0x4a49ff54 for one list: what the AI keeps of the last round. */
static void remember(Sf2MoveTrackerList *list, float memory)
{
    for (uint32_t k = 0u; k < list->count; ++k) {
        Sf2MoveTrackerRecord *t = &list->records[k];
        t->f0c = t->f0c * memory;
        t->f08 = t->f08 * memory;
        t->f04 = t->f04 * memory;
        t->f14 = t->f14 * memory;
        t->f08 = t->f08 * memory;
        t->f04 = t->f04 * memory;
        t->f0c = t->f0c * memory;
        t->f14 = t->f14 * memory;
        t->f10 = t->f10 * memory;
    }
}

/* 0x4a406854 behind the running panel 0x4a3fe5e4. */
static void tick(Sf2FightRound *r)
{
    r->ticks = r->ticks - 1;
    r->seconds = r->ticks / 60;
}

/* 0x4a415f98. */
static void next_round(Sf2FightRound *r)
{
    ++r->number;
    r->ended = r->announced = 0u;
    r->hits->blood = 0u;
    r->keys->swap_keys = 0u;
    r->reason = r->reserved[0] = 0u;
    show_label(r, SF2_ROUND_LABEL_ROUND, r->number);            /* 0x4a3fe6a4 */
    r->clock = 0u;
    r->ticks = r->rules->seconds * 60 + 1;
    tick(r);
    for (uint32_t i = 0u; i < 2u; ++i) {                        /* 0x4a49722c */
        r->slow_left[i] = 1u;
        r->fight->models[i]->delay = -1;
        remember(&r->enemies->move.trackers[i], r->rules->memory[i]);
        remember(&r->fight->models[i]->move.model.tracker_own, r->rules->memory[i]);
    }
    sf2_fight_round_slow(r, 0u);
}

/* 0x4a4162c4, from the running round to its end: 0x4a409f04. */
static Sf2AnimResult finish_round(Sf2FightRound *r, Sf2FightWeapons *weapons)
{
    sf2_fight_round_slow(r, 0u);
    for (uint32_t i = 0u; i < 2u; ++i) (void)sf2_input_object_set_enabled(&r->input[i], 0u);
    r->running = 0u;
    r->reason = r->reserved[0];                                 /* a rule of the battle (battle_rules.h): 2, 4 or 5 */
    if (r->seconds < 1) {                                       /* 4a3fea70, then event 9: a rule may know another winner */
        const uint8_t fired = r->reserved[0];                   /* in the same frame: its winner stays, the reason is the time */
        r->reserved[0] = 0u;
        if (weapons && weapons->rules) sf2_battle_rules_time_over(weapons->rules);
        r->reason = r->reserved[0] ? r->reserved[0] : 3u;
        if (!r->reserved[0]) r->reserved[0] = fired;
    }
    /* 4a409f2c: without a rule of the battle the player loses on time, whatever
     * the health. */
    const uint32_t best = r->reserved[0] ? r->reserved[1] : r->reason ? 1u : leader(r, 1u);
    r->controls = 0u;
    ++r->wins[best];
    for (uint32_t i = 0u; i < 2u; ++i) {
        Sf2MoveContextModel *c = owner(r, i);
        c->round_end = (int32_t)r->reason;
        c->round_won = i == best;
        c->round_over = 1u;
    }
    return set_stage(r, SF2_ROUND_STAGE_END);
}

/* 0x4a4162c4. */
static Sf2AnimResult check_round(Sf2FightRound *r, struct Sf2FightAi *ai, Sf2FightWeapons *weapons)
{
    if (r->scored) {
        const uint32_t won = (int32_t)r->rules->rounds <= (int32_t)r->wins[r->winner];
        r->scored = r->recovered = 0u;
        if (won) {                                              /* 0x4a40ba9c */
            clear_flags(r);
            r->over = 1u;
            if (r->notify) r->notify(r->context, SF2_ROUND_LABEL_NONE, r->winner);
            return SF2_ANIM_OK;
        }
        for (uint32_t i = 0u; i < 2u; ++i) {                    /* 0x4a40c948 */
            Sf2AnimResult rc = reset_model(r, ai, weapons, i);
            if (rc != SF2_ANIM_OK) return rc;
        }
        Sf2FightTriggers *triggers = sf2_fight_triggers_of(r->fight->perks);
        if (triggers) {                                         /* 0x4a701338 */
            Sf2AnimResult rc = sf2_fight_triggers_reset(triggers);
            if (rc != SF2_ANIM_OK) return rc;
        }
        r->fight->manager->event_count = r->fight->manager->pending_count = 0u;     /* 0x4a484a9c */
        if (r->fight->children) sf2_fight_children_sweep(r->fight->children, 1u);   /* 4a40c990 */
        clear_flags(r);
        next_round(r);
        if (weapons && weapons->rules) sf2_battle_rules_round(weapons->rules);
        return SF2_ANIM_OK;
    }
    if (r->over) return SF2_ANIM_OK;                            /* 0x4a40cab4: the results screen */
    if (r->ended) {                                             /* 0x4a408b9c */
        r->winner = owner(r, 0u)->round_won ? 0u : 1u;
        r->scored = 1u;
        return SF2_ANIM_OK;
    }
    if (!r->running) return SF2_ANIM_OK;
    if (weapons && weapons->rules) sf2_battle_rules_frame(weapons->rules);
    if (!r->hits->models[0].dead && !r->hits->models[1].dead && r->seconds >= 1 && !r->reserved[0]) return SF2_ANIM_OK;
    return finish_round(r, weapons);
}

/* ------------------------------------------------------------ frames */

/* 0x4a4959c8 -> 0x4a21cb68. */
static void follow(Sf2FightRound *r)
{
    const Sf2Vec3 a = r->fight->models[0]->runtime->com_position, b = r->fight->models[1]->runtime->com_position;
    const Sf2Vec3 d = {(b.x - a.x) * 0.5f, (b.y - a.y) * 0.5f, (b.z - a.z) * 0.5f};
    r->center = (Sf2Vec3){a.x + d.x, a.y + d.y, a.z + d.z};
}

/* 0x4a199260, then 0x4a199230 -> 0x4a416204. */
static Sf2AnimResult run_label(Sf2FightRound *r)
{
    if (!r->label_shown) return SF2_ANIM_OK;
    if (r->label_time >= 0 && r->label_time < (int32_t)r->label_frames) ++r->label_time;
    if (r->label_time < (int32_t)r->label_frames) return SF2_ANIM_OK;
    r->label_shown = 0u;
    if (r->label == SF2_ROUND_LABEL_ROUND) return set_stage(r, SF2_ROUND_STAGE_START);
    return r->label == SF2_ROUND_LABEL_FIGHT ? start_fight(r) : SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_round_begin(Sf2FightRound *r)
{
    if (!ready(r)) return SF2_ANIM_ARGUMENT;
    r->number = r->wins[0] = r->wins[1] = r->reason = r->winner = r->played = 0u;
    r->running = r->clock = r->scored = r->over = r->recovered = r->slow = r->slow_next = r->controls = 0u;
    r->fight->round_stage = SF2_ROUND_STAGE_WAIT;
    r->fight->factor = 1u;
    r->keys->mode = (int32_t)SF2_ROUND_STAGE_WAIT;
    for (uint32_t i = 0u; i < 2u; ++i) {
        (void)sf2_input_object_set_enabled(&r->input[i], 0u);
        r->input[i].pending_key = -1;
        owner(r, i)->round_stage = (int32_t)SF2_ROUND_STAGE_WAIT;
        Sf2AnimResult rc = reset_model(r, NULL, NULL, i);
        if (rc != SF2_ANIM_OK) return rc;
    }
    follow(r);
    next_round(r);
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_fight_round_frame(Sf2FightRound *r, Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats)
{
    return sf2_fight_round_frame_ai(r, NULL, results, stats);
}

Sf2AnimResult sf2_fight_round_frame_ai(Sf2FightRound *r, struct Sf2FightAi *ai, Sf2MoveUpdateResult *results,
    Sf2MoveUpdateStats *stats)
{
    return sf2_fight_round_frame_armed(r, ai, NULL, results, stats);
}

Sf2AnimResult sf2_fight_round_frame_armed(Sf2FightRound *r, struct Sf2FightAi *ai, struct Sf2FightWeapons *weapons,
    Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats)
{
    if (!ready(r)) return SF2_ANIM_ARGUMENT;
    if (r->running) ++r->played;
    Sf2AnimResult rc = sf2_fight_frame_armed(r->fight, r->enemies, r->hits, r, ai, weapons, results, stats);
    if (rc == SF2_ANIM_OK) rc = check_round(r, ai, weapons);
    if (rc != SF2_ANIM_OK) return rc;
    if (r->clock && r->running) tick(r);                        /* 0x4a3fe5e4 */
    if (r->fight->children) sf2_fight_children_sweep(r->fight->children, 0u);       /* 0x4a40b43c */
    for (uint32_t i = 0u; i < 2u; ++i) r->hits->models[i].effect.present = 0u;      /* 0x4a497384 */
    follow(r);
    return run_label(r);
}

_Static_assert(sizeof(Sf2FightRules) == 60, "FightRules layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2FightRound) == 108, "FightRound ARM32");
