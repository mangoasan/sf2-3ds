#ifndef SF2_ITEM_H
#define SF2_ITEM_H

#include "sf2/animation.h"

typedef struct { const char *data; size_t length; } Sf2ItemText;
enum {
    SF2_ITEM_NAME, SF2_ITEM_TYPE, SF2_ITEM_SUBTYPE, SF2_ITEM_MODEL,
    SF2_ITEM_COPY_TYPE, SF2_ITEM_COPY_SUBTYPE,
    SF2_ITEM_IPHONE_ID, SF2_ITEM_IPADHD_ID, SF2_ITEM_ANDROID_ID,
    SF2_ITEM_WINPHONE_ID, SF2_ITEM_CHINESE_ID, SF2_ITEM_INPUT_COUNT
};
enum { SF2_ITEM_DEVICE_OTHER, SF2_ITEM_DEVICE_IPHONE, SF2_ITEM_DEVICE_IPADHD,
       SF2_ITEM_DEVICE_ANDROID, SF2_ITEM_DEVICE_WINMOBILE };
typedef struct { Sf2ItemText fields[SF2_ITEM_INPUT_COUNT]; } Sf2ItemInput;
typedef struct {
    /* Name, Type, SubType, Model, CopyParentType, CopyParentSubtype, platform ID. */
    Sf2ItemText fields[7];
    uint32_t name_hash, subtype_hash;
} Sf2ItemBase;

#ifdef __cplusplus
extern "C" {
#endif

/* Defined text/hash subset of ItemInfo 4a258770/4a2580d0/4a25718c.
 * Offline XML preparation rejects attributes outside the supported subset.
 * Explicit environment replaces MYSETTINGS/Device and China singleton flag.
 * China selects ChineseID before any device branch. Strings are borrowed and
 * remain owned by the caller; no catalog lookup, ownership or allocation.
 * Invalid spans/device leave the output unchanged. */
Sf2AnimResult sf2_item_base_init(Sf2ItemBase *out, const Sf2ItemInput *input,
                               uint32_t device, uint32_t china);

#ifdef __cplusplus
}
#endif
#endif
