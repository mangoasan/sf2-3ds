#include "sf2/fight_messages.h"

_Static_assert(sizeof(Sf2FightMessage) == 36, "message layout");
_Static_assert(sizeof(Sf2FightMessages) == 48 + 36 * SF2_FIGHT_MESSAGES_MAX, "messages layout");
_Static_assert(sizeof(Sf2FightMessagePlace) == 16, "place layout");

static float size_of(float value) { return value > 0.0f ? value : -value; }

int sf2_fight_messages_init(Sf2FightMessages *list, uint32_t side, float width, int32_t announcement_time,
                            int32_t combo_time, int32_t combo_hits) {
    if (!list) return 1;
    const Sf2FightMessages zero = {0};
    *list = zero;
    list->side = side ? 1 : -1;
    list->rest = 200.0f + (width * 0.5f - 315.0f);
    list->start = (float)list->side * (200.0f + width * 0.5f);
    list->announcement_time = announcement_time;
    list->combo_time = combo_time;
    list->combo_hits = combo_hits;
    list->combo_limit = combo_time < 0 ? 0 : combo_time;
    return 0;
}

/* 4a3f8854 for a message of 4a3f9f00. */
static Sf2FightMessage *append(Sf2FightMessages *list, uint32_t type) {
    if (list->count >= SF2_FIGHT_MESSAGES_MAX) return 0;
    const Sf2FightMessage *last = list->count ? &list->items[list->count - 1u] : 0;
    const Sf2FightMessage zero = {0};
    Sf2FightMessage *m = &list->items[list->count];
    *m = zero;
    m->x = list->start;
    m->y = last ? last->y - 50.0f : 0.0f;
    m->number_scale = 1.0f;
    m->type = type;
    m->frames = type == SF2_MESSAGE_COMBO ? list->combo_limit : list->announcement_time;
    ++list->count;
    return m;
}

int sf2_fight_messages_add(Sf2FightMessages *list, uint32_t type) {
    if (!list || type > SF2_MESSAGE_SHOCK || type == SF2_MESSAGE_COMBO || type == SF2_MESSAGE_HOT_GROUND) return 1;
    return append(list, type) ? 0 : 1;
}

int sf2_fight_messages_hit(Sf2FightMessages *list, uint32_t shock, uint32_t critical, uint32_t blocked,
                           uint32_t first, uint32_t head) {
    int refused = 0;
    if (shock) refused |= sf2_fight_messages_add(list, SF2_MESSAGE_SHOCK);
    if (critical) refused |= sf2_fight_messages_add(list, SF2_MESSAGE_CRITICAL);
    if (blocked) return refused;
    if (first) refused |= sf2_fight_messages_add(list, SF2_MESSAGE_FIRST_STRIKE);
    if (head) refused |= sf2_fight_messages_add(list, SF2_MESSAGE_HEAD_HIT);
    return refused;
}

int sf2_fight_messages_combo(Sf2FightMessages *list, int32_t hits, int32_t extra) {
    if (!list) return 1;
    list->combo = hits;
    if (hits > 0) list->combo_age = 0;
    if (hits < list->combo_hits) return 0;
    Sf2FightMessage *m = 0;
    for (uint32_t i = 0; i < list->count; ++i)
        if (list->items[i].type == SF2_MESSAGE_COMBO) m = &list->items[i];
    if (!m && !(m = append(list, SF2_MESSAGE_COMBO))) return 1;
    const int32_t stay = (int32_t)((uint32_t)extra + (uint32_t)list->combo_time);
    m->frames = stay < 0 ? 0 : stay;
    m->number = (uint32_t)hits;                         /* 4a3fb5a8 */
    m->changing = 1u;
    m->change = -1;
    if (list->best_combo < hits) list->best_combo = hits;
    return 0;
}

int sf2_fight_messages_hot_ground(Sf2FightMessages *list, int32_t seconds, int32_t time) {
    if (!list || seconds < 0) return 1;
    Sf2FightMessage *m = 0;
    for (uint32_t i = 0; i < list->count; ++i)
        if (list->items[i].type == SF2_MESSAGE_HOT_GROUND) m = &list->items[i];
    if (!m && !(m = append(list, SF2_MESSAGE_HOT_GROUND))) return 1;
    m->frames = time;
    m->number = (uint32_t)seconds;
    m->changing = 1u;
    m->change = -1;
    return 0;
}

void sf2_fight_messages_round(Sf2FightMessages *list) { if (list) list->combo = 0; }

/* 4a3f8650: the old number shrinks by 0.2 a frame, the new one grows. */
static void change_number(Sf2FightMessage *m) {
    if (!m->changing) return;
    const float scale = m->number_scale;
    if (m->change == -1) {
        if (scale > 0.0f) m->number_scale = scale - 0.2f;
        if (scale > 0.0f) return;
        m->change = 1;
        m->shown = m->number;
    }
    if (m->change != 1) return;
    if (scale < 1.0f) m->number_scale = scale + 0.2f;
    if (scale >= 1.0f) m->changing = 0u;
}

/* 4a3f8a60. */
static void move_up(Sf2FightMessages *list) {
    if (!list->count) return;
    uint32_t moving = list->items[0].y < 0.0f;
    for (uint32_t i = 0; i < list->count; ++i) {
        Sf2FightMessage *m = &list->items[i];
        if (!i || !(size_of(m->y) - size_of(list->items[i - 1u].y) > 50.0f)) {
            if (!moving) continue;
        }
        if (m->arrived && m->y + 10.0f < 50.0f) m->y = m->y + 10.0f;
        moving = 1u;
    }
}

void sf2_fight_messages_update(Sf2FightMessages *list) {
    if (!list) return;
    const float step = (float)(list->side * 20);
    uint32_t kept = 0u;
    for (uint32_t i = 0; i < list->count; ++i) {
        Sf2FightMessage *m = &list->items[i];
        uint32_t gone = 0u;
        change_number(m);
        if (m->frames > 0 && size_of(m->x) > size_of(list->rest * (float)list->side)) {
            m->arrived = 0u;
            m->x = m->x - step;
        } else if (m->frames == 0) {
            if (size_of(m->x) < size_of(list->start)) {
                m->arrived = 0u;
                m->x = m->x + step;
            } else {
                gone = 1u;
            }
        } else {
            m->arrived = 1u;
            m->frames -= 1;
        }
        if (gone) continue;
        if (kept != i) list->items[kept] = *m;
        ++kept;
    }
    list->count = kept;
    move_up(list);
    list->finished_combo = 0u;
    if (list->combo > 0) {
        if (list->combo_age < list->combo_limit) {
            ++list->combo_age;
        } else {
            if (list->combo >= list->combo_hits) list->finished_combo = (uint32_t)list->combo;
            list->combo_age = 0;
            list->combo = 0;
        }
    }
}

void sf2_fight_message_place(const Sf2FightMessages *list, uint32_t index, float picture_width, Sf2FightMessagePlace *out) {
    if (!list || !out || index >= list->count) return;
    const Sf2FightMessage *m = &list->items[index];
    const float away = list->side == -1 ? 1.0f : -1.0f;
    out->picture_x = m->x + away * picture_width * 0.5f;
    out->picture_y = m->y + -260.0f;
    out->number_x = m->x + (list->side == -1 ? picture_width + 0.0f : -4.0f - picture_width);
    out->number_y = m->y + -260.0f;
}
