#pragma once
#include "asset_tables.h"
#include "data_file.h"
#include "sf2/fight_player.h"
#include "sf2/fight_session.h"
#include "sf2/fight_triggers.h"

/* What differs between the battles, as tables in files (tools/sf2_battle_files.py writes the same structures, TYPES of
 * tools/sf2_struct_files.py names their fields). */
/* A mover that is a row of count pictures: parts one after another from the one of its ScenePicture. In frames of the fight. */
struct SceneSequence { uint32_t mover, count; float speed, offset, pause; };
/* The picture of an emitter in emitter_texture. blend: 0 usual, 1 added, 2 added without its own square (c - c * c). */
struct SceneEmitterLook { uint16_t x, y, width, height; uint32_t blend; };
struct SceneSpec {                          /* location/<name>.sf2, LOCA */
    const HudTextureSpec *textures; uint32_t texture_count;
    const HudPart *const *parts;
    const SceneLayer *layers; uint32_t layer_count;
    const ScenePicture *pictures; uint32_t picture_count;
    const Sf2ScenePoint *points;
    const SceneMover *movers; uint32_t mover_count;
    const SceneStrip *strips;
    const SceneEmitter *emitters; uint32_t emitter_count;
    const HudTextureSpec *emitter_texture;
    uint32_t colour;                        /* of the fighters and the drops */
    float width, height, floor;
    float centre[3];
    const SceneSequence *sequences; uint32_t sequence_count;
    const SceneEmitterLook *looks;          /* of every emitter */
    uint32_t opaque;                        /* pictures at the start of the first layer that need no blending */
};

struct BattleSpec {                         /* battle/<id>.sf2, BTTL */
    const char *title;                      /* zone, battle, fight */
    MovePackSpec hits;                      /* attributes and rules of both fighters */
    FighterSpec opponent;
    const char *location;
    const char *faces[2], *names[2];        /* files of the portraits; keys of the names */
    const FightReward *rewards;
    const Sf2FightRules *rules;
    float left, right;                      /* of the ring */
    uint32_t cheat;
    const Sf2Tactic *tactic;                /* of the opponent */
    MovePackSpec tables;                    /* SFTT file of a Tactic of Type Tabular, or no file */
    uint32_t perks;                         /* SF2_FIGHT_PERK_* of the opponent */
    const char *music;
    uint32_t enemies, variants;             /* opponents one after another, and the Warriors a Group can give for this one: files <id>.e<n>.v<n>.sf2, e1.v1 without both */
    const char *loadout;                    /* of the opponent, a name in moves/act.sf2; none: a fight of the test with the pack of it */
    const char *models[4];                  /* of the opponent: skeleton, weapon, armour, helm; none: opponent is a whole file */
    const Sf2FightAttributeRule *player_rules; uint32_t player_rule_count;      /* <Attributes> of the Rules for the player */
};
struct TacticTable {                        /* tactic/named.sf2, TACS: what the Action SetTactic of a Perk may give */
    const Sf2FightTacticName *rows; uint32_t count;
};
constexpr uint32_t kTableVersion = 1u;
static_assert(sizeof(SceneSpec) == 100 && sizeof(BattleSpec) == 124 && sizeof(Sf2Tactic) == 376 && sizeof(TacticTable) == 8 && sizeof(Sf2FightTacticName) == 8 && sizeof(SceneEmitter) == 308 &&
              sizeof(SceneMover) == 112 && sizeof(SceneSequence) == 20 && sizeof(SceneEmitterLook) == 12 && sizeof(FightReward) == 16 && sizeof(Sf2FightRules) == 60, "tables in files");
