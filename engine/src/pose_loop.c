#include "sf2/pose_loop.h"
#include "sf2/rotation.h"

#include <string.h>

_Static_assert(sizeof(Sf2AnimPlayer) == 120, "player layout");
_Static_assert(sizeof(Sf2AnimWall) == 36, "wall layout");
_Static_assert(sizeof(Sf2PoseLoop) == 208, "pose loop control layout");

static void emit_event(
    const Sf2PoseObserver *observer,
    Sf2PoseLoop *loop,
    uint32_t channel,
    uint32_t payload_index,
    const uint32_t *action_indices,
    uint32_t action_count)
{
    if (observer && observer->on_event) {
        observer->on_event(observer->context, loop, channel, payload_index,
                           action_indices, action_count);
    }
}

/* 0x4a44f5a0 and, for a Move with a <Rotation>, 0x4a44f454 behind its points: every node that the step has moved turns around the place one of
 * them has now, by the angle times the facing (+0x54). */
static Sf2AnimResult apply_step(const Sf2PoseLoop *loop, Sf2SceneNode *nodes, uint32_t node_count, const Sf2Vec3 *curves, uint32_t samples,
                                Sf2AnimStep *step, uint32_t current_factor, uint32_t skip_shocked)
{
    const uint32_t turns = step->turn != 0;
    if (turns && step->turn_node >= node_count) return SF2_ANIM_RANGE;
    const Sf2AnimResult rc = sf2_anim_apply_step(nodes, node_count, curves, samples, step, current_factor, skip_shocked);
    if (rc != SF2_ANIM_OK || !turns) return rc;
    const Sf2Vec3 pivot = nodes[step->turn_node].position;
    const float degrees = (float)step->turn * (float)(int32_t)(int8_t)(uint8_t)(uint32_t)loop->wall.facing;
    for (uint32_t i = 0u; i < node_count; ++i)
        if (!skip_shocked || !nodes[i].flags[8]) (void)sf2_vec3_rotate_xy(&nodes[i].position, degrees, &pivot);
    return SF2_ANIM_OK;
}

static uint32_t compute_source_frame(const Sf2AnimPlayer *p)
{
    if (p->physics) return p->working_index;
    return p->first_frame + (p->working_index > 2u ? p->working_index - 2u : 0u);
}

static int part_matches_edge(
    const char *part,
    size_t part_len,
    const char *edge,
    size_t edge_len,
    uint32_t mirrored)
{
    if (part_len != edge_len) return 0;
    for (size_t i = 0; i < part_len; ++i) {
        char c = part[i];
        if (mirrored && part_len >= 2u && i == part_len - 1u && part[part_len - 2u] == '_') {
            if (c == '1') c = '2';
            else if (c == '2') c = '1';
        }
        if (c != edge[i]) return 0;
    }
    return 1;
}

Sf2AnimResult sf2_pose_loop_bind_attack_edges(
    const Sf2Attacks *attacks,
    uint32_t attack_index,
    const Sf2ModelRuntime *model,
    uint32_t mirrored,
    uint32_t *output,
    size_t capacity,
    size_t *count)
{
    if (!attacks || !attacks->data || !model || !model->asset || !count || (!output && capacity))
        return SF2_ANIM_ARGUMENT;
    if (mirrored > 1u || *count > capacity || (model->edge_count && !model->edges))
        return SF2_ANIM_RANGE;

    Sf2Attack attack;
    Sf2AnimResult r = sf2_attack_at(attacks, attack_index, &attack);
    if (r != SF2_ANIM_OK) return r;

    for (uint32_t j = 0; j < model->edge_count; ++j) {
        const char *ename = NULL;
        size_t elen = 0;
        if (sf2_model_scene_text(model->asset, model->edges[j].name, &ename, &elen) != SF2_SCENE_OK)
            return SF2_ANIM_FORMAT;
    }

    size_t base = *count;
    size_t needed = base;
    for (unsigned pass = 0; pass < 2u; ++pass) {
        size_t next = base;
        for (uint32_t i = 0; i < attack.parts.count; ++i) {
            Sf2SceneText part_text;
            r = sf2_attack_name_at(attacks, attack.parts.first + i, &part_text);
            if (r != SF2_ANIM_OK) return r;
            const char *pname = NULL;
            size_t plen = 0;
            r = sf2_attack_text(attacks, part_text, &pname, &plen);
            if (r != SF2_ANIM_OK) return r;
            for (uint32_t j = 0; j < model->edge_count; ++j) {
                const char *ename = NULL;
                size_t elen = 0;
                if (sf2_model_scene_text(model->asset, model->edges[j].name, &ename, &elen) != SF2_SCENE_OK)
                    return SF2_ANIM_FORMAT;
                if (part_matches_edge(pname, plen, ename, elen, mirrored)) {
                    if (next == SIZE_MAX) return SF2_ANIM_RANGE;
                    if (pass) output[next] = j;
                    ++next;
                    break;
                }
            }
        }
        if (!pass) {
            needed = next;
            if (needed > capacity) return SF2_ANIM_RANGE;
        }
    }
    *count = needed;
    return SF2_ANIM_OK;
}

static Sf2AnimResult dispatch_intervals(
    Sf2PoseLoop *loop,
    const Sf2PoseMove *move,
    const Sf2PoseModelView *model,
    Sf2PoseBuffers *buffers,
    const Sf2PoseObserver *observer)
{
    if (!move) return SF2_ANIM_OK;
    if (!buffers) return SF2_ANIM_ARGUMENT;
    if (loop->suppressed_count > SF2_POSE_MAX_SUPPRESSED) return SF2_ANIM_RANGE;

    loop->attacking_count = 0;
    const uint32_t frame = compute_source_frame(&loop->player);

    uint32_t active_n = 0;
    uint32_t ending_n = 0;
    Sf2AnimResult r = sf2_intervals_select(
        move->intervals, move->interval_count,
        move->first_frame, move->last_frame, frame,
        loop->suppressed_types, loop->suppressed_count,
        buffers->active_intervals, buffers->active_capacity, &active_n,
        buffers->ending_intervals, buffers->ending_capacity, &ending_n);
    if (r != SF2_ANIM_OK) return r;

    loop->active_count = active_n;
    loop->ending_count = ending_n;

    for (uint32_t i = 0; i < loop->active_count; ++i) {
        const uint32_t idx = buffers->active_intervals[i];
        const Sf2Interval *iv = move->intervals + idx;
        if (iv->type == SF2_INTERVAL_ATTACK &&
            move->attacks && move->interval_attack_index &&
            move->interval_attack_index[idx] != SF2_ATTACK_NOT_FOUND &&
            model && model->runtime) {
            size_t count = loop->attacking_count;
            r = sf2_pose_loop_bind_attack_edges(
                move->attacks, move->interval_attack_index[idx],
                model->runtime, loop->mirrored,
                buffers->attacking_edges, buffers->attacking_capacity, &count);
            if (r != SF2_ANIM_OK) return r;
            loop->attacking_count = (uint32_t)count;
        }
        int32_t start = (int32_t)loop->player.first_frame;
        if (start < iv->start) start = iv->start;
        if ((uint32_t)start == frame) {
            emit_event(observer, loop, SF2_POSE_EVENT_INTERVAL_START, idx, NULL, 0);
        }
    }

    for (uint32_t i = 0; i < loop->ending_count; ++i) {
        emit_event(observer, loop, SF2_POSE_EVENT_INTERVAL_END,
                   buffers->ending_intervals[i], NULL, 0);
    }

    return SF2_ANIM_OK;
}

static Sf2AnimResult dispatch_actions(
    Sf2PoseLoop *loop,
    const Sf2PoseMove *move,
    Sf2PoseBuffers *buffers,
    const Sf2PoseObserver *observer)
{
    if (!loop->player.frame_changed || !loop->player.step.phase_boundary)
        return SF2_ANIM_OK;
    if (!move) return SF2_ANIM_ARGUMENT;
    if (move->action_count && !move->actions) return SF2_ANIM_ARGUMENT;
    if (move->action_count && !buffers) return SF2_ANIM_ARGUMENT;

    const uint32_t frame = compute_source_frame(&loop->player);
    uint32_t needed = 0;
    for (uint32_t i = 0; i < move->action_count; ++i) {
        needed += sf2_action_matches_frame(move->actions + i, frame);
    }
    if (needed > 0u) {
        if (!buffers || !buffers->action_scratch) return SF2_ANIM_ARGUMENT;
        if (needed > buffers->action_capacity) return SF2_ANIM_RANGE;
    }

    /* Clear +0x52 BEFORE predicate/notify (exact FUN_4a44eff8 line 20). */
    loop->player.frame_changed = 0;

    if (needed > 0u) {
        uint32_t selected = 0;
        for (uint32_t i = 0; i < move->action_count; ++i) {
            if (sf2_action_matches_frame(move->actions + i, frame)) {
                buffers->action_scratch[selected++] = i;
            }
        }
        emit_event(observer, loop, SF2_POSE_EVENT_ACTIONS, 0,
                   buffers->action_scratch, selected);
    }
    return SF2_ANIM_OK;
}

static Sf2AnimResult update_frame_and_dispatch(
    Sf2PoseLoop *loop,
    const Sf2PoseMove *move,
    const Sf2PoseModelView *model,
    Sf2PoseBuffers *buffers,
    const Sf2PoseObserver *observer)
{
    if (move) {
        const uint32_t frame = compute_source_frame(&loop->player);
        if (loop->player.frame_id != frame) {
            loop->player.frame_id = frame;
            Sf2AnimResult r = dispatch_intervals(loop, move, model, buffers, observer);
            if (r != SF2_ANIM_OK) return r;
            loop->player.frame_changed = 1;
        }
    }
    return dispatch_actions(loop, move, buffers, observer);
}

static Sf2AnimResult build_curve(
    Sf2AnimPlayer *p,
    const Sf2AnimWorking *w,
    Sf2Vec3 *curves,
    uint32_t factor,
    uint32_t a,
    uint32_t b)
{
    p->phase_counter = 1;
    p->step.timing_factor = factor;
    p->step.inverse_factor = 1.0f / (float)factor;
    p->curve_samples = (p->mid_frames + 1u) * factor;
    for (uint32_t i = 0; i < w->node_count; ++i) {
        Sf2AnimResult result = sf2_anim_curve(
            w->points + (size_t)a * w->node_count + i,
            w->points + (size_t)b * w->node_count + i,
            w->points + (size_t)(b + 1u) * w->node_count + i,
            p->curve_samples,
            curves + (size_t)i * p->curve_samples,
            p->curve_samples);
        if (result != SF2_ANIM_OK) return result;
    }
    p->step.sample_index = 0;
    return SF2_ANIM_OK;
}

static void finish_move(
    Sf2PoseLoop *loop,
    Sf2AnimWorking *working,
    const Sf2PoseBuffers *buffers,
    const Sf2PoseObserver *observer)
{
    loop->player.playing = 0;
    working->frame_count = 0;
    loop->player.step.sample_index = 2000000000u;

    /* FUN_4a44f800 lines 107-120 / 165-177: only when mode == 0 does end-of-Move
     * emit channel 3 for every active interval and clear attacking edges. */
    if (loop->player.mode == 0u) {
        if (buffers && buffers->active_intervals) {
            for (uint32_t i = 0; i < loop->active_count; ++i) {
                emit_event(observer, loop, SF2_POSE_EVENT_INTERVAL_END,
                           buffers->active_intervals[i], NULL, 0);
            }
        }
        loop->attacking_count = 0;
    }

    loop->player.ended = 1;
    emit_event(observer, loop, SF2_POSE_EVENT_ANIMATION_END, 0, NULL, 0);
    loop->player.playing = 0;
    loop->player.pending_end = 1;
}

Sf2AnimResult sf2_pose_loop_begin(
    Sf2PoseLoop *loop,
    const Sf2AnimWorking *working,
    const Sf2PoseBeginConfig *config)
{
    if (!loop || !working || !config) return SF2_ANIM_ARGUMENT;
    if (config->mirrored > 1u || config->suppressed_count > SF2_POSE_MAX_SUPPRESSED)
        return SF2_ANIM_RANGE;
    if (config->suppressed_count && !config->suppressed_types) return SF2_ANIM_ARGUMENT;

    Sf2AnimPlayer player;
    Sf2AnimResult r = sf2_anim_player_begin(
        &player, working, config->mid_frames, config->looped,
        config->physics, config->mode);
    if (r != SF2_ANIM_OK) return r;

    memset(loop, 0, sizeof(*loop));
    loop->player = player;
    loop->wall = config->wall;
    loop->wall.shift = 0.0f;
    loop->mirrored = config->mirrored;
    loop->suppressed_count = config->suppressed_count;
    for (uint32_t i = 0; i < config->suppressed_count; ++i) {
        loop->suppressed_types[i] = config->suppressed_types[i];
    }
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_pose_loop_end_mode_intervals(
    Sf2PoseLoop *loop,
    const Sf2PoseBuffers *buffers,
    const Sf2PoseObserver *observer)
{
    if (!loop) return SF2_ANIM_ARGUMENT;
    if (loop->player.mode == 0u) return SF2_ANIM_OK;
    if (loop->active_count && (!buffers || !buffers->active_intervals ||
                               loop->active_count > buffers->active_capacity))
        return SF2_ANIM_RANGE;

    for (uint32_t i = 0; i < loop->active_count; ++i) {
        emit_event(observer, loop, SF2_POSE_EVENT_INTERVAL_END,
                   buffers->active_intervals[i], NULL, 0);
    }
    loop->attacking_count = 0;
    return SF2_ANIM_OK;
}

Sf2AnimResult sf2_pose_loop_update(
    Sf2PoseLoop *loop,
    Sf2AnimWorking *working,
    Sf2SceneNode *nodes,
    uint32_t node_count,
    Sf2Vec3 *curves,
    size_t curve_capacity,
    uint32_t current_factor,
    uint32_t skip_shocked,
    const Sf2PoseMove *move,
    const Sf2PoseModelView *model,
    Sf2PoseBuffers *buffers,
    const Sf2PoseObserver *observer)
{
    if (!loop || !working || !nodes || !curves) return SF2_ANIM_ARGUMENT;
    Sf2AnimPlayer *p = &loop->player;
    if (!current_factor || p->mid_frames > UINT16_MAX || p->mode > 1u ||
        loop->mirrored > 1u || loop->suppressed_count > SF2_POSE_MAX_SUPPRESSED ||
        node_count < working->node_count || !working->node_count)
        return SF2_ANIM_RANGE;
    if (buffers && loop->active_count > buffers->active_capacity) return SF2_ANIM_RANGE;

    uint64_t samples = ((uint64_t)p->mid_frames + 1u) * current_factor;
    if (samples > UINT32_MAX || samples * working->node_count > curve_capacity ||
        samples * working->node_count > SIZE_MAX / sizeof(Sf2Vec3))
        return SF2_ANIM_RANGE;

    if (skip_shocked && skip_shocked != SF2_ANIM_SKIP_SHOCKED_BODY) {
        for (uint32_t i = 0; i < working->node_count; ++i) {
            if (nodes[i].source_kind == SF2_MACRO_NODE) return SF2_ANIM_UNSUPPORTED;
        }
    }

    uint32_t wall_pivot = 0;
    if (model) {
        if (model->wall_pivot != SF2_MODEL_NODE_NONE) {
            wall_pivot = model->wall_pivot;
        } else if (model->runtime && model->runtime->primary_node != SF2_MODEL_NODE_NONE) {
            wall_pivot = model->runtime->primary_node;
        }
    }

    if (p->playing) {
        if (!working->points || working->frame_count < 3u ||
            p->working_index >= working->frame_count ||
            wall_pivot >= working->node_count ||
            (p->looped && (uint64_t)p->first_frame + 2u >= working->frame_count))
            return SF2_ANIM_RANGE;
    }
    if (p->curve_samples && (uint64_t)p->curve_samples * working->node_count > curve_capacity)
        return SF2_ANIM_RANGE;

    p->ended = 0;
    ++p->update_count;

    if (!p->playing) {
        if (!p->pending_end) return SF2_ANIM_OK;
        if (!move) return SF2_ANIM_OK;
        p->working_index += 3u;
        Sf2AnimResult r = update_frame_and_dispatch(loop, move, model, buffers, observer);
        if (r != SF2_ANIM_OK) return r;
        p->pending_end = 0;
        return SF2_ANIM_OK;
    }

    if (p->phase_counter == -3) {
        if (!p->groups) p->ticks = 0;
    } else {
        p->phase_counter = (int32_t)((uint32_t)p->phase_counter + 1u);
    }

    /* FUN_4a44e874: wall repulsion before checking/building curves. */
    Sf2AnimResult wr = sf2_anim_correct_walls(working, p->working_index, wall_pivot, &loop->wall);
    if (wr != SF2_ANIM_OK) return wr;

    if (p->curve_samples && p->step.sample_index < p->curve_samples) {
        Sf2AnimResult r = apply_step(loop,
            nodes, working->node_count, curves,
            p->curve_samples, &p->step, current_factor, skip_shocked);
        if (r != SF2_ANIM_OK) return r;
        ++p->ticks;
        r = dispatch_actions(loop, move, buffers, observer);
        if (r != SF2_ANIM_OK) return r;
        if (!p->mode ||
            (p->curve_samples && p->step.sample_index < p->curve_samples) ||
            (uint64_t)p->working_index + 2u < working->frame_count)
            return SF2_ANIM_OK;
        if (p->looped) {
            if ((uint64_t)p->first_frame + 2u >= working->frame_count) return SF2_ANIM_RANGE;
            r = build_curve(p, working, curves, current_factor, p->working_index, p->first_frame + 1u);
            p->working_index = p->first_frame;
            return r;
        }
        finish_move(loop, working, buffers, observer);
        return SF2_ANIM_OK;
    }

    if ((uint64_t)p->working_index + 2u >= working->frame_count) {
        if (p->looped && !p->mode) {
            Sf2AnimResult r = build_curve(
                p, working, curves, current_factor, p->working_index, p->first_frame + 1u);
            if (r != SF2_ANIM_OK) return r;
            p->working_index = p->first_frame + 1u;
            r = apply_step(loop,
                nodes, working->node_count, curves,
                p->curve_samples, &p->step, current_factor, skip_shocked);
            ++p->ticks;
            return r;
        }
        if (!p->mode) {
            finish_move(loop, working, buffers, observer);
            return SF2_ANIM_OK;
        }
        /* mode == 1 without a usable curve still advances counters & dispatches. */
    } else {
        Sf2AnimResult r = build_curve(
            p, working, curves, current_factor, p->working_index, p->working_index + 1u);
        if (r != SF2_ANIM_OK) return r;
        r = apply_step(loop,
            nodes, working->node_count, curves,
            p->curve_samples, &p->step, current_factor, skip_shocked);
        if (r != SF2_ANIM_OK) return r;
    }

    ++p->ticks;
    ++p->groups;
    ++p->working_index;
    return update_frame_and_dispatch(loop, move, model, buffers, observer);
}

Sf2AnimResult sf2_pose_loop_update_physics_frame(
    Sf2PoseLoop *loop,
    const Sf2PoseMove *move,
    const Sf2PoseModelView *model,
    Sf2PoseBuffers *buffers,
    const Sf2PoseObserver *observer)
{
    if (!loop) return SF2_ANIM_ARGUMENT;
    if (loop->mirrored > 1u || loop->suppressed_count > SF2_POSE_MAX_SUPPRESSED)
        return SF2_ANIM_RANGE;
    if (buffers && loop->active_count > buffers->active_capacity)
        return SF2_ANIM_RANGE;

    ++loop->player.groups;
    ++loop->player.working_index;
    return update_frame_and_dispatch(loop, move, model, buffers, observer);
}
