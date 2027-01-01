#ifndef SF2_FIGHT_HIT_DATA_H
#define SF2_FIGHT_HIT_DATA_H

#include "sf2/fight_hit.h"
#include "sf2/fight_pack.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Port-owned companion SFHT of one SFMV file, written by
 * tools/sf2_fight_hits.py: what a hit needs beyond the Moves.
 *
 *   settings    internalSettings.xml as the original loader 0x4a6a8028 leaves it
 *   events      the Hit inside each Event condition of the pack, by the offset
 *               of the condition in the SFMV image
 *   flags       one byte per Move (SF2_FIGHT_MOVE_*)
 *   effects     the FileName of each HitEffect Action, by its number
 *   fighters    attributes and <AttributesAlign> of the two loadouts
 *
 * Every number is a little-endian word; a text is {offset, length} in the
 * string table at the end. Texts stay in the file: keep it in memory. */
#define SF2_FIGHT_HITS_MAGIC 0x54484653u    /* "SFHT" */
#define SF2_FIGHT_HITS_VERSION 1u
#define SF2_FIGHT_HITS_FIGHTERS 2u

/* ARM32/native: 64 bytes. */
typedef struct {
    uint32_t magic, version;
    uint32_t size;              /* of the file */
    uint32_t checksum;          /* CRC-32 of everything behind the header */
    uint32_t pack_checksum;     /* Sf2FightPackHeader.checksum */
    uint32_t move_count, event_count, effect_count;
    uint32_t target_count, formula_count, charge_count;
    uint32_t attribute_count, rule_count;
    uint32_t strings_size;
    uint32_t weapon_count;      /* 1: <Shock> of a fighter with a weapon behind the rules */
    uint32_t reserved;
} Sf2FightHitsHeader;

typedef struct {
    uint32_t action;            /* Sf2MoveUpdateAction.id */
    Sf2MoveText file;
} Sf2FightHitEffectName;

/* internalSettings.xml <Shock>: what the loss of a weapon does (fight_weapon.h). */
typedef struct {
    Sf2ItemText attribute;      /* <SetAttribute Name> and Value */
    int32_t value;
    Sf2Vec3 impulse;            /* <Impulse> */
} Sf2FightShockWeapon;

/* Filled by _open; points into the file and the workspace. */
typedef struct {
    Sf2FightHitSettings settings;
    Sf2PerkRatingSettings rating;
    Sf2PerkRatingModel fighters[SF2_FIGHT_HITS_FIGHTERS];
    uint32_t wears_shock_weapon[SF2_FIGHT_HITS_FIGHTERS];
    const uint8_t *move_flags;
    const Sf2FightHitEffectName *effects;
    uint32_t effect_count;
    Sf2MoveConditionEvent *events;
    Sf2MoveCondition **conditions;  /* bound by _bind */
    uint32_t event_count;
    Sf2FightShockWeapon weapon;
    Sf2PerkRatingIntAttr *weapon_attributes[SF2_FIGHT_HITS_FIGHTERS];   /* weapon.attribute of each, or NULL */
} Sf2FightHitData;

/* Bytes of the workspace of one file; 0 and an error for a damaged header. */
Sf2AnimResult sf2_fight_hits_size(const void *data, size_t size, size_t *workspace);

/* image is the opened SFMV file of pack. workspace: 8-byte aligned. Nothing
 * is written to the pack. A damaged file or one of another pack:
 * SF2_ANIM_FORMAT, a short one SF2_ANIM_TRUNCATED. */
Sf2AnimResult sf2_fight_hits_open(Sf2FightHitData *out, const Sf2FightPack *pack, const void *image,
    const void *data, size_t size, void *workspace, size_t workspace_size);

/* Gives the Event conditions of the pack their events, or takes them away.
 * Without them such a condition is refused. */
void sf2_fight_hits_bind(Sf2FightHitData *data, uint32_t bound);

/* FileName of a HitEffect Action, empty when unknown. */
Sf2MoveText sf2_fight_hits_effect(const Sf2FightHitData *data, const Sf2MoveUpdateAction *action);

#ifdef __cplusplus
}
#endif

#endif
