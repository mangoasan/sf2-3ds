#ifndef SF2_FIGHT_CYCLE_H
#define SF2_FIGHT_CYCLE_H

#include "sf2/fight_contact.h"
#include "sf2/model_play.h"
#include "sf2/model_scene.h"
#include "sf2/move_points.h"
#include "sf2/move_registration.h"
#include "sf2/move_sound.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38 fight cycle: live models joined with the MoveManager.
 *
 *   0x4a4165f4  Fight update, entry .. return of 0x4a489fa0
 *     for (m : Fight+0x234) 0x4a49b21c(m);
 *     for (m : Fight+0x240) 0x4a49b21c(m), moved to +0x234;      newborn, open
 *     if (!paused) { 0x4a409260 hits; 0x4a486d88 contexts; 0x4a4954dc AI }
 *     0x4a489fa0(Fight+0x140);
 *
 *   0x4a49b21c  ModelObject update, entry .. return
 *     0x4a494c18, prelude, pose loop, controller     sf2_model_update_frame
 *     0x4a49f8e8 physics, 0x4a49c714 center of mass, 0x4a49d624 MacroNodes
 *     channel 4 -> EveryFrame
 *
 * So a Move chosen by the manager in frame N is loaded at the start of frame
 * N + 1, its frame Actions run inside the model update, before the Strike
 * and Trigger Actions and before the selection of that frame, and events
 * posted by the pose loop are dispatched in the same frame.
 *
 * Listeners between ModelAnimation, ModelController, ModelObject and manager:
 *   play 0x4a494548            +0x62c+0x20 = 0; AnimationStart
 *   end 0x4a4944b0             +0x230 if Move+0x9b; tracker 0x4a49fd08;
 *                              AnimationEnd
 *   interval start 0x4a4940a0  IntervalStart
 *   interval end 0x4a494194    IntervalEnd; a name of the TacticsSettings
 *                              <Random> table draws the AI delay +0x664 from
 *                              the generator of the Move selector, for the
 *                              player's model too; an interval named
 *                              Uninterrupt counts a use (0x4a4a0598)
 *   frame Actions 0x4a49446c   sf2_move_manager_run_actions
 *   keys 0x4a494078/0x4a49408c KeyPressed, KeyReleased
 *
 * The enemy relation +0x1e4 and the search for hits: sf2_fight_frame_enemies.
 * Absent: what a hit does (0x4a499d68), the AI, the combo timer +0x690, +0x5b8, the fades +0x721..+0x724, regeneration 0x4a4955b8.
 * Refused: physics Moves chosen through +0x218 (0x4a4950d4), the idle start
 * 0x4a49aff0, newborn models, two Moves started at once for the round stage
 * of the Fight (0x4a40b66c, recentering). */

/* TacticsSettings <Random><Delays><Delay>. ARM32: 16 bytes. */
typedef struct {
    Sf2MoveText animation;      /* compared with the Move names +0xa8 */
    uint32_t min, max;
} Sf2FightDelay;

/* 0x4a6aef10. ARM32: 16 bytes. */
typedef struct {
    const Sf2MoveText *intervals;   /* <Intervals> */
    uint32_t interval_count;
    const Sf2FightDelay *delays;
    uint32_t delay_count;
} Sf2FightDelays;

/* One loaded Move. Sf2ModelAnimationMove.id of update->select.play is its
 * number in Sf2Fight.moves + 1. ARM32: 48 bytes. */
typedef struct {
    const Sf2MoveUpdateMove *update;
    const Sf2PoseMove *pose;                /* interval and Action order of update */
    const Sf2MoveLiveInterval *intervals;   /* names and types, pose order */
    const Sf2MoveAlignNodes *nodes;         /* node words read at each start; may be NULL */
    Sf2MoveTextList names;                  /* +0xa8 */
    Sf2MoveText mirror_node;                /* +0x150 */
    Sf2MoveText shift_node;                 /* MoveInfo +0xa0, empty = none */
    uint32_t round_stage;                   /* +0x14c */
    uint8_t byte_9b;                        /* +0x9b */
    uint8_t no_mirror_node;                 /* +0x168 */
    int8_t rotation;                        /* +0x144, <Rotation Angle>: whole degrees, as every Move of the game has them */
    uint8_t reserved;
} Sf2FightMove;

/* +0xf4, the <Position> of a <Rotation>: the same node of Me in all five Moves that have one (tools/sf2_fight_pack.py refuses another). */
#define SF2_FIGHT_ROTATION_NODE "Ranged-Node2_1"

/* Caller-owned buffers of one model. ARM32: 40 bytes. */
typedef struct {
    Sf2Vec3 *working;           /* (frames + 2) * nodes of the longest Move */
    size_t working_capacity;
    Sf2Vec3 *curves;            /* (MidFrames + 1) * factor * nodes */
    size_t curve_capacity;
    uint32_t *active, *ending, *edges, *actions;
    Sf2MoveLiveInterval *live;  /* list_capacity entries */
    uint32_t list_capacity;     /* of each of the five lists */
} Sf2FightModelStorage;

/* ModelObject with its live members. It holds pointers into itself: do not
 * move it after sf2_fight_model_init. move stays first: producer, dispatch,
 * owner, voice, event_other and tracker_own are set by the caller, the
 * select pointers and current_move by this module. */
typedef struct {
    Sf2MoveVoicedModel move;
    Sf2MoveSelectState select;          /* +0x218.. */
    Sf2ModelUpdateState state;          /* +0x708.., prelude, gates */
    Sf2ModelAnimation animation;        /* +0x630 */
    Sf2AnimWorking working;
    Sf2ModelAnimationScene scene;       /* enemy and parent views: caller */
    Sf2ModelPlayTarget target;
    Sf2PoseModelView view;
    Sf2PoseBuffers buffers;
    Sf2PoseObserver observer;
    Sf2ModelAnimationMove play_fields;  /* the Move being started, with the */
    Sf2AnimAlignSpec play_align;        /* nodes of this model's scene */
    Sf2ModelPlayMove play;
    Sf2FightModelStorage storage;
    Sf2ModelRuntime *runtime;           /* +0x3f8 */
    const Sf2MovePointScene *points;    /* view of the same runtime */
    Sf2ModelPhysics physics;            /* +0x628 */
    const Sf2FightMove *current;        /* ModelAnimation +0x20 */
    int32_t delay;                      /* +0x664 */
    uint32_t hits;                      /* +0x71c */
    uint32_t member_word_20;            /* *(+0x62c)+0x20: interval + 1 of the spent Attack */
    uint8_t ended_9b;                   /* +0x230 */
    uint8_t reserved[3];
} Sf2FightModel;

struct Sf2FightChildren;

/* Everything is borrowed. ARM32: 48 bytes. */
typedef struct {
    Sf2MoveManager *manager;
    const Sf2PerkManager *perks;
    const Sf2MoveAudio *audio;          /* required */
    const Sf2FightDelays *delays;       /* required */
    Sf2FightModel *const *models;       /* +0x234 */
    uint32_t model_count;
    const Sf2FightMove *moves;
    uint32_t move_count;
    uint32_t round_stage;               /* +0x134 */
    uint32_t frame_time_bits;           /* *(0x4a6b1db0()+4) */
    uint32_t factor;                    /* 0x4a8f414c */
    struct Sf2FightChildren *children;  /* fight_child.h; NULL: CreatePlayer is refused */
} Sf2Fight;

/* The constructors 0x4a49b8d8, 0x4a44ce20, 0x4a49f374, 0x4a48a124 for a model
 * whose runtime, points and input exist. physics supplies Gravitation,
 * FrictionForce, IterativeProcess and time_scale. Clears everything but
 * model->move, whose producer.owner must be set: the context source of the
 * owner (Move names, intervals, signs, pivot, physics) is borrowed from this
 * model from now on and refreshed by every update. child is +0x620 != NULL.
 * The model starts without a Move, the gates open. */
Sf2AnimResult sf2_fight_model_init(Sf2FightModel *model, const Sf2FightModelStorage *storage,
    Sf2ModelRuntime *runtime, const Sf2MovePointScene *points, Sf2InputHistory *input,
    const Sf2ModelPhysics *physics, uint32_t child);

/* Ring edges and the wall margins +0xd0/+0xd4: 100 and 30 for a fighter, 0
 * and 0 for a child (0x4a40a448). ARM32/native: 16 bytes. */
typedef struct {
    float left, right;
    int32_t margin_d0, margin_d4;
} Sf2FightRing;

/* 0x4a495164. */
void sf2_fight_model_set_ring(Sf2FightModel *model, const Sf2FightRing *ring);

/* 0x4a494ab8: a Move to load at the start of the next frame. */
Sf2AnimResult sf2_fight_model_set_pending(const Sf2Fight *fight, Sf2FightModel *model,
    uint32_t move, uint32_t sign, uint32_t resume, int32_t frame);

/* 0x4a48d354 / 0x4a48c9d4 with the listeners of the controller: a press or a
 * release that the history accepts is posted as KeyPressed / KeyReleased. */
Sf2AnimResult sf2_fight_model_input(const Sf2Fight *fight, Sf2FightModel *model,
    uint32_t button, uint32_t pressed);

/* For the numbers on the screen of the application. With a clock the time of the bodies (4a49b324..4a49b338: physics, centre of mass,
 * macro nodes) is added to body. Nothing in the fight reads this. */
typedef struct { uint32_t (*clock)(void); uint32_t body; } Sf2FightMeter;
extern Sf2FightMeter sf2_fight_meter;

/* 0x4a49b21c from entry to return. SF2_ANIM_UNSUPPORTED or _ARGUMENT from
 * sf2_model_update_frame leave the model unchanged. A refusal inside a
 * listener (an unported frame Action, a full event pool) is returned after
 * the pose loop; the frame is then lost and must not be repeated. result is
 * optional. */
Sf2AnimResult sf2_fight_model_update(const Sf2Fight *fight, Sf2FightModel *model,
    Sf2ModelUpdateResult *result);

/* 0x4a4165f4 from entry to the return of 0x4a489fa0: every model, then
 * sf2_move_manager_update_audio. results and stats as there. The first error
 * ends the frame, which is then lost. */
Sf2AnimResult sf2_fight_frame(const Sf2Fight *fight, Sf2MoveUpdateResult *results,
    Sf2MoveUpdateStats *stats);

/* A touch found by 0x4a409260, at the call of 0x4a499d68. ARM32/native: 48. */
typedef struct {
    uint32_t attacker, target;  /* numbers in Sf2Fight.models */
    uint32_t interval;          /* live Attack of the attacker's current Move */
    uint32_t ignored;           /* 1: the second touch of a frame, see below */
    Sf2HitContact place;        /* *(attacker+0x62c) */
} Sf2FightContact;

typedef void (*Sf2FightContactNotify)(void *context, const Sf2FightContact *contact);

/* What +0x1e4, +0x150 and ModelAnimation+0x48 (0x4a49a1c4) add to a fight.
 * The caller links the models itself, as 0x4a40d1b4 does after the sets are
 * built and before the registration: owner->model.enemy and event_other of
 * both. One entry of trackers and views per Sf2Fight.models; views are filled
 * here before a Move starts.
 *
 * hit stands at 0x4a499d68, the consequences of a hit, which are not ported:
 * it is told where the hit landed and the fight goes on as if that function
 * had returned at once. With a NULL hit such a frame is refused.
 * ARM32: 28 bytes. */
typedef struct {
    Sf2MoveEnemies move;
    Sf2AnimActorView *views;
    uint32_t frame;             /* Fight +0x224, advanced by the caller after each frame */
    Sf2FightContactNotify hit;
    void *hit_context;
} Sf2FightEnemies;

/* 0x4a4165f4 with the relation:
 *   - a Move may align to the enemy and turn to it;
 *   - a started Move clears the enemy's AI delay +0x664 (0x4a494548);
 *   - an ended Move or Uninterrupt is also recorded for the enemy's AI
 *     (+0x638 +0x4), before the own list;
 *   - 0x4a409260 between the model updates and the manager: every model, from
 *     the last one when frame is odd; the first live Attack of a Move touches
 *     once, not through a live Invulnerable it does not ignore. Only the first
 *     touch of a frame is a hit; a second one is spent without effect.
 * enemies NULL is sf2_fight_frame. */
Sf2AnimResult sf2_fight_frame_enemies(const Sf2Fight *fight, const Sf2FightEnemies *enemies,
    Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats);

/* The same frame with the consequences of a hit (fight_hit.h). hits NULL is
 * sf2_fight_frame_enemies; otherwise
 *   - a touch runs 0x4a499d68 whole, then enemies->hit if there is one;
 *   - Moves with physics start (0x4a4950d4) and a falling fighter is pushed;
 *   - the repeats of a Move are aged by the hits received (0x4a4a0598);
 *   - the combo timer +0x690 runs at the end of every model update;
 *   - HitEffect Actions are told to hits->effect. */
struct Sf2FightHits;
Sf2AnimResult sf2_fight_frame_hits(const Sf2Fight *fight, const Sf2FightEnemies *enemies,
    struct Sf2FightHits *hits, Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats);

/* The same frame inside a round (fight_round.h), which calls it: the round
 * hears of intervals, started and ended Moves before the MoveManager does, two
 * Moves started for its stage are brought under the camera, slow motion begins
 * after the models, and a round that is over looks for no hits. round NULL is
 * sf2_fight_frame_hits. */
struct Sf2FightRound;
Sf2AnimResult sf2_fight_frame_rounds(const Sf2Fight *fight, const Sf2FightEnemies *enemies, struct Sf2FightHits *hits,
    struct Sf2FightRound *round, Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats);

/* The same frame with brains (fight_ai.h): they hear of started Moves, decide
 * behind the hits (0x4a4954dc) and choose in the selection. hits is required;
 * ai NULL is sf2_fight_frame_rounds. */
struct Sf2FightAi;
Sf2AnimResult sf2_fight_frame_ai(const Sf2Fight *fight, const Sf2FightEnemies *enemies, struct Sf2FightHits *hits,
    struct Sf2FightRound *round, struct Sf2FightAi *ai, Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats);

/* The same frame with weapons that a shock takes away (fight_weapon.h). weapons
 * NULL is sf2_fight_frame_ai: the frame in which a weapon falls is refused. */
struct Sf2FightWeapons;
Sf2AnimResult sf2_fight_frame_armed(const Sf2Fight *fight, const Sf2FightEnemies *enemies, struct Sf2FightHits *hits,
    struct Sf2FightRound *round, struct Sf2FightAi *ai, struct Sf2FightWeapons *weapons, Sf2MoveUpdateResult *results, Sf2MoveUpdateStats *stats);

/* 0x4a44eeac: nothing plays any more; the Move +0x20 stays. */
void sf2_fight_model_stop(Sf2FightModel *model);

#ifdef __cplusplus
}
#endif

#endif
