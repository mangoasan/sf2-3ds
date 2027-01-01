#ifndef SF2_FIGHT_PACK_H
#define SF2_FIGHT_PACK_H

#include "sf2/attack.h"
#include "sf2/fight_cycle.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Port-owned file SFMV: the Moves of one loadout with everything the fight
 * cycle reads. tools/sf2_fight_pack.py takes the objects built by the
 * original loader 0x4a44a248 from moves.xml, keeps every Event, Condition,
 * Lock, Transition, Interval, Attack, Action and point of every Move that
 * 0x4a49ac08 selects for the loadout, and writes them in the layouts of this
 * engine together with the untouched animation files.
 *
 * The file is an image: header, structures, relocation table. A pointer is
 * stored as an offset from the header and listed in the table. Pointer size
 * and structure sizes are part of the header, so an image of another ABI is
 * refused. The checksum protects against damage, not against a forged file:
 * counts and enum values inside the structures are trusted after it.
 *
 * The image stays in use: Align node words, event links, Action links and
 * point caches of the shared MoveInfo are written in it during a fight. */
#define SF2_FIGHT_PACK_MAGIC 0x564d4653u    /* "SFMV" */
#define SF2_FIGHT_PACK_VERSION 1u
#define SF2_FIGHT_PACK_LAYOUTS 8u

/* ARM32/native: 64 bytes. */
typedef struct {
    uint32_t magic;             /* 0 once opened */
    uint32_t version;
    uint32_t pointer_size;
    uint32_t size;              /* of the whole file */
    uint32_t relocations;       /* offset of uint32_t[relocation_count], the end */
    uint32_t relocation_count;
    uint32_t root;              /* offset of the Sf2FightPack */
    uint32_t checksum;          /* CRC-32 of everything behind the header */
    uint32_t layouts[SF2_FIGHT_PACK_LAYOUTS];
} Sf2FightPackHeader;

/* ARM32: 80 bytes. */
typedef struct {
    Sf2FightMove *moves;                            /* Sf2Fight.moves */
    uint32_t move_count;
    const Sf2MoveRegistryMove *const *registry;     /* Sf2MovePointMove, same order */
    const Sf2MoveRegistryTrigger *const *triggers;  /* Sf2MovePointTrigger */
    uint32_t trigger_count;
    Sf2MoveSoundAction *actions;                    /* every Action of both */
    uint32_t action_count;
    Sf2Animation *clips;
    uint32_t clip_count;
    Sf2Attacks *attacks;                            /* one set per attacking Move */
    uint32_t attack_count;
    const Sf2FightDelays *delays;                   /* tacticSettings.xml <Random> */
    const Sf2MoveLockContext *loadout;              /* the compiled items, screen, perks: loadout_count of them */
    uint32_t stance;                                /* Move number (index + 1) of StanceIdle */
    /* Written by sf2_fight_pack_open: what a model needs to play any Move. */
    uint32_t working_frames;                        /* longest range + 2 history frames */
    uint32_t curve_samples;                         /* largest MidFrames + 1 */
    uint32_t list_capacity;                         /* intervals, Actions, attacking parts */
    uint32_t max_nodes;                             /* animated nodes of a frame */
    uint32_t loadout_count;                         /* 0 is 1; the Moves are those of all of them */
    uint32_t unarmed;                               /* loadout n without its weapon is loadout n + unarmed; 0: not in the file */
} Sf2FightPack;

/* Checks and relocates the image in place, then opens every animation and
 * Attack set with its validating reader. image must be 8-byte aligned and
 * stay where it is. A second open is refused (SF2_ANIM_FORMAT); after any
 * other failure the image must be read again. */
Sf2AnimResult sf2_fight_pack_open(Sf2FightPack **out, void *image, size_t size);

/* The state 0x4a44a248 leaves: Align nodes -1, no links, empty point caches. */
void sf2_fight_pack_reset(Sf2FightPack *pack);

/* Number (index + 1) of the Move whose first name is name, or 0. */
uint32_t sf2_fight_pack_find(const Sf2FightPack *pack, const char *name);

/* A pack of many acts keeps its animations outside (SFCL, tools/sf2_packs.py): data of such a clip is NULL after the opening and its size
 * is known. Gives the pack the bytes of clip number n, checked, or takes them away (NULL). data stays the caller's and must live as long as
 * a fight may play the clip. */
Sf2AnimResult sf2_fight_pack_give_clip(Sf2FightPack *pack, uint32_t n, const void *data);

/* A pack may hold more loadouts than a fight can name with a byte. choose() leaves the pack only those of one fight: 0 and 1 are a and b,
 * 2 and 3 the same without their weapons. The struct remembers the loadouts of the file; it is zero before the first call, belongs to this
 * one opened pack and must stay where it is. */
#define SF2_FIGHT_PACK_CHOSEN 15u            /* the four of the fighters and eleven of what they throw and call: seven of the Shogun, four of the player */
#define SF2_FIGHT_PACK_ITEMS 5u              /* skeleton, weapon, ranged, magic and one more */
#define SF2_FIGHT_PACK_PERKS 10u             /* the six that open Moves and what _choose_perk adds */
typedef struct {
    const Sf2MoveLockContext *all;
    uint32_t count, unarmed;
    Sf2MoveLockContext chosen[SF2_FIGHT_PACK_CHOSEN];
    Sf2MoveLockItem items[4][SF2_FIGHT_PACK_ITEMS];     /* of chosen[0..3] after _choose_more */
    Sf2MoveText perks[4][SF2_FIGHT_PACK_PERKS];         /* the same after _choose_perk */
    Sf2MoveText against[4][SF2_FIGHT_PACK_PERKS];       /* enemy_perks of the other fighter */
} Sf2FightPackLoadouts;
Sf2AnimResult sf2_fight_pack_choose(Sf2FightPack *pack, Sf2FightPackLoadouts *loadouts, uint32_t a, uint32_t b);
/* After it: one more loadout of the file, of something a fighter throws. number: what the fight calls it, 4 .. 14. */
/* After it too, before the fight is built: fighter 0 or 1, armed and bare, also holds the items of loadout from of the file whose Type he has
 * none of: a ranged weapon or a magic. The file then needs no loadout for every weapon with every ranged one. */
Sf2AnimResult sf2_fight_pack_choose_more(Sf2FightPack *pack, Sf2FightPackLoadouts *loadouts, uint32_t fighter, uint32_t from);
Sf2AnimResult sf2_fight_pack_choose_child(Sf2FightPack *pack, Sf2FightPackLoadouts *loadouts, uint32_t child, uint32_t *number);
/* After choose() too, before the fight is built: fighter 0 or 1, armed and bare, also owns this perk where a <Lock> asks for it, as an
 * enchantment of a thing gives it in the original (ctx+0xc0 holds those as well: the time bomb opens the Trigger BombStart). The text must
 * live as long as the fight. The other one has it among his enemy_perks: <Perk Name="PERK_MONK_SET_WHIRL" Player="Enemy"> of the Trigger TornadoEffect. */
Sf2AnimResult sf2_fight_pack_choose_perk(Sf2FightPack *pack, Sf2FightPackLoadouts *loadouts, uint32_t fighter, Sf2MoveText perk);

/* Port-owned companion SFDR of one SFMV file: how each Move turns, the byte
 * MoveInfo+0xc0 and the word +0x164 of 0x4a46b334. The two points are already
 * in the pack. The header is followed by one SF2_FIGHT_TURN_* byte per Move. */
#define SF2_FIGHT_DIRECTIONS_MAGIC 0x52444653u  /* "SFDR" */
#define SF2_FIGHT_DIRECTIONS_VERSION 1u
enum {
    SF2_FIGHT_TURN_NONE = 0,    /* keep the facing */
    SF2_FIGHT_TURN_POINTS = 1,
    SF2_FIGHT_TURN_IMPULSE = 2,
    SF2_FIGHT_TURN_BACK = 3,    /* against the impulse */
    SF2_FIGHT_TURN_COUNT
};

/* ARM32/native: 16 bytes. */
typedef struct {
    uint32_t magic, version;
    uint32_t move_count;
    uint32_t pack_checksum;     /* Sf2FightPackHeader.checksum */
} Sf2FightDirectionsHeader;

/* Fill out[pack->move_count], the table of Sf2MoveDirections in pack order.
 * image is the opened SFMV file. A file of another pack, a wrong size or an
 * unknown byte: SF2_ANIM_FORMAT, out is then unspecified. */
Sf2AnimResult sf2_fight_pack_directions(const Sf2FightPack *pack, const void *image,
    const void *data, size_t size, Sf2MoveSetDirection *out, uint32_t capacity);

#ifdef __cplusplus
}
#endif

#endif
