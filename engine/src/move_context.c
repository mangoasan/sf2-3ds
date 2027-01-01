#include "sf2/move_context.h"

Sf2AnimResult sf2_move_context_animation_names(Sf2MoveTextList *names,
    Sf2MoveContextAnimationData *data, const Sf2MoveContextAnimationModel *model)
{
    if (!model) return SF2_ANIM_OK;                           /* 4a485038 */
    if (!names || !data) return SF2_ANIM_ARGUMENT;
    const Sf2MoveTextList *selected = 0;
    if (model->physics_active) {                             /* 4a495bbc -> 4a49f934 */
        if (model->physics_names.count) selected = &model->physics_names;
    } else selected = model->move_names;                    /* 4a495ba0 -> 4a44efd8 */
    if (selected) {
        if (!selected->items && selected->count) return SF2_ANIM_ARGUMENT;
        for (uint32_t i = 0; i < selected->count; ++i)
            if (!selected->items[i].data && selected->items[i].length) return SF2_ANIM_ARGUMENT;
        *names = *selected;                                 /* 4a410f08, borrowed */
    }
    volatile Sf2MoveContextAnimationData *ordered = data;
    ordered->field_3f8 = model->field_3f8;                    /* 4a4851a4 */
    ordered->word_260 = model->word_260;                      /* 4a4851b4 */
    ordered->word_264 = model->word_264;                      /* 4a4851c4 */
    return SF2_ANIM_OK;
}

_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveContextAnimationModel) == 28,
    "Sf2MoveContextAnimationModel ARM32 layout");
_Static_assert(sizeof(void *) != 4 || sizeof(Sf2MoveContextAnimationData) == 20,
    "Sf2MoveContextAnimationData ARM32 layout");
_Static_assert(offsetof(Sf2MoveContextAnimationData, field_3f8) == 16,
    "animation data reference offset");
