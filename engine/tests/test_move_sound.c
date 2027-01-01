#include "sf2/move_sound.h"
#include "sf2/random.h"

#include <stdio.h>
#include <string.h>

#define CHECK(cond) do { if (!(cond)) { fprintf(stderr, "line %d: %s\n", __LINE__, #cond); return 1; } } while (0)
#define TEXT(s) {s, (uint32_t)sizeof(s) - 1u}

typedef struct { char order[16]; const char *names[16]; float volume; uint32_t looped, count; } Log;

static void heard(void *context, const Sf2MoveSoundCall *call)
{
    Log *log = context;
    log->order[log->count] = call->kind == SF2_MOVE_SOUND_PLAY ? 'p' : 's';
    log->names[log->count++] = call->name->data;
    log->volume = call->volume;
    log->looped = call->looped;
}

static void notified(void *context, Sf2MoveUpdateModel *model, uint32_t channel, Sf2MoveUpdateAction *action,
                     Sf2MoveUpdateModel *target)
{
    Log *log = context;
    (void)model; (void)action; (void)target;
    log->order[log->count] = channel == 17u ? 'z' : '?';
    log->names[log->count++] = "";
}

static Sf2MoveSoundAction sound(uint32_t method, uint32_t kind, uint32_t value, const Sf2MoveText *names, uint32_t count)
{
    Sf2MoveSoundAction a;
    memset(&a, 0, sizeof a);
    a.action.base = (Sf2ActionBase){1u, kind, value};
    a.action.method = method;
    a.names = names;
    a.name_count = count;
    a.volume = 1.0f;
    a.any_voice = 1u;
    return a;
}

int main(void)
{
    static const Sf2MoveText male = TEXT("Male"), female = TEXT("Female"), none = {0, 0u};
    static const Sf2MoveText cry = TEXT("m_pl_attack4"), swish = TEXT("swish5"), loop = TEXT("blizzard_1");
    static const Sf2MoveText hits[3] = {TEXT("hit1"), TEXT("hit2"), TEXT("hit3")};

    Sf2MoveSoundAction voice = sound(SF2_MOVE_ACTION_SOUND, 0u, 2u, &cry, 1u);
    voice.voice = male;
    voice.any_voice = 0u;
    voice.volume = 0.25f;
    voice.looped = 1u;
    CHECK(sf2_move_sound_voice(&voice, &male) && !sf2_move_sound_voice(&voice, &female) && !sf2_move_sound_voice(&voice, &none));
    Sf2MoveSoundAction empty = sound(SF2_MOVE_ACTION_SOUND, 0u, 2u, &cry, 1u);
    empty.any_voice = 0u;                                  /* Voice="" */
    CHECK(sf2_move_sound_voice(&empty, &none) && !sf2_move_sound_voice(&empty, &male));

    /* Leaf bodies: a silent Voice draws nothing and leaves the call. */
    uint32_t state = 1234u, audible = 9u;
    Sf2MoveSoundCall call;
    memset(&call, 0x5a, sizeof call);
    Sf2MoveSoundAction random = sound(SF2_MOVE_ACTION_RANDOM_SOUND, 1u, 7u, hits, 3u);
    random.voice = female;
    random.any_voice = 0u;
    CHECK(sf2_move_sound_resolve(&random, &male, &state, &call, &audible) == SF2_ANIM_OK && !audible && state == 1234u);
    CHECK(sf2_move_sound_resolve(&random, &female, &state, &call, &audible) == SF2_ANIM_OK && audible);
    uint32_t expected = 1234u;
    uint32_t index = sf2_random_scaled(&expected, 3u);
    CHECK(state == expected && call.name == &hits[index] && call.volume == 1.0f && !call.looped);

    /* A draw equal to the count and an empty list are refused before writes. */
    uint32_t edge = 0u;
    for (uint32_t k = 0u; k < 31u; ++k) {                  /* state whose next value is 0x7fffffff */
        uint32_t trial = edge;
        (void)sf2_random_next(&trial);
        if ((trial ^ 0x7fffffffu) & (1u << k)) edge |= 1u << k;
    }
    uint32_t trial = edge;
    CHECK(sf2_random_next(&trial) == 0x7fffffffu);
    uint32_t kept = edge;
    Sf2MoveSoundCall before = call;
    CHECK(sf2_move_sound_resolve(&random, &female, &edge, &call, &audible) == SF2_ANIM_RANGE && edge == kept);
    random.name_count = 0u;
    CHECK(sf2_move_sound_resolve(&random, &female, &edge, &call, &audible) == SF2_ANIM_UNSUPPORTED && edge == kept);
    random.name_count = 3u;
    CHECK(call.name == before.name);
    random.names = 0;
    CHECK(sf2_move_sound_resolve(&random, &female, &edge, &call, &audible) == SF2_ANIM_ARGUMENT);
    random.names = hits;
    CHECK(sf2_move_sound_resolve(&voice, 0, &edge, &call, &audible) == SF2_ANIM_ARGUMENT);

    /* The listener over a whole LowKick-like list: selection order, one
     * sequence with the model notifications, whole-list refusals. */
    Sf2MoveSoundAction whoosh = sound(SF2_MOVE_ACTION_SOUND, 0u, 3u, &swish, 1u);
    Sf2MoveSoundAction stop = sound(SF2_MOVE_ACTION_STOP_SOUND, 0u, 3u, &loop, 1u);
    Sf2MoveUpdateAction zoom = {{1u, 0u, 3u}, SF2_MOVE_ACTION_ZOOM_EFFECT, 1u, 0};
    Sf2MoveUpdateAction create = {{1u, 0u, 3u}, SF2_MOVE_ACTION_CREATE_PLAYER, 2u, 0};
    Sf2MoveUpdateAction *list[] = {&voice.action, &whoosh.action, &zoom, &stop.action, &random.action, &create};
    const Sf2ActionBase bases[] = {voice.action.base, whoosh.action.base, zoom.base, stop.action.base, random.action.base};
    Sf2MoveVoicedModel model;
    memset(&model, 0, sizeof model);
    model.voice = male;
    Log log;
    memset(&log, 0, sizeof log);
    Sf2MoveManager m;
    memset(&m, 0, sizeof m);
    m.random_state = 1234u;
    m.notify = notified;
    m.notify_context = &log;
    const Sf2MoveAudio audio = {heard, &log};
    uint32_t picked[8], count = 0u, ran = 0u;
    Sf2ActionGate gate = {2u, 0u, 0u, 1u, 1u};
    CHECK(sf2_actions_dispatch(&gate, bases, 5u, picked, 8u, &count, 0, 0) == SF2_ANIM_OK && count == 1u);
    CHECK(sf2_move_manager_run_actions(&m, &model.model, list, 5u, picked, count, &audio, &ran) == SF2_ANIM_OK && ran == 1u);
    CHECK(log.count == 1u && log.names[0] == cry.data && log.volume == 0.25f && log.looped == 1u);
    gate = (Sf2ActionGate){2u, 3u, 0u, 1u, 1u};
    CHECK(sf2_actions_dispatch(&gate, bases, 5u, picked, 8u, &count, 0, 0) == SF2_ANIM_OK && count == 3u);
    log.count = 0u;
    CHECK(sf2_move_manager_run_actions(&m, &model.model, list, 5u, picked, count, &audio, 0) == SF2_ANIM_OK);
    CHECK(log.count == 3u && !memcmp(log.order, "pzs", 3u) && log.names[2] == loop.data && m.random_state == 1234u);
    log.count = 0u;
    CHECK(sf2_move_manager_run_actions(&m, &model.model, list, 6u, 0, 0u, &audio, &ran) == SF2_ANIM_UNSUPPORTED);
    CHECK(sf2_move_manager_run_actions(&m, &model.model, list, 5u, 0, 0u, 0, &ran) == SF2_ANIM_UNSUPPORTED);
    picked[0] = 5u;
    CHECK(sf2_move_manager_run_actions(&m, &model.model, list, 5u, picked, 1u, &audio, &ran) == SF2_ANIM_RANGE);
    CHECK(sf2_move_manager_run_actions(&m, 0, list, 5u, 0, 0u, &audio, &ran) == SF2_ANIM_ARGUMENT);
    CHECK(!log.count && m.random_state == 1234u && ran == 1u);
    model.voice = female;
    m.notify = 0;
    CHECK(sf2_move_manager_run_actions(&m, &model.model, list, 5u, 0, 0u, &audio, &ran) == SF2_ANIM_OK && ran == 5u);
    CHECK(log.count == 3u && !memcmp(log.order, "psp", 3u) && log.names[0] == swish.data && m.random_state == expected);

    /* A draw past the second list refuses the first one too. */
    Sf2MoveUpdateAction *two[] = {&whoosh.action, &random.action};
    m.random_state = kept;
    log.count = 0u;
    CHECK(sf2_move_manager_run_actions(&m, &model.model, two, 2u, 0, 0u, &audio, 0) == SF2_ANIM_RANGE);
    CHECK(!log.count && m.random_state == kept);
    const Sf2MoveAudio muted = {0, 0};
    m.random_state = 1234u;
    CHECK(sf2_move_manager_run_actions(&m, &model.model, two, 2u, 0, 0u, &muted, 0) == SF2_ANIM_OK && m.random_state == expected);

    puts("test_move_sound: PASS");
    return 0;
}
