#ifndef SF2_FIGHT_MARKS_H
#define SF2_FIGHT_MARKS_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* The marks of the won rounds of one fighter: 4a40193c makes one empty mark
 * (Round_Undone.png) per round to win, 4a401e64 puts Round_Done.png in the place
 * of the first ones. Positions are centres from the top centre of the screen, Y up.
 * The caller supplies the storage. */
enum { SF2_FIGHT_MARKS_MAX = 8 };
typedef struct {
    float x, y;
    float scale_x;              /* -1 on side 1: the picture is mirrored */
    uint32_t done;              /* 0 Round_Undone.png, 1 Round_Done.png */
} Sf2FightMark;
typedef struct {
    uint32_t count;
    Sf2FightMark marks[SF2_FIGHT_MARKS_MAX];
} Sf2FightMarks;

/* 4a40193c. rounds: wins that end the fight (+0x114); width: of Round_Done.png.
 * Returns 1 for no storage or more than SF2_FIGHT_MARKS_MAX rounds. */
int sf2_fight_marks_init(Sf2FightMarks *marks, uint32_t side, int32_t rounds, float width);
/* 4a401e64, called by 4a4162c4 right after a round is counted (+0x110). */
void sf2_fight_marks_update(Sf2FightMarks *marks, int32_t wins);
#ifdef __cplusplus
}
#endif
#endif
