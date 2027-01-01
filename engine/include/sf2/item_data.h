#ifndef SF2_ITEM_DATA_H
#define SF2_ITEM_DATA_H

#include "sf2/item.h"

enum { SF2_ITEM_IN_IMAGE, SF2_ITEM_IN_PACK, SF2_ITEM_IN_GROUP,
    SF2_ITEM_IN_TEXT, SF2_ITEM_IN_BUTTON, SF2_ITEM_IN_ICON, SF2_ITEM_IN_PAID,
    SF2_ITEM_IN_UPGRADES, SF2_ITEM_IN_CHINESE_NAME, SF2_ITEM_IN_REAL_PRICE,
    SF2_ITEM_IN_CHINA_PRICE, SF2_ITEM_IN_CURRENCY, SF2_ITEM_EXTRA_INPUTS };
enum { SF2_ITEM_OUT_IMAGE, SF2_ITEM_OUT_PACK, SF2_ITEM_OUT_TEXT, SF2_ITEM_OUT_BUTTON,
    SF2_ITEM_OUT_ICON, SF2_ITEM_OUT_PAID, SF2_ITEM_OUT_UPGRADES, SF2_ITEM_OUT_CHINESE_NAME,
    SF2_ITEM_OUT_REAL_PRICE, SF2_ITEM_OUT_PRICE_NUMBER, SF2_ITEM_OUT_PRICE_CURRENCY,
    SF2_ITEM_OUT_CURRENCY, SF2_ITEM_EXTRA_OUTPUTS };
enum { SF2_ITEM_IN_PRICE_DIGITS, SF2_ITEM_IN_IS_PAID, SF2_ITEM_IN_LOTTERY,
    SF2_ITEM_IN_SILENT, SF2_ITEM_IN_CURRENCY_VALUE, SF2_ITEM_IN_SHOP_HIDE,
    SF2_ITEM_IN_HIDDEN, SF2_ITEM_IN_LEVEL, SF2_ITEM_IN_UPGRADE_LEVEL,
    SF2_ITEM_IN_SPEND, SF2_ITEM_IN_DELIVERY_TIME, SF2_ITEM_IN_DELIVERY_DESCRIPTION,
    SF2_ITEM_IN_MILESTONE, SF2_ITEM_IN_ADD_PERCENT, SF2_ITEM_NUMBER_INPUTS };
enum { SF2_ITEM_OUT_PRICE_DIGITS, SF2_ITEM_OUT_IS_PAID, SF2_ITEM_OUT_LOTTERY,
    SF2_ITEM_OUT_SILENT, SF2_ITEM_OUT_CURRENCY_VALUE, SF2_ITEM_OUT_SHOP_VISIBLE,
    SF2_ITEM_OUT_SHOP_SECONDARY, SF2_ITEM_OUT_HIDDEN, SF2_ITEM_OUT_LEVEL,
    SF2_ITEM_OUT_HAS_LEVEL, SF2_ITEM_OUT_UPGRADE_LEVEL, SF2_ITEM_OUT_SPEND,
    SF2_ITEM_OUT_DELIVERY_TIME, SF2_ITEM_OUT_DELIVERY_DESCRIPTION,
    SF2_ITEM_OUT_MILESTONE, SF2_ITEM_OUT_ADD_PERCENT, SF2_ITEM_NUMBER_OUTPUTS };
enum { SF2_ITEM_PRICE, SF2_ITEM_BONUS_PRICE, SF2_ITEM_RECEIVE_GOLD,
    SF2_ITEM_RECEIVE_BONUS, SF2_ITEM_BONUS_DELIVERY_PRICE, SF2_ITEM_LONG_COUNT };

typedef struct {
    Sf2ItemInput base;
    Sf2ItemText extra[SF2_ITEM_EXTRA_INPUTS];
    uint32_t extra_present, number_present;
    uint32_t numbers[SF2_ITEM_NUMBER_INPUTS];
    uint64_t longs[SF2_ITEM_LONG_COUNT];
} Sf2ItemDataInput;
typedef struct { uint32_t id, value; } Sf2ItemAttribute;
typedef struct {
    Sf2ItemBase base;
    Sf2ItemText extra[SF2_ITEM_EXTRA_OUTPUTS];
    uint32_t numbers[SF2_ITEM_NUMBER_OUTPUTS];
    uint64_t longs[SF2_ITEM_LONG_COUNT];
    uint32_t attribute_count, numbers_defined;
} Sf2ItemData;

#ifdef __cplusplus
extern "C" {
#endif

/* Flat data from original ItemInfo load 4a25718c, using offline pugixml-compatible
 * conversions. Ordered dynamic Attribute IDs come from original Settings.
 * No fields/effects from Perks or Enchantments are fabricated: their definitions
 * and runtime remain separate dependencies. Keep XML/subtrees with prepared data.
 * Output is newly initialized (not an overlay onto a live modified item).
 * numbers_defined marks explicitly written original fields; secondary shop
 * visibility is undefined when ShopHide is absent. Its C storage is zero but
 * must not be consumed as recovered original state.
 * String spans are borrowed; values are unmasked, uint32/uint64 bit patterns.
 * PriceDigits <=0 or 1..18 supported, preserving original double pow -> float
 * -> int64 rounding and uint64 multiply wrap. Larger positive exponents rejected.
 * Errors leave out and attributes unchanged; buffers must not overlap. */
Sf2AnimResult sf2_item_data_init(Sf2ItemData *out, const Sf2ItemDataInput *input,
    uint32_t device, uint32_t china, const Sf2ItemAttribute *source_attributes,
    uint32_t source_count, uint32_t attribute_definitions,
    Sf2ItemAttribute *attributes, size_t capacity);

#ifdef __cplusplus
}
#endif
#endif
