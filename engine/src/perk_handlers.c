#include "sf2/perk_handlers.h"
#include <errno.h>
#include <limits.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

static int valid(Sf2ItemText t) { return t.data || !t.length; }
static int same(Sf2ItemText a, Sf2ItemText b)
{
    return a.length == b.length && (!a.length || !memcmp(a.data,b.data,a.length));
}
static int is(Sf2ItemText t, const char *s) { return same(t,(Sf2ItemText){s,strlen(s)}); }
static Sf2AnimResult text(Sf2ItemText t,char *out,size_t cap,size_t *n)
{
    if (!valid(t)) return SF2_ANIM_ARGUMENT;
    if (t.length >= cap) return SF2_ANIM_RANGE;
    if (t.length) memcpy(out,t.data,t.length);
    out[t.length]=0; *n=t.length; return SF2_ANIM_OK;
}
static float real(uint32_t bits) { float x; memcpy(&x,&bits,4); return x; }
static int32_t signed_bits(uint32_t bits) { int32_t x; memcpy(&x,&bits,4); return x; }
static uint32_t arm_unsigned(float x)
{
    if (!(x > 0.0f)) return 0;
    if ((double)x >= 4294967295.0) return UINT32_MAX;
    return (uint32_t)x;
}
Sf2AnimResult sf2_perk_random_integer(uint32_t *state,uint32_t lo,uint32_t hi,uint32_t *value)
{
    if (!state || !value || state == value) return SF2_ANIM_ARGUMENT;
    uint32_t scale_bits, bits;
    float width=(float)(hi-lo);
    memcpy(&scale_bits,&width,4);
    Sf2AnimResult r=sf2_perk_uniform(state,&scale_bits,&bits);
    if (!r) *value=lo+arm_unsigned(real(bits));
    return r;
}
static Sf2AnimResult integer(Sf2ItemText t,int32_t *v)
{
    char s[352];
    if (!valid(t)) return SF2_ANIM_ARGUMENT;
    if (t.length >= sizeof s) return SF2_ANIM_RANGE;
    if (t.length) memcpy(s,t.data,t.length);
    s[t.length]=0; errno=0;
    long x=strtol(s,NULL,10);
    if (errno == ERANGE || x < INT32_MIN || x > INT32_MAX) return SF2_ANIM_RANGE;
    *v=(int32_t)x; return SF2_ANIM_OK;
}
static int32_t level(const Sf2PerkHandlers *s)
{
    return s->level_override ? s->override_level : s->level_info_present ? s->info_level : 0;
}
static Sf2AnimResult selected(const Sf2PerkHandlers *s,const Sf2PerkStringQuery *q,uint32_t *index)
{
    if (!s->base || s->actor_count != s->base->queries.numbers.actor_count ||
        (!s->actors && s->actor_count) || (!s->base->queries.numbers.actors && s->actor_count))
        return SF2_ANIM_ARGUMENT;
    uint32_t i=s->base->queries.numbers.me;
    if (i == UINT32_MAX) return SF2_ANIM_END;
    if (i >= s->actor_count) return SF2_ANIM_RANGE;
    if (is(q->value,"Enemy")) i=s->base->queries.numbers.actors[i].enemy;
    if (i == UINT32_MAX) return SF2_ANIM_END;
    if (i >= s->actor_count) return SF2_ANIM_RANGE;
    *index=i; return SF2_ANIM_OK;
}
static Sf2AnimResult node(const Sf2PerkHandlers *s,uint32_t actor,uint32_t index,uint32_t out[3])
{
    if (actor >= s->actor_count) return SF2_ANIM_RANGE;
    const Sf2PerkPositionScene *sc=&s->actors[actor].scene;
    if ((!sc->nodes && sc->node_count) || index >= sc->node_count) return SF2_ANIM_RANGE;
    memcpy(out,sc->nodes[index].position,12); return SF2_ANIM_OK;
}
static Sf2AnimResult named(const Sf2PerkHandlers *s,uint32_t actor,Sf2ItemText name,uint32_t out[3])
{
    if (actor >= s->actor_count) return SF2_ANIM_RANGE;
    const Sf2PerkPositionScene *sc=&s->actors[actor].scene;
    if ((!sc->nodes && sc->node_count) || !valid(sc->cached_name)) return SF2_ANIM_ARGUMENT;
    if (sc->cached_node != UINT32_MAX && same(sc->cached_name,name))
        return node(s,actor,sc->cached_node,out);
    for (uint32_t i=0;i<sc->node_count;++i) {
        if (!valid(sc->nodes[i].name)) return SF2_ANIM_ARGUMENT;
        if (same(sc->nodes[i].name,name)) return node(s,actor,i,out);
    }
    return SF2_ANIM_RANGE; /* original dereferences a missing node */
}
static Sf2AnimResult coord(const Sf2PerkHandlers *s,const Sf2PerkStringQuery *q,double *value)
{
    if (q->argument_count < 2) { *value=-10000; return SF2_ANIM_OK; }
    uint32_t selected_actor;
    Sf2AnimResult r=selected(s,q,&selected_actor);
    if (r) return r == SF2_ANIM_END ? SF2_ANIM_RANGE : r;
    Sf2ItemText player=q->arguments[0], object=q->arguments[1];
    Sf2ItemText name=q->argument_count > 2 ? q->arguments[2] : (Sf2ItemText){"",0};
    uint32_t kind=is(object,"Nodes") ? 1U : is(object,"Pivot") ? 2U :
        is(object,"Wall") ? 3U : is(object,"Floor") ? 4U : is(object,"COM") ? 5U : 0U;
    if (!kind) {
        Sf2PerkObjectMisses *m=s->object_misses;
        if (!m || (!m->names && m->capacity) || (!m->storage && m->size) ||
            m->count > m->capacity || m->used > m->size) return SF2_ANIM_ARGUMENT;
        uint32_t i=0;
        for (;i<m->count;++i) {
            if (!valid(m->names[i])) return SF2_ANIM_ARGUMENT;
            if (same(object,m->names[i])) break;
        }
        if (i == m->count) {
            if (m->count == m->capacity || object.length >= m->size-m->used) return SF2_ANIM_RANGE;
            char *name=m->storage+m->used;
            if (object.length) memcpy(name,object.data,object.length);
            name[object.length]=0;
            m->names[m->count++]=(Sf2ItemText){name,object.length};
            m->used+=object.length+1;
        }
    }
    uint32_t model=is(player,"Me") ? 1U : is(player,"Enemy") ? 2U :
        is(player,"Parent") ? 3U : is(player,"Child") ? 4U : is(player,"Both") ? 5U : 0U;
    if (!(is(player,"Null") || model)) return SF2_ANIM_UNSUPPORTED;
    uint32_t xyz[3]={0,0,0};
    const Sf2PerkHandlerActor *a=&s->actors[selected_actor];
    if (kind == 1) {
        if (model == 1 || model == 2) {
            uint32_t actor=model == 1 ? selected_actor : s->base->queries.numbers.actors[selected_actor].enemy;
            r=named(s,actor,name,xyz);
            if (r) return r;
        }
    } else if (kind) {
        if (model > 3) return SF2_ANIM_UNSUPPORTED;
        uint32_t slot=model > 1 ? model-1 : 0;
        const Sf2PerkPositionRecord *p=&a->positions[slot];
        if (kind == 3) {
            uint32_t end=(is(name,"Back") != (a->facing[slot] > 0)) ? 2U : 0U;
            float x=real(p->wall[end])+(float)a->wall_offset_facing*0.0f;
            float y=real(p->wall[end+1])-0.0f;
            memcpy(xyz,&x,4); memcpy(xyz+1,&y,4);
        } else if (kind == 4) {
            xyz[1]=UINT32_C(0x80000000);
        } else {
            if (kind == 2 && ((model < 2 && a->child_position) || (model == 3 && !a->child_position)))
                return SF2_ANIM_RANGE; /* unbound child cache / invalid base Parent */
            if (kind == 2 && p->pivot_node != UINT32_MAX) {
                r=node(s,p->pivot_actor,p->pivot_node,xyz);
                if (r) return r;
            } else if (kind == 5) {
                if (p->scene_actor >= s->actor_count) return SF2_ANIM_RANGE;
                memcpy(xyz,s->actors[p->scene_actor].scene.center,12);
            }
            float x=real(xyz[0])+(float)a->facing[0]*0.0f;
            float y=real(xyz[1])-0.0f;
            memcpy(xyz,&x,4); memcpy(xyz+1,&y,4);
        }
    } /* unknown Object inserts 0 into MovesMaps and returns global zero vector */
    uint32_t axis=is(q->name,"CoordX") ? 0U : is(q->name,"CoordY") ? 1U : 2U;
    if (kind != 1 && axis == 1) xyz[1]^=UINT32_C(0x80000000); /* 4a481fe8 */
    *value=(double)real(xyz[axis]); return SF2_ANIM_OK;
}
static uint32_t comparison(Sf2ItemText name)
{
    return is(name,"Equal") ? 1U : is(name,"Greater") ? 2U : is(name,"GreaterEqual") ? 3U :
        is(name,"Less") ? 4U : is(name,"LessEqual") ? 5U : 0U;
}
static Sf2AnimResult compare(const Sf2PerkHandlers *s,const Sf2PerkStringQuery *q,uint32_t code,double *value)
{
    /* 4a219140 skips empty comma fields. Aliases append their name to value;
     * explicit Compare takes the third nonempty field, ignoring later fields. */
    Sf2ItemText fields[3]; uint32_t count=0;
    for (size_t i=0;i<q->value.length && count<3;) {
        if (q->value.data[i] == ',') { ++i; continue; }
        size_t first=i;
        while (i<q->value.length && q->value.data[i] != ',') ++i;
        fields[count++]=(Sf2ItemText){q->value.data+first,i-first};
    }
    if (code && count == 2) fields[count++]=q->name;
    *value=0;
    if (count < 3) return SF2_ANIM_OK;
    code=comparison(fields[2]);
    double a,b;
    Sf2AnimResult ra=sf2_perk_numeric_text(fields[0],s->numeric_scratch,s->numeric_scratch_size,&a);
    Sf2AnimResult rb=sf2_perk_numeric_text(fields[1],s->numeric_scratch,s->numeric_scratch_size,&b);
    if (ra && ra != SF2_ANIM_FORMAT) return ra;
    if (rb && rb != SF2_ANIM_FORMAT) return rb;
    if (!ra && !rb) {
        uint32_t result=sf2_perk_numeric_compare(&a,&b,code);
        *value=(double)result;
    } else if (ra && rb) {
        /* Text equality ignores the operator, including unknown operators. */
        *value=(double)same(fields[0],fields[1]);
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_handlers_resolve(void *context,const Sf2PerkStringQuery *q,
    char *out,size_t cap,size_t *n)
{
    if (!context || !q || !out || !n || !valid(q->name) || !valid(q->property) ||
        !valid(q->value) || (!q->arguments && q->argument_count)) return SF2_ANIM_ARGUMENT;
    Sf2PerkHandlers *s=context;
    if (!s->base) return SF2_ANIM_ARGUMENT;
    if (q->kind != 1) return SF2_ANIM_END;
    for (uint32_t i=0;i<q->argument_count;++i) if (!valid(q->arguments[i])) return SF2_ANIM_ARGUMENT;
    double value; int32_t precision=0;
    if (is(q->name,"CoordX") || is(q->name,"CoordY") || is(q->name,"CoordZ")) {
        Sf2AnimResult r=coord(s,q,&value);
        if (r) return r;
        precision=q->argument_count < 2 ? 0 : 16;
    } else if (is(q->name,"Player")) {
        if (!is(q->property,"Level")) return SF2_ANIM_END;
        value=(double)level(s);
    } else if (is(q->name,"PlayerParameter") && is(q->property,"Style")) {
        uint32_t actor; Sf2AnimResult r=selected(s,q,&actor);
        if (r) return r;
        return text(s->actors[actor].style,out,cap,n);
    } else if (is(q->name,"RandomAspect")) {
        if (q->argument_count < 2) value=0;
        else {
            if (!s->utc || (!s->level_entries && s->level_entry_count)) return SF2_ANIM_ARGUMENT;
            int32_t lo,hi;
            Sf2AnimResult r=integer(q->arguments[0],&lo);
            if (!r) r=integer(q->arguments[1],&hi);
            if (r) return r;
            s->base->random_state=(uint32_t)s->utc(s->utc_context);
            uint32_t sample;
            r=sf2_perk_random_integer(&s->base->random_state,(uint32_t)lo,(uint32_t)hi+1U,&sample);
            if (r) return r;
            int32_t lv=level(s),shift=0;
            for (uint32_t i=0;i<s->level_entry_count;++i) {
                const Sf2PerkLevelEntry *e=s->level_entries+i;
                if (e->exact ? lv == e->level : e->minimum <= lv && lv <= e->maximum) {
                    shift=e->value; break;
                }
            }
            value=(double)signed_bits(sample+(uint32_t)shift);
        }
    } else if (is(q->name,"Abs")) {
        Sf2AnimResult r=sf2_perk_numeric_text(q->value,s->numeric_scratch,s->numeric_scratch_size,&value);
        if (r == SF2_ANIM_FORMAT) value=0;
        else if (r) return r;
        value=fabs(value); precision=16;
    } else if (is(q->name,"Compare") || comparison(q->name)) {
        Sf2AnimResult r=compare(s,q,comparison(q->name),&value);
        if (r) return r;
    } else return sf2_perk_context_resolve(s->base,q,out,cap,n);
    return sf2_perk_format_number(&value,precision,out,cap,n);
}
