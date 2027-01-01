#ifndef SF2_MOVE_CONTEXT_H
#define SF2_MOVE_CONTEXT_H

#include "sf2/move_transition.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Borrowed fields read by 0x4a485020. ARM32: 28 bytes.
 * physics_active: *(model+0x628)+0x24, physics_names: +0x28 of that object.
 * move_names: NULL when *(model+0x630)+0x20 is NULL, otherwise Move+0xa8.
 * field_3f8: reference to model's embedded +0x3f8 storage (not its contents).
 * words: model+0x260/+0x264. No getter results or predicates are injected.
 * All name arrays/bytes must remain immutable and alive while borrowed by
 * the destination, including a destination retained across later calls. */
typedef struct {
    Sf2MoveTextList physics_names;
    const Sf2MoveTextList *move_names;
    const void *field_3f8;
    uint32_t word_260;
    uint32_t word_264;
    uint8_t physics_active;
    uint8_t reserved[3];
} Sf2MoveContextAnimationModel;

/* The 0x14-byte data record passed as r1 to 0x4a485020. Only +0, +8,
 * +0x10 are written; the intervening words retain their bytes. ARM32: 20. */
typedef struct {
    uint32_t word_260;
    uint32_t reserved_4;
    uint32_t word_264;
    uint32_t reserved_c;
    const void *field_3f8;
} Sf2MoveContextAnimationData;

/* Complete non-exception path of 0x4a485020, called four times by
 * 0x4a4853d0 for Me/Parent/Enemy/Child. NULL model: no writes (even NULL
 * outputs are accepted). Active physics with NONEMPTY names replaces the
 * list; active physics with an empty list retains it. Without physics,
 * a current Move replaces the list even when its names are empty; no
 * Move retains it. A non-NULL model always writes the three data fields.
 * Validate only the selected list; malformed selected data or NULL
 * outputs return ARGUMENT before writing. Destination lists borrow the
 * original immutable names, whereas the C++ original copies its strings.
 * This does not implement the other fields of 0x4a4853d0 or the producer
 * 0x4a4884f0, and does not change context physics flags or Move names. */
Sf2AnimResult sf2_move_context_animation_names(
    Sf2MoveTextList *names,
    Sf2MoveContextAnimationData *data,
    const Sf2MoveContextAnimationModel *model);

#ifdef __cplusplus
}
#endif
#endif
