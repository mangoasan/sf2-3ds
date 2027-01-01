#ifndef SF2_FIGHT_SESSION_H
#define SF2_FIGHT_SESSION_H

#include "sf2/fight_ai.h"
#include "sf2/fight_hit_data.h"
#include "sf2/fight_pack.h"
#include "sf2/fight_round.h"
#include "sf2/fight_tactic_table.h"
#include "sf2/fight_weapon.h"
#include "sf2/input_dispatch.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Two live fighters of one loadout, ready for sf2_fight_frame, in one block
 * of caller memory. This is wiring, not original code: it runs the verified
 * steps in the order of the original constructors and fills the fields they
 * read:
 *
 *   ModelScene build, rest pose moved to the ring       sf2_model_scene_build
 *   0x4a49ac08, 0x4a44acec, 0x4a49a5e8 sets and buckets sf2_move_set_*
 *   0x4a485848 registration, 0x4a49505c point caches    per fighter, in order
 *   0x4a497d80 live members, 0x4a495164 ring            sf2_fight_model_init
 *   0x4a495138 input enabled                            sf2_input_object_set_enabled
 *   0x4a494ab8 StanceIdle to load in the first frame
 *
 * Keys enter at the Fight dispatcher 0x4a408088 / 0x4a416d8c in mode 2.
 * The fighters know each other only when built by _build_enemies and hurt
 * each other only when built by _build_hits; _build_rounds plays rounds and
 * _build_ai gives a fighter a brain instead of keys. This is the fight cycle of fight_cycle.h on prepared data. Values that the original takes
 * from profile, arena and equipment (names, voices, ring, positions, health
 * 100, no bullets) are given by the caller or fixed here. */
#define SF2_FIGHT_SESSION_FIGHTERS 2u
#define SF2_FIGHT_SESSION_EVENTS 128u
#define SF2_FIGHT_SESSION_QUEUE 256u

typedef struct {
    const void *model;                      /* SFM1 bytes, borrowed */
    size_t model_size;
    const Sf2ModelSpriteAdapter *sprites;   /* may be NULL */
    Sf2MoveText name;                       /* ModelConditions model name: "Player", "Enemy" */
    Sf2MoveText voice;                      /* attributes +0xc0 */
    float x;                                /* of the rest pose */
    int32_t facing;                         /* 1 or -1: pose and first stance */
    uint8_t side;                           /* attributes +0x8d: 1 for the player */
    uint8_t reserved[3];
} Sf2FightFighterSpec;

typedef struct {
    Sf2FightFighterSpec fighters[SF2_FIGHT_SESSION_FIGHTERS];
    Sf2FightRing ring;
    const Sf2MoveAudio *audio;              /* required, notify may be NULL */
    Sf2MoveUpdateNotify notify;             /* may be NULL */
    void *notify_context;
    uint32_t seed;                          /* generator 0x4a8faea0 */
    uint32_t health_key;                    /* process key of ObfuscatedFloat */
} Sf2FightSessionConfig;

typedef struct {
    Sf2ModelScene asset;
    Sf2ModelRuntime runtime;
    Sf2MoveNodeScene names;
    Sf2MovePointScene points;
    Sf2MoveSet set;
    Sf2MovePointModel point_model;
    Sf2MoveContextOwnedModel owned;
    Sf2FightModel model;
    const Sf2ModelSpriteAdapter *sprites;
} Sf2FightFighter;

/* Holds pointers into itself and the block: do not move either after build. */
typedef struct {
    Sf2FightFighter fighters[SF2_FIGHT_SESSION_FIGHTERS];
    Sf2InputObject input[SF2_FIGHT_SESSION_FIGHTERS];
    Sf2InputFight keys;
    Sf2MoveManager manager;
    Sf2MoveContextManager contexts;
    Sf2MoveManagerModels growing;
    Sf2PerkManager perks;                   /* no Perk attached */
    Sf2PerkModFight perk_fight;
    Sf2PerkEventNamespace perk_names;
    Sf2Fight fight;
    Sf2FightPack *pack;
    Sf2MoveUpdateModel *models[SF2_FIGHT_SESSION_FIGHTERS];
    Sf2MoveContextOwnedModel *owners[SF2_FIGHT_SESSION_FIGHTERS];
    Sf2MoveContextFightPrepared *prepared[SF2_FIGHT_SESSION_FIGHTERS];
    Sf2FightModel *live[SF2_FIGHT_SESSION_FIGHTERS];
    Sf2MoveCandidateBuffer candidates[SF2_FIGHT_SESSION_FIGHTERS];
    Sf2MoveDispatchModel *dispatch[SF2_FIGHT_SESSION_FIGHTERS];
    const Sf2MoveConditionContext *views[SF2_FIGHT_SESSION_FIGHTERS];
    Sf2MoveUpdateResult results[SF2_FIGHT_SESSION_FIGHTERS];
    Sf2MoveUpdateStats stats;               /* of the last frame */
    uint32_t frames;
    uint32_t failed;                        /* Sf2AnimResult of the lost frame */
    uint32_t linked;                        /* built with the enemy relation */
    Sf2FightEnemies enemies;
    Sf2MoveTrackerList trackers[SF2_FIGHT_SESSION_FIGHTERS];
    Sf2AnimActorView seen[SF2_FIGHT_SESSION_FIGHTERS];
    uint32_t struck;                        /* built with the consequences of a hit */
    Sf2FightHits hits;
    Sf2FightHitModel hurt[SF2_FIGHT_SESSION_FIGHTERS];
    Sf2FightHitData hit_data;
    uint32_t staged;                        /* built with rounds */
    Sf2FightRules rules;
    Sf2FightRound round;
    uint32_t thinking;                      /* built with a brain */
    Sf2FightAi ai;
    Sf2FightMind minds[SF2_FIGHT_SESSION_FIGHTERS];
    Sf2TacticTables tables;
    Sf2TableMind table_minds[SF2_FIGHT_SESSION_FIGHTERS];
    uint32_t armed;                         /* a fighter has a weapon that a shock takes away */
    Sf2FightWeapons weapons;
} Sf2FightSession;

/* Bytes of the block; 0 and an error for a pack or model that does not open. */
Sf2AnimResult sf2_fight_session_size(const Sf2FightPack *pack,
    const Sf2FightSessionConfig *config, size_t *size);

/* memory must be 8-byte aligned and hold that size. Resets the pack, so only
 * one session may use it. After a failure release with _destroy. */
Sf2AnimResult sf2_fight_session_build(Sf2FightSession *session, Sf2FightPack *pack,
    const Sf2FightSessionConfig *config, void *memory, size_t size);

/* The enemy relation of both fighters, 0x4a49a1c4. ARM32: 20 bytes. */
typedef struct {
    const void *pack_image;                 /* the opened SFMV file */
    const void *directions;                 /* its SFDR file; not needed after _build */
    size_t directions_size;
    Sf2FightContactNotify hit;              /* Sf2FightEnemies.hit */
    void *hit_context;
} Sf2FightSessionEnemies;

/* The three calls above for two fighters that see each other. The block is
 * larger. Sf2FightSession.frames is the frame counter +0x224 of the Fight. */
Sf2AnimResult sf2_fight_session_size_enemies(const Sf2FightPack *pack,
    const Sf2FightSessionConfig *config, size_t *size);
Sf2AnimResult sf2_fight_session_build_enemies(Sf2FightSession *session, Sf2FightPack *pack,
    const Sf2FightSessionConfig *config, const Sf2FightSessionEnemies *enemies, void *memory, size_t size);

/* What a hit does, on top of the relation. ARM32: 24 bytes. */
typedef struct {
    const void *data;                       /* the SFHT file, borrowed until _destroy */
    size_t size;
    uint32_t (*clock)(void *context);       /* Sf2FightHits.clock, required */
    Sf2FightHitNotify notify;               /* may be NULL */
    Sf2FightHitEffect effect;               /* may be NULL */
    void *context;
} Sf2FightSessionHits;

/* The same three calls for a fight with damage: health 1, attributes and
 * settings of the SFHT file, events of nested Hit conditions bound in the
 * pack. Sf2FightSessionEnemies.hit may then be NULL. */
Sf2AnimResult sf2_fight_session_size_hits(const Sf2FightPack *pack, const Sf2FightSessionConfig *config,
    const Sf2FightSessionHits *hits, size_t *size);
Sf2AnimResult sf2_fight_session_build_hits(Sf2FightSession *session, Sf2FightPack *pack,
    const Sf2FightSessionConfig *config, const Sf2FightSessionEnemies *enemies, const Sf2FightSessionHits *hits,
    void *memory, size_t size);

/* Rounds on top of the hits. ARM32: 12 bytes. */
typedef struct {
    const Sf2FightRules *rules;             /* copied */
    Sf2FightRoundNotify notify;             /* may be NULL */
    void *context;
} Sf2FightSessionRounds;

/* The same three calls for a whole fight: labels, stances, rounds and the end
 * (fight_round.h). The fighters start at rules->start, so x and facing of the
 * specs are not used; no stance is loaded before the first frame. One frame is
 * one picture with its label. The block has room for slow motion. */
Sf2AnimResult sf2_fight_session_size_rounds(const Sf2FightPack *pack, const Sf2FightSessionConfig *config,
    const Sf2FightSessionHits *hits, const Sf2FightSessionRounds *rounds, size_t *size);
Sf2AnimResult sf2_fight_session_build_rounds(Sf2FightSession *session, Sf2FightPack *pack,
    const Sf2FightSessionConfig *config, const Sf2FightSessionEnemies *enemies, const Sf2FightSessionHits *hits,
    const Sf2FightSessionRounds *rounds, void *memory, size_t size);

/* What every brain shares, for one pack. ARM32: 24 bytes. */
typedef struct {
    uint32_t pack_checksum;                 /* Sf2FightPackHeader.checksum: the numbers below belong to it */
    const Sf2TacticEquivalent *equivalents;
    uint32_t equivalent_count;
    Sf2MoveText node;                       /* <DistanceNode> */
    float threshold;                        /* <BeginnerCheat Treshold> */
} Sf2FightAiRules;

/* Brains on top of the rounds. Borrowed until _destroy. With tables every brain of the session
 * reads them (sf2/fight_tactic_table.h). ARM32: 24 bytes. */
typedef struct {
    const Sf2FightAiRules *rules;
    const Sf2Tactic *tactics[SF2_FIGHT_SESSION_FIGHTERS];   /* NULL: played by keys, also both */
    uint8_t cheat[SF2_FIGHT_SESSION_FIGHTERS];              /* Warrior BeginnerCheat */
    uint8_t loadout[SF2_FIGHT_SESSION_FIGHTERS];            /* number of the loadout of the pack */
    const void *tables;                     /* the SFTT file of a Tactic of Type Tabular, NULL for Random */
    size_t tables_size;
} Sf2FightSessionAi;

/* The same three calls; a Tactic also gives its half-life and what stays of the
 * damage memory after a round. Keys still reach a fighter with a brain: the
 * caller decides whether to send them. */
/* SF2_FIGHT_PERK_* of a fighter (sf2/fight_perks.h), after _build. */
Sf2AnimResult sf2_fight_session_set_perks(Sf2FightSession *session, uint32_t fighter, uint32_t perks);
/* NotAnimation="1" of a Warrior, after _build: +0x108 of its ModelInfo is 0. It plays no Move of the animations (0x4a4940bc), only the
 * physical ones move it: the punching bag. */
Sf2AnimResult sf2_fight_session_set_inanimate(Sf2FightSession *session, uint32_t fighter);
Sf2AnimResult sf2_fight_session_size_ai(const Sf2FightPack *pack, const Sf2FightSessionConfig *config,
    const Sf2FightSessionHits *hits, const Sf2FightSessionRounds *rounds, const Sf2FightSessionAi *ai, size_t *size);
Sf2AnimResult sf2_fight_session_build_ai(Sf2FightSession *session, Sf2FightPack *pack,
    const Sf2FightSessionConfig *config, const Sf2FightSessionEnemies *enemies, const Sf2FightSessionHits *hits,
    const Sf2FightSessionRounds *rounds, const Sf2FightSessionAi *ai, void *memory, size_t size);

/* Not original code: another hand on a fighter between two frames of a session
 * built with brains. tactic NULL leaves it to the keys; a brain starts without
 * memories and decides in the next frame of the fight. */
Sf2AnimResult sf2_fight_session_set_mind(Sf2FightSession *session, uint32_t fighter, const Sf2Tactic *tactic,
    uint32_t cheat);

/* 0x4a408088 (pressed) or 0x4a416d8c for fighter 0 or 1, then the listener
 * 0x4a494078 / 0x4a49408c of the controller. Call before _frame. */
Sf2AnimResult sf2_fight_session_key(Sf2FightSession *session, uint32_t fighter,
    int32_t key, uint32_t pressed);

/* sf2_fight_frame. A refused frame is lost: the session stays failed and
 * returns the same error until it is built again. */
Sf2AnimResult sf2_fight_session_frame(Sf2FightSession *session);

/* Releases the sprites. The block belongs to the caller. */
void sf2_fight_session_destroy(Sf2FightSession *session);

/* Project layout rule, not original code: the screen direction of a pad or
 * stick, dx/dy in -1, 0, 1 with +1 right and up, as a Fight key. 1 up,
 * 3 right, 5 down, 7 left, 2/4/6/8 between them, 0 in the middle. Forward of
 * the original Keys is 3 for direction +1 and mirrors to 7 (0x4a44c258). */
int32_t sf2_input_direction_key(int32_t dx, int32_t dy);

#ifdef __cplusplus
}
#endif

#endif
