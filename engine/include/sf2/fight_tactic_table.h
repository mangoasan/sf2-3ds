#ifndef SF2_FIGHT_TACTIC_TABLE_H
#define SF2_FIGHT_TACTIC_TABLE_H

#include "sf2/fight_ai.h"

#ifdef __cplusplus
extern "C" {
#endif

/* SF2 1.9.38: a fighter whose Tactic is of Type "Tabular" (Standard): it looks
 * its answer up in tables by the frame of the enemy's Move and the distance.
 *
 *   0x4a4954dc -> 0x4a495218(model), in every Fight update of stage 2
 *     move = 0x4a449898(brain, enemy, counter)
 *     0x4a48c91c: the keys of this fighter are released
 *     if (move) its first Keys become the pressed keys (0x4a48d644) and the
 *       controller reports them (0x4a48c910 -> KeyPressed of the same frame)
 *
 *   0x4a449898  frames of both animations, the error of the enemy's one drawn;
 *     after a decision left to chance, how long to wait (strict and extended
 *     length of the own Move, end of the enemy's one); while waiting nothing;
 *     a Stance of the enemy draws the chances anew; chances of quick attacks and
 *     evades; no decision inside Uninterrupt / SemiUninterrupt or a Physical
 *     Move; what to defend with (0x4a4427f4); which ways are open; 0x4a4488a4;
 *     the answers it may start now (0x4a445140) are weighed as a Random Tactic
 *     does (0x4a442298)
 *   0x4a4488a4  chooses the list of answers:
 *     behind the enemy's back, and when nothing else is open: a Random decision
 *     before the response or behind the enemy's blow: Throw and other quick
 *       attacks, the evade of a Throw, the table of attacks, cautious steps
 *     in the blow: counter (tables of movements), dodge, block
 *     behind its Uninterrupt: movements, attacks, cautious steps
 *   0x4a4463b0 / 0x4a446d18 / 0x4a445720  the three tables
 *
 * The file SFTT is written by tools/sf2_fight_tactic_tables.py from the memory
 * the original loaders 0x4a4317e4 and 0x4a431524 leave, for the Moves of one SFMV pack and the weapons of its fighters.
 *
 *   0x4a442960 / 0x4a447ac0  a missile or magic of the enemy (its children) comes
 *     before all of these: the dodges the table of its Move leaves
 *
 * Absent: the debug print 0x4a44445c. Freestanding, no allocation. */
#define SF2_TACTIC_TABLES_MAGIC 0x54544653u     /* "SFTT" */
#define SF2_TACTIC_TABLES_VERSION 1u
#define SF2_TACTIC_TABLE_ROWS 4u                /* quick attacks, evades */
#define SF2_TACTIC_TABLE_LABELS 4u
#define SF2_TACTIC_TABLE_ANSWERS 256u           /* longest list of answers */

enum { SF2_TACTIC_SECTIONS = 13 };
#define SF2_TACTIC_BARE_FROM 0x80000000u        /* a pack of many loadouts: from number n on weapon 1 (Fists), weapon 0 before */

/* ARM32/native: 128 bytes. */
typedef struct {
    uint32_t magic, version, size, checksum;    /* CRC-32 of everything behind the header */
    uint32_t pack_checksum;                     /* Sf2FightPackHeader.checksum */
    uint16_t move_count, foreign_count;         /* Moves of the pack, others with a damage memory */
    uint16_t step;                              /* <MovementsTables Step>: frames between two columns */
    uint16_t label_count, quick_count, evade_count, wait_count, wait_of_none, interval_count, value_count;
    uint32_t offsets[SF2_TACTIC_SECTIONS];
    uint32_t opaque[6];                         /* KeyInfo +0x24..+0x38 of every Keys */
    uint32_t weapon_count;                      /* weapons with tables of their own; 0 is 1 */
    uint32_t weapon_sets;                       /* offset of uint16_t[weapon_count - 1][move_count][3]: tables of the others */
    uint32_t loadout_weapons;                   /* 4 bits per loadout of the pack: the number of its weapon; or SF2_TACTIC_BARE_FROM | n */
} Sf2TacticTablesHeader;

/* ARM32/native: 44 bytes. Lengths count from the start of the Move. */
typedef struct {
    int16_t strict, extended;                   /* 0x4a46b948, 0x4a46b964 */
    int16_t free, free_frame;                   /* 0x4a46bffc(move, 1) and (move, 0) */
    int16_t struck, struck_frame;               /* 0x4a46b3c8(move, 1) and (move, 0) */
    uint16_t span, span_count;                  /* Uninterrupt intervals */
    int16_t first_frame;                        /* +0x74 */
    uint16_t mid_frames;                        /* +0x64 */
    uint8_t label;                              /* MoveInfo +0x88, 0 none */
    uint8_t flags;                              /* SF2_TABLE_MOVE_* */
    uint8_t wait;                               /* number of the ExpectedWait, 0 none */
    uint8_t reserved;
    uint32_t shift;                             /* places of the labels by frame, +0x34 */
    uint16_t shift_frames, reserved2;
    float pivot_shift;                          /* where NPivot is when the Move is free */
    uint16_t tables[3];                         /* attack, movement, dodge: number of the set, 0 none */
    uint16_t reserved3;
} Sf2TableMove;
enum { SF2_TABLE_MOVE_NO_DECISION = 1, SF2_TABLE_MOVE_SAFE = 2, SF2_TABLE_MOVE_RANDOMIZES = 4, SF2_TABLE_MOVE_WAITS = 8,
       SF2_TABLE_MOVE_UNEXPECTED = 16,
       SF2_TABLE_MOVE_MISSILE = 32, SF2_TABLE_MOVE_MAGIC = 64, SF2_TABLE_MOVE_WAITS_MISSILE = 128 };     /* only in a pack with missiles */

typedef struct { int16_t first, last; } Sf2TableSpan;
typedef struct { uint16_t first, count; } Sf2TableRange;
typedef struct {                                /* 12 bytes: one node of the fighter */
    uint16_t label, frame_count;
    int16_t first_frame;
    uint16_t reserved;
    uint32_t frame;                             /* frame_count + 1 first rows */
} Sf2TablePart;
typedef struct { uint16_t move, count; uint32_t pair; } Sf2TableRow;   /* move 0: not of the pack */
typedef struct { int16_t tens, frames; } Sf2TablePair;                  /* from 10 * tens on: frames */
typedef struct { Sf2TacticValue value; Sf2TableRange factors; } Sf2TableValue;             /* 64 bytes */
typedef struct { float counter, hit, damage; Sf2TableRange moves; } Sf2TableFactor;       /* 16 bytes */

/* An opened file. Everything points into it. */
typedef struct {
    const Sf2TacticTablesHeader *header;
    const Sf2TableMove *moves;
    const Sf2TableSpan *spans;
    const float *shifts;
    const Sf2TableRange *sets;
    const Sf2TablePart *parts;
    const uint32_t *frames;
    const Sf2TableRow *rows;
    const Sf2TablePair *pairs;
    const Sf2TableValue *values;
    const Sf2TableFactor *factors;
    const uint16_t *lists;
    const Sf2TableRange *ranges;
    const char *texts;                          /* 32 bytes each: labels, then NoDecision intervals */
    uint32_t list_count;
    uint32_t first_weight, value_count;         /* values[first_weight..]: weights of the Tactic that have AnimationFactors */
    const uint16_t *weapon_sets;                /* [weapon - 1][move][kind], NULL with one weapon */
} Sf2TacticTables;

/* data must be 4-byte aligned and stay where it is. Refused: another pack, a
 * damaged file (SF2_ANIM_FORMAT). Numbers inside are trusted after the checksum. */
Sf2AnimResult sf2_tactic_tables_open(Sf2TacticTables *tables, const void *data, size_t size,
    uint32_t pack_checksum, uint32_t move_count);

/* What 0x4a449898 keeps in the brain beyond Sf2FightMind. owned, seen: the caller's. */
typedef struct Sf2TableMind {
    const Sf2TacticTables *tables;
    uint8_t *owned;                             /* per Move of the pack: in the set of this fighter */
    uint16_t *seen;                             /* header.lists entries: where a record was found */
    uint32_t label_node[SF2_TACTIC_TABLE_LABELS], label_twin[SF2_TACTIC_TABLE_LABELS];
    int32_t left_to_chance;                     /* +0x0 */
    int32_t enemy_frame, own_frame;             /* +0xc, +0x10 */
    int32_t wait;                               /* +0x48 */
    uint8_t answering, chance;                  /* +0x50, +0x51 */
    uint8_t off_step, evading;                  /* +0x88, +0xc0 */
    uint8_t safe, attack, cautious, missile, magic;     /* +0x89, +0x8a, +0xa4, +0x74, +0x7c */
    uint8_t quick[SF2_TACTIC_TABLE_ROWS], evade[SF2_TACTIC_TABLE_ROWS];
    uint8_t weapon;                             /* +0x30: number of the weapon whose tables it reads */
    uint8_t reserved[2];
    int32_t decision;                           /* +0x68 */
    uint32_t defense;                           /* +0x70 */
    float quick_chance[SF2_TACTIC_TABLE_ROWS], evade_chance[SF2_TACTIC_TABLE_ROWS];
    uint32_t answers;                           /* decisions that gave a Move */
} Sf2TableMind;

/* 0x4a441894. Refused: a label the model has no node for. */
Sf2AnimResult sf2_table_mind_init(Sf2TableMind *mind, const Sf2TacticTables *tables, const Sf2FightModel *model);

/* Number of the weapon of a loadout of the pack. */
uint32_t sf2_tactic_tables_weapon(const Sf2TacticTables *tables, uint32_t loadout);

/* 0x4a4422f0 behind the Move this brain remembers: an unexpected one (Physical, Hit, ThrowFall) ends the waiting. */
void sf2_table_mind_started(Sf2TableMind *mind, uint32_t own_move);

/* 0x4a495218 for model i, whose contexts are prepared. */
Sf2AnimResult sf2_fight_table_think(Sf2FightAi *ai, const Sf2Fight *fight, const Sf2FightEnemies *enemies,
    const Sf2FightHits *hits, uint32_t i);

#ifdef __cplusplus
}
#endif

#endif
