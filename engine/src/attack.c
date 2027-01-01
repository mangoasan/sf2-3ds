#include "sf2/attack.h"
#include <string.h>

_Static_assert(sizeof(Sf2Attack) == 112, "Attack portable layout");
_Static_assert(sizeof(Sf2AttackHit) == 16, "Hit layout");
_Static_assert(sizeof(Sf2AttackFactor) == 12, "factor layout");

static uint32_t u32(const uint8_t *p)
{
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}
static float f32(const uint8_t *p)
{
    uint32_t bits = u32(p); float result; memcpy(&result, &bits, 4); return result;
}
static Sf2SceneText text_at(const uint8_t *p) { return (Sf2SceneText){u32(p),u32(p+4)}; }
static Sf2AttackRange range_at(const uint8_t *p) { return (Sf2AttackRange){u32(p),u32(p+4)}; }
static int range_valid(Sf2AttackRange r, uint32_t count) { return r.first <= count && r.count <= count-r.first; }
static int text_valid(const Sf2Attacks *s, Sf2SceneText t)
{
    if (t.offset > s->strings_size || t.length > s->strings_size-t.offset) return 0;
    const uint8_t *p = s->data + s->strings_offset + t.offset;
    for (uint32_t i=0;i<t.length;++i) if (!p[i]) return 0;
    return 1;
}

Sf2AnimResult sf2_attack_at(const Sf2Attacks *s, uint32_t index, Sf2Attack *out)
{
    if (!s || !s->data || !out) return SF2_ANIM_ARGUMENT;
    if (index >= s->attack_count) return SF2_ANIM_RANGE;
    const uint8_t *p = s->data + s->attacks_offset + (size_t)index*112;
    out->interval = (Sf2Interval){(int32_t)u32(p),(int32_t)u32(p+4),u32(p+8),u32(p+12)};
    out->name=text_at(p+16); out->owner_move=text_at(p+24); out->body_part=text_at(p+32);
    out->damage_value=f32(p+40); out->impulse=(Sf2Vec3){f32(p+44),f32(p+48),f32(p+52)};
    out->combo_time=u32(p+56); out->flags=u32(p+60);
    out->parts=range_at(p+64); out->hits=range_at(p+72);
    out->ignore_block_names=range_at(p+80); out->ignore_invulnerable_names=range_at(p+88);
    out->damage_factors=range_at(p+96); out->defense_names=range_at(p+104);
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_attack_name_at(const Sf2Attacks *s, uint32_t index, Sf2SceneText *out)
{
    if (!s || !s->data || !out) return SF2_ANIM_ARGUMENT;
    if (index >= s->name_count) return SF2_ANIM_RANGE;
    *out=text_at(s->data+s->names_offset+(size_t)index*8); return SF2_ANIM_OK;
}
Sf2AnimResult sf2_attack_hit_at(const Sf2Attacks *s, uint32_t index, Sf2AttackHit *out)
{
    if (!s || !s->data || !out) return SF2_ANIM_ARGUMENT;
    if (index >= s->hit_count) return SF2_ANIM_RANGE;
    const uint8_t *p=s->data+s->hits_offset+(size_t)index*16;
    *out=(Sf2AttackHit){text_at(p),(int32_t)u32(p+8),(int32_t)u32(p+12)}; return SF2_ANIM_OK;
}
Sf2AnimResult sf2_attack_factor_at(const Sf2Attacks *s, uint32_t index, Sf2AttackFactor *out)
{
    if (!s || !s->data || !out) return SF2_ANIM_ARGUMENT;
    if (index >= s->factor_count) return SF2_ANIM_RANGE;
    const uint8_t *p=s->data+s->factors_offset+(size_t)index*12;
    *out=(Sf2AttackFactor){text_at(p),f32(p+8)}; return SF2_ANIM_OK;
}
Sf2AnimResult sf2_attack_text(const Sf2Attacks *s, Sf2SceneText t, const char **out, size_t *length)
{
    if (!s || !s->data || !out || !length) return SF2_ANIM_ARGUMENT;
    if (!text_valid(s,t)) return SF2_ANIM_RANGE;
    *out=(const char *)(s->data+s->strings_offset+t.offset); *length=t.length; return SF2_ANIM_OK;
}

Sf2AnimResult sf2_attacks_open(Sf2Attacks *out, const void *input, size_t size)
{
    if (!out) return SF2_ANIM_ARGUMENT;
    memset(out,0,sizeof(*out));
    if (!input) return SF2_ANIM_ARGUMENT;
    if (size < 44) return SF2_ANIM_TRUNCATED;
    if (size > UINT32_MAX) return SF2_ANIM_RANGE;
    const uint8_t *p=input;
    if (memcmp(p,"SFA1",4)) return SF2_ANIM_FORMAT;
    Sf2Attacks s={p,size,u32(p+4),u32(p+8),u32(p+12),u32(p+16),
        u32(p+20),u32(p+24),u32(p+28),u32(p+32),u32(p+36),u32(p+40)};
    uint64_t offset=44;
    if (s.attacks_offset != offset) return SF2_ANIM_FORMAT;
    offset += (uint64_t)s.attack_count*112;
    if (s.names_offset != offset) return SF2_ANIM_FORMAT;
    offset += (uint64_t)s.name_count*8;
    if (s.hits_offset != offset) return SF2_ANIM_FORMAT;
    offset += (uint64_t)s.hit_count*16;
    if (s.factors_offset != offset) return SF2_ANIM_FORMAT;
    offset += (uint64_t)s.factor_count*12;
    if (s.strings_offset != offset) return SF2_ANIM_FORMAT;
    offset += s.strings_size;
    if (offset != size) return SF2_ANIM_FORMAT;
    for (uint32_t i=0;i<s.name_count;++i)
        if (!text_valid(&s,text_at(p+s.names_offset+(size_t)i*8))) return SF2_ANIM_FORMAT;
    for (uint32_t i=0;i<s.hit_count;++i)
        if (!text_valid(&s,text_at(p+s.hits_offset+(size_t)i*16))) return SF2_ANIM_FORMAT;
    for (uint32_t i=0;i<s.factor_count;++i)
        if (!text_valid(&s,text_at(p+s.factors_offset+(size_t)i*12))) return SF2_ANIM_FORMAT;
    for (uint32_t i=0;i<s.attack_count;++i) {
        Sf2Attack a;
        if (sf2_attack_at(&s,i,&a) != SF2_ANIM_OK) return SF2_ANIM_FORMAT;
        if (a.interval.start > a.interval.end || a.interval.type > 7 || a.flags > 31 ||
            !text_valid(&s,a.name) || !text_valid(&s,a.owner_move) || !text_valid(&s,a.body_part) ||
            !range_valid(a.parts,s.name_count) || !range_valid(a.hits,s.hit_count) ||
            !range_valid(a.ignore_block_names,s.name_count) || !range_valid(a.ignore_invulnerable_names,s.name_count) ||
            !range_valid(a.damage_factors,s.factor_count) || !range_valid(a.defense_names,s.name_count) ||
            !!(a.flags & SF2_ATTACK_HAS_PARTS) != !!a.parts.count) return SF2_ANIM_FORMAT;
        for (uint32_t j=0;j<a.hits.count;++j) {
            Sf2AttackHit h;
            if (sf2_attack_hit_at(&s,a.hits.first+j,&h) != SF2_ANIM_OK) return SF2_ANIM_FORMAT;
            if (h.start<a.interval.start || h.start>a.interval.end || h.end<a.interval.start || h.end>a.interval.end)
                return SF2_ANIM_FORMAT;
        }
    }
    *out=s; return SF2_ANIM_OK;
}

Sf2AnimResult sf2_attack_select_hit(const Sf2Attacks *s, const Sf2Attack *a, int32_t frame, uint32_t *out)
{
    if (!s || !s->data || !a || !out) return SF2_ANIM_ARGUMENT;
    if (!range_valid(a->hits,s->hit_count)) return SF2_ANIM_RANGE;
    *out=SF2_ATTACK_NOT_FOUND;
    for (uint32_t i=0;i<a->hits.count;++i) {
        Sf2AttackHit h;
        if (sf2_attack_hit_at(s,a->hits.first+i,&h) != SF2_ANIM_OK) return SF2_ANIM_RANGE;
        if (h.start<=frame && frame<=h.end) { *out=a->hits.first+i; return SF2_ANIM_OK; }
    }
    return SF2_ANIM_END;
}

static int name_matches(const uint8_t *part, uint32_t length, const char *edge, size_t edge_length, uint32_t mirrored)
{
    if (length != edge_length) return 0;
    for (uint32_t i=0;i<length;++i) {
        uint8_t c=part[i];
        if (mirrored && length>=2 && i==length-1 && part[length-2]=='_') {
            if (c=='1') c='2'; else if (c=='2') c='1';
        }
        if (c != (uint8_t)edge[i]) return 0;
    }
    return 1;
}

Sf2AnimResult sf2_attack_append_edges(const Sf2Attacks *s, const Sf2Attack *a,
    const Sf2Scene *scene, const Sf2SceneEdge *edges, uint32_t edge_count,
    uint32_t mirrored, uint32_t *output, size_t capacity, size_t *count)
{
    if (!s || !s->data || !a || !scene || !scene->data || (!edges && edge_count) || !count || (!output && capacity))
        return SF2_ANIM_ARGUMENT;
    if (mirrored>1 || edge_count != scene->edge_count || *count>capacity || !range_valid(a->parts,s->name_count))
        return SF2_ANIM_RANGE;
    for (uint32_t i=0;i<edge_count;++i) {
        const char *text; size_t length;
        if (sf2_scene_text(scene,edges[i].name,&text,&length) != SF2_SCENE_OK) return SF2_ANIM_FORMAT;
    }
    size_t base=*count, needed=base;
    for (unsigned pass=0;pass<2;++pass) {
        size_t next=base;
        for (uint32_t i=0;i<a->parts.count;++i) {
            Sf2SceneText part;
            if (sf2_attack_name_at(s,a->parts.first+i,&part) != SF2_ANIM_OK) return SF2_ANIM_RANGE;
            if (!text_valid(s,part)) return SF2_ANIM_FORMAT;
            const uint8_t *text=s->data+s->strings_offset+part.offset;
            for (uint32_t j=0;j<edge_count;++j) {
                const char *name; size_t length;
                if (sf2_scene_text(scene,edges[j].name,&name,&length) != SF2_SCENE_OK) return SF2_ANIM_FORMAT;
                if (name_matches(text,part.length,name,length,mirrored)) {
                    if (next==SIZE_MAX) return SF2_ANIM_RANGE;
                    if (pass) output[next]=j;
                    ++next; break;
                }
            }
        }
        if (!pass) { needed=next; if (needed>capacity) return SF2_ANIM_RANGE; }
    }
    *count=needed; return SF2_ANIM_OK;
}
