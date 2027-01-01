#include "sf2/move_context_prepare.h"
#include "sf2/move_context_fight.h"
#include <math.h>
#include <string.h>

static float from_bits(uint32_t u) { float f; memcpy(&f, &u, 4); return f; }
static uint32_t bits(float f) { uint32_t u; memcpy(&u, &f, 4); return u; }
/* ARM VCVT.S32.F32, round toward zero with saturation; NaN -> zero. */
static int32_t arm_int(float f) {
    if (isnan(f)) return 0;
    if (f >= 2147483648.0f) return INT32_MAX;
    if (f <= -2147483648.0f) return INT32_MIN;
    return (int32_t)f;
}
static Sf2AnimResult health(const Sf2MoveContextModel *m, float *out) {
    if (!(m->health_key_initialized & 1u)) return SF2_ANIM_UNSUPPORTED;
    int32_t n = arm_int(from_bits(m->health_words[0]));
    int32_t shifted = n / 16;
    if (n < 0 && n % 16) --shifted; /* ARM ASR, no C signed-shift assumption */
    uint32_t u = bits((float)shifted);
    u = (u >> 24) | ((u >> 8) & 0xff00u) | ((u << 8) & 0xff0000u) | (u << 24);
    float delta = from_bits(u) - from_bits(m->health_words[1]);
    if (!(delta > -0.001f && delta < 0.001f)) return SF2_ANIM_ARGUMENT;
    *out = from_bits(m->health_words[0] ^ m->health_key);
    return SF2_ANIM_OK;
}
static Sf2AnimResult model_valid(const Sf2MoveContextModel *m) {
    if (!m) return SF2_ANIM_OK;
    if (m->class_kind != 1u && m->class_kind != SF2_MOVE_CONTEXT_WEAPON) return SF2_ANIM_UNSUPPORTED;
    if (m->sign < -128 || m->sign > 127 || m->animation_latch > 255u ||
        (!m->intervals && m->interval_count)) return SF2_ANIM_ARGUMENT;
    /* Validate exactly the selected names without changing any destination. */
    Sf2MoveTextList list = {0}; Sf2MoveContextAnimationData data = {0};
    return sf2_move_context_animation_names(&list, &data, &m->names);
}
static Sf2AnimResult validate_detached(const Sf2MoveContextModel *m,
    const Sf2MoveContextModel *enemy, float *hp)
{
    if (!m) return SF2_ANIM_ARGUMENT;
    if (m->enemy != enemy) return SF2_ANIM_UNSUPPORTED;
    if ((!m->children && m->child_count) || !m->input ||
        (!m->ranged_name.data && m->ranged_name.length && m->ranged_present))
        return SF2_ANIM_ARGUMENT;
    const Sf2MoveContextModel *child = m->child_count ? m->children[m->child_count - 1u] : 0;
    const Sf2MoveContextModel *models[4] = {m, enemy, m->parent, child};
    for (uint32_t i = 0; i < 4; ++i) {
        Sf2AnimResult rc = model_valid(models[i]);
        if (rc != SF2_ANIM_OK) return rc;
    }
    Sf2AnimResult rc = health(m, hp);
    if (rc != SF2_ANIM_OK) return rc;
    const Sf2InputHistory *h = m->input;
    if (h->button_count > SF2_INPUT_BUTTONS || h->recent_count > 2u ||
        h->current.tap_count > SF2_INPUT_BUTTONS || h->current.hold_count > SF2_INPUT_BUTTONS ||
        h->current.release_count > SF2_INPUT_BUTTONS || h->published.tap_count > SF2_INPUT_BUTTONS ||
        h->published.hold_count > SF2_INPUT_BUTTONS || h->published.release_count > SF2_INPUT_BUTTONS)
        return SF2_ANIM_ARGUMENT;
    return SF2_ANIM_OK;
}
/* Everything after the mod vectors; m is validated with this enemy. */
static void prepare(Sf2MoveContextPrepared *out, const Sf2MoveContextModel *m,
    const Sf2MoveContextModel *enemy, float hp)
{
    const Sf2MoveContextModel *child = m->child_count ? m->children[m->child_count - 1u] : 0;
    const Sf2MoveContextModel *models[4] = {m, enemy, m->parent, child};
    volatile Sf2MoveContextPrepared *p = out;
    p->variables[0] = m->variables; p->variables[1] = enemy ? enemy->variables : 0;
    p->model_storage = m->model_storage; p->has_enemy = enemy != 0;
    for (uint32_t i = 0; i < 4; ++i) p->signs[i] = models[i] ? models[i]->sign : 1;
    (void)sf2_input_history_publish(m->input); /* 495bb0 -> 48cda0, AFTER signs */
    (void)sf2_input_frame_view(&m->input->published, &out->key_view);
    p->condition.keys = &out->key_view;
    p->condition.keys_orientation = m->input->published.orientation;
    p->condition.intervals = m->intervals;
    p->condition.interval_count = m->interval_count;
    p->related_intervals[0] = enemy ? enemy->intervals : 0;
    p->related_interval_counts[0] = enemy ? enemy->interval_count : 0;
    p->related_intervals[1] = m->parent ? m->parent->intervals : 0;
    p->related_interval_counts[1] = m->parent ? m->parent->interval_count : 0;
    p->condition.player_one = m->player_one;
    p->model_kind = m->class_kind == SF2_MOVE_CONTEXT_WEAPON; /* vtable+8: 4a494070, 4a4a0f00 */
    p->condition.round_stage = m->round_stage;
    for (uint32_t i = 0; i < 3; ++i) p->condition.physics[i] = models[i] ? models[i]->names.physics_active : 0;
    p->condition.physics_frame = m->physics_frame;
    p->condition.round_over = m->round_over; p->condition.round_won = m->round_won;
    p->condition.round_end = m->round_end; p->condition.keys_check = m->keys_check;
    p->remaining = arm_int(m->remaining);
    p->condition.health = hp; p->condition.max_health = m->max_health;
    p->ranged_status = m->ranged_present && m->ranged_name.length == 8u &&
        !memcmp(m->ranged_name.data, "NoRanged", 8) ? 1 : -1;
    p->condition.bullets[0] = m->bullets[0]; p->condition.bullets[1] = m->bullets[1];
    /* Original order: Me, Enemy, Parent, Child frames; names Me, Parent,
     * Enemy, Child. NULL relations retain their names and metadata. */
    for (uint32_t i = 0; i < 4; ++i)
        p->frames[i] = models[i] && models[i]->animation_latch ? models[i]->animation_frame : 0;
    const uint32_t order[4] = {0, 2, 1, 3};
    for (uint32_t k = 0; k < 4; ++k) {
        uint32_t i = order[k];
        (void)sf2_move_context_animation_names(&out->condition.animations[i], &out->data[i],
            models[i] ? &models[i]->names : 0);
    }
}
static Sf2AnimResult detached(Sf2MoveContextPrepared *out, const Sf2MoveContextModel *m,
    const Sf2MoveContextModel *enemy)
{
    if (!out) return SF2_ANIM_ARGUMENT;
    float hp;
    Sf2AnimResult rc = validate_detached(m, enemy, &hp);
    if (rc == SF2_ANIM_OK) prepare(out, m, enemy, hp);
    return rc;
}
Sf2AnimResult sf2_move_context_prepare_detached(Sf2MoveContextPrepared *out,
    const Sf2MoveContextModel *m, const void *fight)
{
    if (!out || !m) return SF2_ANIM_ARGUMENT;
    return fight ? SF2_ANIM_UNSUPPORTED : detached(out, m, 0);
}
Sf2AnimResult sf2_move_context_prepare_detached_enemy(Sf2MoveContextPrepared *out,
    const Sf2MoveContextModel *m)
{
    return m ? detached(out, m, m->enemy) : SF2_ANIM_ARGUMENT;
}

static int description_valid(const Sf2PerkModDescription *d) {
    return (d->perk_name.data || !d->perk_name.length) &&
        (d->action_name.data || !d->action_name.length) &&
        (d->third_text.data || !d->third_text.length) &&
        d->perk_name.length <= UINT32_MAX && d->action_name.length <= UINT32_MAX &&
        d->third_text.length <= UINT32_MAX;
}
/* One model's active descriptions at the end of the used part of storage,
 * with the two-string view of the predicates. */
static Sf2AnimResult take_active(const Sf2PerkManager *manager, uint32_t actor,
    const Sf2MoveContextModStorage *storage, size_t used, size_t *count)
{
    size_t room = storage->mod_capacity < storage->active_capacity ?
        storage->mod_capacity : storage->active_capacity;
    if (used && used > room) return SF2_ANIM_RANGE;
    Sf2PerkModDescription *rows = storage->active ? storage->active + used : 0;
    Sf2AnimResult rc = sf2_perk_manager_active_descriptions(manager, actor, rows,
        storage->active_capacity - used, count);
    if (rc != SF2_ANIM_OK) return rc;
    if (*count > storage->mod_capacity - used || *count > UINT32_MAX) return SF2_ANIM_RANGE;
    for (size_t i = 0; i < *count; ++i)
        if (!description_valid(&rows[i])) return SF2_ANIM_ARGUMENT;
    return SF2_ANIM_OK;
}
static void project_mods(const Sf2MoveContextModStorage *storage, size_t first, size_t count)
{
    for (size_t i = first; i < first + count; ++i) {
        const Sf2PerkModDescription *d = &storage->active[i];
        storage->mods[i] = (Sf2MoveMod){
            {d->perk_name.data, (uint32_t)d->perk_name.length},
            {d->action_name.data, (uint32_t)d->action_name.length}};
    }
}
static Sf2AnimResult prepare_fight(Sf2MoveContextFightPrepared *out,
    const Sf2MoveContextModel *m, const Sf2MoveContextModel *enemy,
    const Sf2PerkManager *manager, uint32_t actor, uint32_t enemy_actor,
    const Sf2MoveContextModStorage *storage)
{
    if (!out || !manager || !storage) return SF2_ANIM_ARGUMENT;
    float hp;
    Sf2AnimResult rc = validate_detached(m, enemy, &hp);
    if (rc != SF2_ANIM_OK) return rc;
    if ((storage->mod_capacity && !storage->mods) ||
        storage->mod_capacity > SIZE_MAX / sizeof *storage->mods)
        return SF2_ANIM_ARGUMENT;
    size_t active_count = 0, retired_count = 0, enemy_count = 0;
    rc = take_active(manager, actor, storage, 0, &active_count);
    if (rc != SF2_ANIM_OK) return rc;
    rc = sf2_perk_manager_retired_descriptions(manager, actor, storage->retired,
        storage->retired_capacity, &retired_count);
    if (rc != SF2_ANIM_OK) return rc;
    if (retired_count > UINT32_MAX) return SF2_ANIM_RANGE;
    for (size_t i = 0; i < retired_count; ++i)
        if (!description_valid(&storage->retired[i])) return SF2_ANIM_ARGUMENT;
    if (enemy) {
        rc = take_active(manager, enemy_actor, storage, active_count, &enemy_count);
        if (rc != SF2_ANIM_OK) return rc;
    }
    project_mods(storage, 0, active_count + enemy_count);
    /* 4853d0: replace Me active, then retired; then the Enemy vectors, both
     * from 6fda74 (4a485480, 4a4854a4: the active query twice), or clear them;
     * all BEFORE variables/signs/input publication. Full triples stay
     * available; condition.mods is the existing two-string predicate view. */
    volatile Sf2MoveContextFightPrepared *p = out;
    p->active[0].items = storage->active; p->active[0].count = (uint32_t)active_count;
    p->prepared.condition.mods[0].items = storage->mods;
    p->prepared.condition.mods[0].count = (uint32_t)active_count;
    p->retired[0].items = storage->retired; p->retired[0].count = (uint32_t)retired_count;
    if (enemy) {
        p->active[1].items = p->retired[1].items = storage->active ? storage->active + active_count : 0;
        p->prepared.condition.mods[1].items = storage->mods ? storage->mods + active_count : 0;
    }
    p->active[1].count = p->prepared.condition.mods[1].count = (uint32_t)enemy_count;
    p->retired[1].count = (uint32_t)enemy_count;
    /* Preflight above used the same immutable inputs. No callbacks or
     * allocation occur between that validation and this common path. */
    prepare(&out->prepared, m, enemy, hp);
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_move_context_prepare_fight(Sf2MoveContextFightPrepared *out,
    const Sf2MoveContextModel *m, const Sf2PerkManager *manager,
    uint32_t actor, const Sf2MoveContextModStorage *storage)
{
    return prepare_fight(out, m, 0, manager, actor, 0u, storage);
}
Sf2AnimResult sf2_move_context_prepare_fight_enemy(Sf2MoveContextFightPrepared *out,
    const Sf2MoveContextModel *m, const Sf2PerkManager *manager,
    uint32_t actor, uint32_t enemy_actor, const Sf2MoveContextModStorage *storage)
{
    return prepare_fight(out, m, m ? m->enemy : 0, manager, actor, enemy_actor, storage);
}

_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveContextFightPrepared) == 336, "fight prepared ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveContextModStorage) == 24, "mod storage ARM32");

_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveContextModel) == 140, "context model ARM32");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveContextPrepared) == 304, "prepared context ARM32");
_Static_assert(sizeof(void *) != 4 || offsetof(Sf2MoveContextModel, health_words) == 76, "encoded health fields");
_Static_assert(sizeof(void *) != 4 || offsetof(Sf2MoveContextPrepared, data) == 200, "four animation data slots");
_Static_assert(sizeof(Sf2MoveConditionContext) != 124 || sizeof(void *) != 4 ||
    offsetof(Sf2MoveContextPrepared, key_view) == 124, "existing context retained");
