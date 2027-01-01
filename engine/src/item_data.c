#include "sf2/item_data.h"
#include <math.h>
#include <string.h>

static int present(uint32_t mask, uint32_t field) { return (mask & (1u << field)) != 0; }

Sf2AnimResult sf2_item_data_init(Sf2ItemData *out, const Sf2ItemDataInput *in,
    uint32_t device, uint32_t china, const Sf2ItemAttribute *source,
    uint32_t count, uint32_t definitions, Sf2ItemAttribute *attributes, size_t capacity)
{
    if (!out || !in || (!source && count) || (!attributes && count)) return SF2_ANIM_ARGUMENT;
    if (count > capacity) return SF2_ANIM_RANGE;
    if (in->extra_present >> SF2_ITEM_EXTRA_INPUTS || in->number_present >> SF2_ITEM_NUMBER_INPUTS)
        return SF2_ANIM_RANGE;
    for (uint32_t i=0; i<SF2_ITEM_EXTRA_INPUTS; ++i)
        if (!in->extra[i].data && in->extra[i].length) return SF2_ANIM_ARGUMENT;
    for (uint32_t i=0; i<count; ++i)
        if (source[i].id >= definitions || (i && source[i-1].id >= source[i].id)) return SF2_ANIM_RANGE;
    uint32_t digits = present(in->number_present,SF2_ITEM_IN_PRICE_DIGITS) ? in->numbers[SF2_ITEM_IN_PRICE_DIGITS] : 0;
    if (digits > 18 && digits <= INT32_MAX) return SF2_ANIM_UNSUPPORTED;
    Sf2ItemData result;
    memset(&result,0,sizeof(result));
    Sf2AnimResult status=sf2_item_base_init(&result.base,&in->base,device,china);
    if (status != SF2_ANIM_OK) return status;
    static const uint32_t direct[] = {SF2_ITEM_IN_IMAGE,SF2_ITEM_IN_PACK,SF2_ITEM_IN_TEXT,
        SF2_ITEM_IN_BUTTON,SF2_ITEM_IN_ICON,SF2_ITEM_IN_PAID,SF2_ITEM_IN_UPGRADES};
    for (uint32_t i=0; i<7; ++i)
        if (present(in->extra_present,direct[i])) result.extra[i]=in->extra[direct[i]];
    if (present(in->extra_present,SF2_ITEM_IN_GROUP)) result.extra[SF2_ITEM_OUT_PACK]=in->extra[SF2_ITEM_IN_GROUP];
    if (!present(in->extra_present,SF2_ITEM_IN_PAID)) result.extra[SF2_ITEM_OUT_PAID]=(Sf2ItemText){"None",4};
    if (china && present(in->extra_present,SF2_ITEM_IN_CHINESE_NAME)) result.extra[SF2_ITEM_OUT_CHINESE_NAME]=in->extra[SF2_ITEM_IN_CHINESE_NAME];
    if (present(in->extra_present,SF2_ITEM_IN_CURRENCY)) result.extra[SF2_ITEM_OUT_CURRENCY]=in->extra[SF2_ITEM_IN_CURRENCY];
    uint32_t price_field=china ? SF2_ITEM_IN_CHINA_PRICE : SF2_ITEM_IN_REAL_PRICE;
    if (present(in->extra_present,price_field)) {
        Sf2ItemText price=in->extra[price_field];
        size_t prefix=china ? 2u : 1u;
        if (price.length < prefix) return SF2_ANIM_FORMAT;
        result.extra[SF2_ITEM_OUT_REAL_PRICE]=price;
        result.extra[SF2_ITEM_OUT_PRICE_NUMBER]=(Sf2ItemText){price.data+prefix,price.length-prefix};
        result.extra[SF2_ITEM_OUT_PRICE_CURRENCY]=(Sf2ItemText){china ? "CNY" : "USD",3};
    }
    static const uint32_t output_for_input[SF2_ITEM_NUMBER_INPUTS] = {
        SF2_ITEM_OUT_PRICE_DIGITS,SF2_ITEM_OUT_IS_PAID,SF2_ITEM_OUT_LOTTERY,SF2_ITEM_OUT_SILENT,
        SF2_ITEM_OUT_CURRENCY_VALUE,SF2_ITEM_OUT_SHOP_VISIBLE,SF2_ITEM_OUT_HIDDEN,
        SF2_ITEM_OUT_LEVEL,SF2_ITEM_OUT_UPGRADE_LEVEL,SF2_ITEM_OUT_SPEND,SF2_ITEM_OUT_DELIVERY_TIME,
        SF2_ITEM_OUT_DELIVERY_DESCRIPTION,SF2_ITEM_OUT_MILESTONE,SF2_ITEM_OUT_ADD_PERCENT};
    for (uint32_t i=0; i<SF2_ITEM_NUMBER_INPUTS; ++i)
        if (present(in->number_present,i)) result.numbers[output_for_input[i]]=in->numbers[i];
    result.numbers[SF2_ITEM_OUT_HAS_LEVEL]=(uint32_t)present(in->number_present,SF2_ITEM_IN_LEVEL);
    result.numbers[SF2_ITEM_OUT_SHOP_VISIBLE]=1;
    result.numbers_defined=((1u << SF2_ITEM_NUMBER_OUTPUTS)-1) & ~(1u << SF2_ITEM_OUT_SHOP_SECONDARY);
    if (present(in->number_present,SF2_ITEM_IN_SHOP_HIDE)) {
        uint32_t hide=in->numbers[SF2_ITEM_IN_SHOP_HIDE], visible=hide<2 ? 1-hide : 0;
        result.numbers[SF2_ITEM_OUT_SHOP_VISIBLE]=visible;
        result.numbers[SF2_ITEM_OUT_SHOP_SECONDARY]=visible;
        result.numbers_defined |= 1u << SF2_ITEM_OUT_SHOP_SECONDARY;
    }
    result.numbers[SF2_ITEM_OUT_SPEND]=(uint32_t)(result.numbers[SF2_ITEM_OUT_SPEND] != 0);
    result.numbers[SF2_ITEM_OUT_DELIVERY_DESCRIPTION]=(uint32_t)(result.numbers[SF2_ITEM_OUT_DELIVERY_DESCRIPTION] != 0);
    memcpy(result.longs,in->longs,sizeof(result.longs));
    if (digits && digits <= 18) {
        uint64_t factor=(uint64_t)(float)pow(10.0,(double)digits);
        result.longs[SF2_ITEM_PRICE] *= factor;
    }
    result.attribute_count=count;
    if (count) memcpy(attributes,source,(size_t)count*sizeof(*attributes));
    *out=result;
    return SF2_ANIM_OK;
}
