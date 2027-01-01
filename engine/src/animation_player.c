#include "sf2/animation_player.h"
#include <string.h>

_Static_assert(sizeof(Sf2AnimPlayer) == 120, "player control state layout");

Sf2AnimResult sf2_anim_player_begin(Sf2AnimPlayer *p, const Sf2AnimWorking *w,
                                    uint32_t mid, uint32_t looped, uint32_t physics, uint32_t mode)
{
    if (!p || !w || !w->points) return SF2_ANIM_ARGUMENT;
    if (w->frame_count < 3 || !w->node_count || mid > UINT16_MAX ||
        looped > 1 || physics > 1 || mode > 1) return SF2_ANIM_RANGE;
    if (looped && (uint64_t)w->source_first + 2 >= w->frame_count) return SF2_ANIM_UNSUPPORTED;
    memset(p, 0, sizeof(*p));
    p->step.inverse_factor = 1.0f;
    p->step.sample_index = 2000000000;
    p->first_frame = w->source_first; p->last_frame = w->source_last;
    p->phase_counter = -3; p->frame_id = 2000000000;
    p->mid_frames = mid; p->looped = looped; p->physics = physics; p->mode = mode;
    p->playing = 1;
    return SF2_ANIM_OK;
}

static void flush_frame(Sf2AnimPlayer *p)
{
    if (p->frame_changed && p->step.phase_boundary) p->frame_changed = 0;
}

static void update_frame(Sf2AnimPlayer *p)
{
    uint32_t frame = p->physics ? p->working_index :
        p->first_frame + (p->working_index > 2 ? p->working_index - 2 : 0);
    if (frame != p->frame_id) { p->frame_id = frame; p->frame_changed = 1; }
    flush_frame(p);
}

static Sf2AnimResult build_curve(Sf2AnimPlayer *p, const Sf2AnimWorking *w,
                                  Sf2Vec3 *curves, uint32_t factor,
                                  uint32_t a, uint32_t b)
{
    p->phase_counter = 1;
    p->step.timing_factor = factor;
    p->step.inverse_factor = 1.0f / (float)factor;
    p->curve_samples = (p->mid_frames + 1) * factor;
    for (uint32_t i = 0; i < w->node_count; ++i) {
        Sf2AnimResult result = sf2_anim_curve(w->points + (size_t)a * w->node_count + i,
            w->points + (size_t)b * w->node_count + i,
            w->points + (size_t)(b + 1) * w->node_count + i,
            p->curve_samples, curves + (size_t)i * p->curve_samples, p->curve_samples);
        if (result != SF2_ANIM_OK) return result;
    }
    p->step.sample_index = 0;
    return SF2_ANIM_OK;
}

static void finish(Sf2AnimPlayer *p, Sf2AnimWorking *w)
{
    p->playing = 0; p->pending_end = 1; p->ended = 1;
    w->frame_count = 0;
    p->step.sample_index = 2000000000;
}

Sf2AnimResult sf2_anim_player_update_pose(Sf2AnimPlayer *p, Sf2AnimWorking *w,
                                         Sf2SceneNode *nodes, uint32_t node_count,
                                         Sf2Vec3 *curves, size_t capacity,
                                         uint32_t factor, uint32_t skip_shocked)
{
    if (!p || !w || !nodes || !curves) return SF2_ANIM_ARGUMENT;
    if (!factor || p->mid_frames > UINT16_MAX || p->mode > 1 ||
        node_count < w->node_count || !w->node_count) return SF2_ANIM_RANGE;
    uint64_t samples = ((uint64_t)p->mid_frames + 1) * factor;
    if (samples > UINT32_MAX || samples * w->node_count > capacity ||
        samples * w->node_count > SIZE_MAX / sizeof(Sf2Vec3)) return SF2_ANIM_RANGE;
    if (skip_shocked && skip_shocked != SF2_ANIM_SKIP_SHOCKED_BODY) {
        for (uint32_t i = 0; i < w->node_count; ++i)
            if (nodes[i].source_kind == SF2_MACRO_NODE) return SF2_ANIM_UNSUPPORTED;
    }
    /* Validate every possible read before changing counters. Original falls
     * back to frame zero after logging for an invalid loop window. */
    if (p->playing && (!w->points || w->frame_count < 3 ||
        p->working_index >= w->frame_count ||
        (p->looped && (uint64_t)p->first_frame + 2 >= w->frame_count))) return SF2_ANIM_RANGE;
    if (p->curve_samples && (uint64_t)p->curve_samples * w->node_count > capacity) return SF2_ANIM_RANGE;
    p->ended = 0;
    ++p->update_count;
    if (!p->playing) {
        if (p->pending_end) {
            p->working_index += 3;
            update_frame(p);
            p->pending_end = 0;
        }
        return SF2_ANIM_OK;
    }
    if (p->phase_counter == -3) {
        if (!p->groups) p->ticks = 0;
    } else {
        /* Guest integer wrap, without signed C overflow. */
        p->phase_counter = (int32_t)((uint32_t)p->phase_counter + 1u);
    }
    if (p->curve_samples && p->step.sample_index < p->curve_samples) {
        Sf2AnimResult result = sf2_anim_apply_step(nodes, w->node_count, curves,
            p->curve_samples, &p->step, factor, skip_shocked);
        if (result != SF2_ANIM_OK) return result;
        ++p->ticks; flush_frame(p);
        if (!p->mode || p->step.sample_index < p->curve_samples ||
            (uint64_t)p->working_index + 2 < w->frame_count) return SF2_ANIM_OK;
        if (p->looped) {
            result = build_curve(p, w, curves, factor, p->working_index, p->first_frame + 1);
            p->working_index = p->first_frame;
            return result;
        }
        finish(p, w);
        return SF2_ANIM_OK;
    }
    if ((uint64_t)p->working_index + 2 >= w->frame_count) {
        if (p->looped && !p->mode) {
            Sf2AnimResult result = build_curve(p, w, curves, factor, p->working_index, p->first_frame + 1);
            if (result != SF2_ANIM_OK) return result;
            p->working_index = p->first_frame + 1;
            result = sf2_anim_apply_step(nodes, w->node_count, curves, p->curve_samples, &p->step, factor, skip_shocked);
            ++p->ticks;
            return result;
        }
        if (!p->mode) { finish(p, w); return SF2_ANIM_OK; }
        /* Mode +0x7f == 1 without a usable curve still advances counters. */
    } else {
        Sf2AnimResult result = build_curve(p, w, curves, factor, p->working_index, p->working_index + 1);
        if (result != SF2_ANIM_OK) return result;
        result = sf2_anim_apply_step(nodes, w->node_count, curves, p->curve_samples, &p->step, factor, skip_shocked);
        if (result != SF2_ANIM_OK) return result;
    }
    ++p->ticks; ++p->groups; ++p->working_index;
    update_frame(p);
    return SF2_ANIM_OK;
}
