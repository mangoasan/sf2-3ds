#include "sf2/pow2.h"
#include "sf2/perk_modifier.h"
#include <string.h>
#include <stdlib.h>
#include <limits.h>
#include <math.h>
static int valid(Sf2ItemText t) { return !t.length || t.data; }
static int eq(Sf2ItemText a,Sf2ItemText b) { return a.length==b.length && (!a.length || !memcmp(a.data,b.data,a.length)); }
static int literal(Sf2ItemText a,const char *s) { return eq(a,(Sf2ItemText){s,strlen(s)}); }
static int32_t signed32(uint32_t x) { return x<=INT32_MAX?(int32_t)x:(int32_t)((int64_t)x-4294967296LL); }
static float f32(uint32_t x) { float f;memcpy(&f,&x,4);return f; }
static uint32_t bits(float f) { uint32_t x;memcpy(&x,&f,4);return x; }
static uint32_t arm_int(double x) { return isnan(x)?0u:x>=2147483647.0?0x7fffffffu:x<=-2147483648.0?0x80000000u:(uint32_t)(int32_t)x; }
Sf2AnimResult sf2_perk_action_kind(Sf2ItemText tag,uint32_t *kind) {
    static const char *const tags[]={"ModIcon","", "ModAttributes","ClearMods","ModFlag","DisableInterval","AddBullets","AddMagicCharge","SetHit","SetModFrames","ApplyModEffect","ModHealthChange","Provoke","Lifesteal","ModInvisibility","SetTactic","ModVariable","SetVariable","SetCooldown","ChangeImpulse","ChangeHitEffectScale","ChangeAdditionalDamageValue"};
    if (!kind || !valid(tag)) return SF2_ANIM_ARGUMENT;
    for (uint32_t i=0;i<sizeof tags/sizeof tags[0];++i) if (*tags[i] && literal(tag,tags[i])) { *kind=i+1;return SF2_ANIM_OK; }
    return SF2_ANIM_END;
}
Sf2AnimResult sf2_perk_mod_payload(Sf2PerkModPayload *out,const Sf2PerkModRequest *r,
    const Sf2ItemText *defs,size_t count,Sf2PerkParameter *attrs,size_t capacity) {
    if (!out || !r || (count&&!defs) || (r->count&&!r->attributes) || (capacity&&!attrs) || !valid(r->player) || !valid(r->name) || !valid(r->namespace_name) || !valid(r->frames)) return SF2_ANIM_ARGUMENT;
    if (count>SIZE_MAX/sizeof *defs || r->count>SIZE_MAX/sizeof *r->attributes || capacity>SIZE_MAX/sizeof *attrs) return SF2_ANIM_RANGE;
    uint32_t kind;Sf2AnimResult status=sf2_perk_action_kind(r->tag,&kind);if (status) return status;
    if (kind!=1 && kind!=3 && kind!=4 && kind!=5 && kind!=6 && kind!=7 && kind!=8 && kind!=9 && kind!=10 && kind!=11 && kind!=12 && kind!=13 && kind!=14 && kind!=15 && kind!=16 && kind!=17 && kind!=18 && kind!=19 && kind!=20 && kind!=21 && kind!=22) return SF2_ANIM_UNSUPPORTED;
    for (size_t j=0;j<r->count;++j) if (!valid(r->attributes[j].name) || !valid(r->attributes[j].value)) return SF2_ANIM_ARGUMENT;
    size_t n=kind==18?3u:(kind==7||kind==8||kind==17)?1u:0u;
    const Sf2PerkParameter *hit_damage=NULL;
    if (kind==9) for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,"Damage")) { if (r->attributes[j].value.length) { hit_damage=&r->attributes[j];n=1u; } break; }
    for (size_t i=0;i<count;++i) {
        if (!valid(defs[i])) return SF2_ANIM_ARGUMENT;
        for (size_t j=0;kind==3 && j<r->count;++j) if (eq(defs[i],r->attributes[j].name)) { ++n;break; }
    }
    if (n>capacity) return SF2_ANIM_RANGE;
    uint32_t impulse[3]={0},scale=0,additional_damage=0,hit_flags[4]={0},lifesteal_damage_part=0,health_change=0,effect_type=0,icon_show=0,icon_ver=0;
    if (kind==1) {
        for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,"ShowExpiration")) {
            status=sf2_perk_xml_bool(r->attributes[j].value,&icon_show);if (status) return status;break;
        }
        for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,"ExpirationVer")) {
            status=sf2_perk_cooldown_integer(r->attributes[j].value,&icon_ver);if (status) return status;break;
        }
    }
    if (kind==9) {
        static const char *const names[]={"Critical","Block","Shock","Disarm"};
        for (unsigned i=0;i<4;++i) {
            hit_flags[i]=0xffffffffu;
            for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,names[i])) {
                status=sf2_perk_cooldown_integer(r->attributes[j].value,&hit_flags[i]);if (status) return status;break;
            }
        }
    }
    if (kind==11) for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,"Type")) {
        if (literal(r->attributes[j].value,"Pulse")) effect_type=1u;
        break;
    }
    if (kind==12) for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,"PerFrameValue")) {
        status=sf2_perk_xml_float(r->attributes[j].value,r->numeric_scratch,r->numeric_size,&health_change);if (status) return status;break;
    }
    if (kind==14) for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,"DamagePart")) {
        status=sf2_perk_xml_float(r->attributes[j].value,r->numeric_scratch,r->numeric_size,&lifesteal_damage_part);if (status) return status;break;
    }
    if (kind==20) {
        static const char *const names[]={"MultiplierX","MultiplierY","MultiplierZ"};
        for (unsigned i=0;i<3;++i) for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,names[i])) {
            status=sf2_perk_xml_float(r->attributes[j].value,r->numeric_scratch,r->numeric_size,&impulse[i]);if (status) return status;break;
        }
    }
    if (kind==21) for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,"Scale")) {
        status=sf2_perk_xml_float(r->attributes[j].value,r->numeric_scratch,r->numeric_size,&scale);if (status) return status;break;
    }
    if (kind==22) for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,"Value")) {
        status=sf2_perk_xml_float(r->attributes[j].value,r->numeric_scratch,r->numeric_size,&additional_damage);if (status) return status;break;
    }
    size_t k=0;uint32_t bounds=0,cooldown_frames=0;Sf2ItemText button={"",0};
    Sf2ItemText interval_name={"",0},interval_type={"",0},bullet_type={"",0},provoke_trigger={"",0},icon_image={"",0},icon_stack={"",0};
    if (kind==1) {
        for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,"Image")) { icon_image=r->attributes[j].value;break; }
        for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,"Stack")) { icon_stack=r->attributes[j].value;break; }
    }
    if (kind==6) {
        for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,"IntervalName")) { interval_name=r->attributes[j].value;break; }
        for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,"IntervalType")) { interval_type=r->attributes[j].value;break; }
    }
    if (kind==7) {
        for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,"BulletType")) { bullet_type=r->attributes[j].value;break; }
    }
    if (kind==13) {
        for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,"Trigger")) { provoke_trigger=r->attributes[j].value;break; }
    }
    if (kind==19) {
        status=sf2_perk_cooldown_integer(r->frames,&cooldown_frames);if (status) return status;
        for (size_t j=0;j<r->count;++j) if (literal(r->attributes[j].name,"Button")) { button=r->attributes[j].value;break; }
    }
    if (kind==7 || kind==8 || kind==17 || kind==18) {
        static const char *const names[]={"Value","MinValue","MaxValue"};
        for (size_t i=0;i<n;++i) {
            attrs[i]=(Sf2PerkParameter){{names[i],strlen(names[i])},{"",0}};
            for (size_t j=0;j<r->count;++j) if (eq(r->attributes[j].name,attrs[i].name)) {
                attrs[i]=r->attributes[j];if (i) bounds|=1u<<(i-1);break;
            }
        }
    }
    if (kind==9 && hit_damage) attrs[0]=*hit_damage;
    for (size_t i=0;i<count;++i) for (size_t j=0;kind==3 && j<r->count;++j) if (eq(defs[i],r->attributes[j].name)) { attrs[k++]=r->attributes[j];break; }
    *out=(Sf2PerkModPayload){kind,(!r->player.length||literal(r->player,"Me"))?1u:literal(r->player,"Enemy")?2u:0u,(kind==4||kind==6||kind==7||kind==8||kind==9||kind==10||kind==11||kind==13||kind==14||kind==16||kind==18||kind==19||kind==20||kind==21)?0u:1u,r->tag,r->name,r->namespace_name,r->frames,n,bounds,cooldown_frames,button,{impulse[0],impulse[1],impulse[2]},scale,additional_damage,interval_name,interval_type,{hit_flags[0],hit_flags[1],hit_flags[2],hit_flags[3]},bullet_type,provoke_trigger,lifesteal_damage_part,health_change,effect_type,icon_image,icon_stack,icon_show,icon_ver};
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_disable_interval(Sf2PerkLiveIntervals *v,Sf2ItemText name,Sf2ItemText type) {
    if (!valid(name) || !valid(type)) return SF2_ANIM_ARGUMENT;
    if (!name.length && !type.length) return SF2_ANIM_OK;
    if (!v) return SF2_ANIM_UNSUPPORTED;
    if (v->capacity>SIZE_MAX/sizeof *v->records || v->count>v->capacity) return SF2_ANIM_RANGE;
    if (v->count && !v->records) return SF2_ANIM_ARGUMENT;
    uint32_t kind=literal(type,"Attack")?4u:literal(type,"Block")?5u:literal(type,"Invulnerable")?6u:literal(type,"Invisible")?7u:0u;
    size_t end=v->count,erase_index=0;
    for (size_t cursor=0;cursor<end;++cursor) {
        const Sf2PerkConditionInterval *entry=v->records[cursor];
        if (!entry || (!type.length && !valid(entry->name))) return SF2_ANIM_ARGUMENT;
        if (type.length ? entry->type==kind : eq(entry->name,name)) {
            /* The original advances the raw cursor after erase but does NOT
             * advance erase_index. Old tail slots remain readable objects. */
            memmove(v->records+erase_index,v->records+erase_index+1,(v->count-erase_index-1)*sizeof *v->records);
            --v->count;
        } else ++erase_index;
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_action_integer(Sf2ItemText t,void *scratch,size_t size,uint32_t *value) {
    if (!value || !valid(t)) return SF2_ANIM_ARGUMENT;
    size_t i=0;while (i<t.length && (t.data[i]==' ' || (t.data[i]>='\t' && t.data[i]<='\r'))) ++i;
    uint32_t negative=0;
    if (i<t.length && (t.data[i]=='-' || t.data[i]=='+')) { negative=t.data[i]=='-';++i; }
    uint32_t limit=negative?0x80000000u:0x7fffffffu,n=0;
    for (;i<t.length && t.data[i]>='0' && t.data[i]<='9';++i) {
        uint32_t digit=(uint32_t)(t.data[i]-'0');
        n=n>(limit-digit)/10u?limit:n*10u+digit;
    }
    uint32_t v=negative?0u-n:n;
    if (!v) { double d;Sf2AnimResult s=sf2_perk_numeric_text(t,scratch,size,&d);if (s) return s;v=arm_int(d); }
    *value=v;return SF2_ANIM_OK;
}
/* Original newlib gethexnan 7ba028 for the double-width FPI (52 payload bits).
 * Its NaN prefix default is NEGATIVE and its payload grammar has hex digits
 * without 0x, including word-separated groups. Host/SDK strtod differ here. */
static uint32_t xml_nan(const char *text,size_t size,uint32_t *out) {
    size_t i=0;while (i<size && (text[i]==' ' || (text[i]>='\t' && text[i]<='\r'))) ++i;
    uint32_t negative=0;if (i<size && (text[i]=='-' || text[i]=='+')) { negative=text[i]=='-';++i; }
    if (size-i<3 || (text[i]!='n' && text[i]!='N') || (text[i+1]!='a' && text[i+1]!='A') || (text[i+2]!='n' && text[i+2]!='N')) return 0;
    i+=3;uint64_t raw=UINT64_C(0xfff8000000000000);
    if (i<size && text[i]=='(') {
        uint32_t w[2]={0},digits=0,previous=0,nibbles=0;unsigned p=1,last=1;int valid_payload=1;
        for (++i;i<size && text[i];++i) {
            unsigned char ch=(unsigned char)text[i];uint32_t digit;
            if (ch>='0' && ch<='9') digit=(uint32_t)(ch-'0');
            else if (ch>='a' && ch<='f') digit=(uint32_t)(ch-'a')+10u;
            else if (ch>='A' && ch<='F') digit=(uint32_t)(ch-'A')+10u;
            else {
                if (ch>32) { if (ch!=')') valid_payload=0;break; }
                if (previous<digits) {
                    if (p<last && nibbles<8) { w[p]|=w[p+1]<<(nibbles*4);w[p+1]>>=(8-nibbles)*4; }
                    if (p) { --p;last=p;w[p]=0;nibbles=0;previous=digits; }
                    else nibbles=8;
                }
                continue;
            }
            ++nibbles;++digits;
            if (nibbles>8) { if (!p) continue;--p;w[p]=0;nibbles=1; }
            w[p]=(w[p]<<4)|digit;
        }
        if (valid_payload && digits) {
            if (p<last && nibbles<8) { w[p]|=w[p+1]<<(nibbles*4);w[p+1]>>=(8-nibbles)*4; }
            if (p) { w[0]=w[1];w[1]=0; } else w[1]&=0xfffffu;
            if (!(w[0]|w[1])) w[0]=1;
            raw=UINT64_C(0x7ff0000000000000)|((uint64_t)w[1]<<32)|w[0];
        }
    }
    if (negative) raw^=UINT64_C(0x8000000000000000);
    double d;memcpy(&d,&raw,8);*out=bits((float)d);return 1;
}
Sf2AnimResult sf2_perk_xml_float(Sf2ItemText t,void *scratch,size_t size,uint32_t *out) {
    if (!out || !valid(t)) return SF2_ANIM_ARGUMENT;
    if (!t.length) { *out=0;return SF2_ANIM_OK; }
    if (!scratch) return SF2_ANIM_ARGUMENT;
    if (t.length>=size) return SF2_ANIM_RANGE;
    char *text=scratch;memcpy(text,t.data,t.length);text[t.length]=0;
    if (!xml_nan(text,t.length,out)) *out=bits((float)strtod(text,NULL));
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_cooldown_integer(Sf2ItemText t,uint32_t *out) {
    if (!out || !valid(t)) return SF2_ANIM_ARGUMENT;
    size_t i=0;while (i<t.length && (t.data[i]==' ' || (t.data[i]>='\t' && t.data[i]<='\r'))) ++i;
    /* Pugixml detects hex after '-' only. '+0x10' selects decimal and is 0. */
    size_t detect=i;if (detect<t.length && t.data[detect]=='-') ++detect;
    uint32_t base=detect+1<t.length && t.data[detect]=='0' && (t.data[detect+1]=='x'||t.data[detect+1]=='X')?16u:10u;
    uint32_t negative=0;if (i<t.length && (t.data[i]=='-'||t.data[i]=='+')) { negative=t.data[i]=='-';++i; }
    if (base==16 && i+1<t.length && t.data[i]=='0' && (t.data[i+1]=='x'||t.data[i+1]=='X')) i+=2;
    uint32_t n=0,limit=negative?0x80000000u:0x7fffffffu;
    for (;i<t.length;++i) {
        unsigned char ch=(unsigned char)t.data[i];uint32_t digit;
        if (ch>='0' && ch<='9') digit=(uint32_t)(ch-'0');
        else if (ch>='a' && ch<='f') digit=(uint32_t)(ch-'a')+10u;
        else if (ch>='A' && ch<='F') digit=(uint32_t)(ch-'A')+10u;
        else break;
        if (digit>=base) break;
        n=n>(limit-digit)/base?limit:n*base+digit;
    }
    *out=negative?0u-n:n;return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_xml_bool(Sf2ItemText t,uint32_t *out) {
    if (!out || !valid(t)) return SF2_ANIM_ARGUMENT;
    if (!t.length) { *out=0u;return SF2_ANIM_OK; }
    unsigned char ch=(unsigned char)t.data[0];
    *out=(ch=='1'||ch=='t'||ch=='T'||ch=='y'||ch=='Y')?1u:0u;
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_cooldown_apply(Sf2PerkCooldown *c,uint32_t target,Sf2ItemText button,uint32_t frames) {
    if (!c) return SF2_ANIM_UNSUPPORTED;
    if (!valid(button) || c->miss_count>c->miss_capacity || (c->miss_capacity&&!c->misses)) return SF2_ANIM_ARGUMENT;
    if (c->miss_capacity>SIZE_MAX/sizeof *c->misses) return SF2_ANIM_RANGE;
    static const char *const names[]={"Up","Up-Forward","Forward","Down-Forward","Down","Down-Back","Back","Up-Back","BigUp","BigDown","BigBack","BigForward","Punch","Kick","Ranged","Magic","RaidCharge","Super"};
    uint32_t key=0;for (uint32_t i=0;i<18;++i) if (literal(button,names[i])) { key=i+1;break; }
    if (!key) {
        size_t i;for (i=0;i<c->miss_count;++i) { if (!valid(c->misses[i])) return SF2_ANIM_ARGUMENT;if (eq(c->misses[i],button)) break; }
        if (i==c->miss_count) { if (i==c->miss_capacity) return SF2_ANIM_RANGE;c->misses[c->miss_count++]=button; }
        return SF2_ANIM_OK;
    }
    if (key!=13 && key!=14 && key!=15 && key!=17) return SF2_ANIM_OK;
    if (c->actor_count>SIZE_MAX/sizeof *c->actors || target>=c->actor_count || !c->actors) return SF2_ANIM_RANGE;
    uint32_t index=key==17?3u:key-13u;volatile Sf2PerkCooldownSlot *slot=&c->actors[target].slots[index];
    slot->active=0;slot->elapsed_bits=0; /* reset precedes notification */
    if (c->listener_count>SIZE_MAX/sizeof *c->listeners || (c->listener_count&&!c->listeners)) return SF2_ANIM_ARGUMENT;
    for (size_t i=0;i<c->listener_count;++i) if (c->listeners[i].actor==target) {
        Sf2PerkCooldownIndicator *indicators=c->listeners[i].indicators;if (!indicators) return SF2_ANIM_ARGUMENT;
        Sf2FightCooldownHud hud={{&indicators[0],&indicators[1],&indicators[2],NULL,&indicators[3]}};
        Sf2FightCooldownMessage message={key,0u,0u,UINT32_MAX};
        Sf2AnimResult status=sf2_fight_cooldown_notify(&hud,&message);
        if (status) return status;
    }
    slot->frames=signed32(frames)<1?1u:frames;slot->active=1;
    return SF2_ANIM_OK;
}
static Sf2AnimResult magic_validate_root(Sf2PerkMagic *mg,const Sf2PerkModActor *actors,size_t actor_count,uint32_t target,uint32_t *out_root) {
    if (!mg) return SF2_ANIM_UNSUPPORTED;
    if (!actors) return SF2_ANIM_ARGUMENT;
    if (actor_count>SIZE_MAX/sizeof *actors || mg->actor_count>SIZE_MAX/sizeof *mg->actors || mg->listener_count>SIZE_MAX/sizeof *mg->listeners) return SF2_ANIM_RANGE;
    if ((mg->actor_count&&!mg->actors) || (mg->listener_count&&!mg->listeners)) return SF2_ANIM_ARGUMENT;
    if (target>=mg->actor_count || target>=actor_count) return SF2_ANIM_RANGE;
    uint32_t root=target;
    for (size_t steps=0;mg->actors[root].parent!=UINT32_MAX;) {
        root=mg->actors[root].parent;
        if (root>=mg->actor_count || root>=actor_count || ++steps>=mg->actor_count) return SF2_ANIM_RANGE;
    }
    *out_root=root;
    return SF2_ANIM_OK;
}
static Sf2AnimResult magic_normalize_root(Sf2PerkMagic *mg,const Sf2PerkModActor *actors,uint32_t root) {
    /* 4a496e1c(target): recurses on parent (+0x620) to root, normalizes and notifies. */
    volatile Sf2PerkMagicActor *m=&mg->actors[root];
    uint32_t charge_bits=m->charge_bits,count=m->magic_bullet;
    /* VCMPE/BLT skips increment for both <1.0f and unordered NaN. */
    if (f32(charge_bits)>=1.0f) {
        count=count+1u;
        m->magic_bullet=count;
        m->charge_bits=0u;
        charge_bits=0u;
    }
    /* Signed >1 clamps magic_bullet to 1; negative counts remain unchanged. */
    if (signed32(count)>1) m->magic_bullet=1u;
    if (actors[root].is_player&255u) {
        uint32_t notify_bits=count==0u?charge_bits:0x3f800000u;
        for (size_t i=0;i<mg->listener_count;++i) {
            if (mg->listeners[i].actor!=root) continue;
            Sf2PerkCooldownIndicator *ind=mg->listeners[i].indicator;
            if (!ind) return SF2_ANIM_ARGUMENT;
            Sf2FightCooldownHud hud={{NULL,NULL,NULL,ind,NULL}};
            Sf2FightCooldownMessage message={16u,notify_bits,UINT32_MAX,UINT32_MAX};
            Sf2AnimResult status=sf2_fight_cooldown_notify(&hud,&message);
            if (status) return status;
        }
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_magic_charge_apply(Sf2PerkMagic *mg,const Sf2PerkModActor *actors,size_t actor_count,uint32_t target,uint32_t amount_bits) {
    uint32_t root;
    Sf2AnimResult status=magic_validate_root(mg,actors,actor_count,target,&root);
    if (status) return status;
    /* 4a496d3c(target, amount): operates on target directly (does not follow parent). */
    volatile Sf2PerkMagicActor *t=&mg->actors[target];
    if (t->magic_bullet==0u) {
        float sum=f32(amount_bits)+f32(t->charge_bits);
        if (sum>1.0f) t->charge_bits=0x3f800000u;
        else if (sum<0.0f) t->charge_bits=0u;
        else t->charge_bits=bits(sum);
    }
    return magic_normalize_root(mg,actors,root);
}
Sf2AnimResult sf2_perk_add_bullets_apply(Sf2PerkMagic *mg,const Sf2PerkModActor *actors,size_t actor_count,uint32_t target,Sf2ItemText bullet_type,uint32_t delta) {
    if (!valid(bullet_type)) return SF2_ANIM_ARGUMENT;
    /* 4a6fbbd8 checks exact BulletType=="MagicBullet" BEFORE touching target.
     * Any other BulletType (including RaidChargeBullet/empty/unknown) is a no-op
     * and tolerates a NULL target or absent magic binding. */
    if (!literal(bullet_type,"MagicBullet")) return SF2_ANIM_OK;
    uint32_t root;
    Sf2AnimResult status=magic_validate_root(mg,actors,actor_count,target,&root);
    if (status) return status;
    /* 4a496dd0(target, delta): operates on target directly (does not follow parent).
     * Negative signed delta writes magic_spends (+0x684) BEFORE magic_bullet (+0x6f0). */
    volatile Sf2PerkMagicActor *t=&mg->actors[target];
    uint32_t total=t->magic_bullet+delta;
    if (signed32(delta)<0) t->magic_spends=t->magic_spends+1u;
    t->magic_bullet=total;
    return magic_normalize_root(mg,actors,root);
}
Sf2AnimResult sf2_perk_invisibility_apply(Sf2PerkVisibility *vis,uint32_t fight_present,uint32_t target,uint32_t visible) {
    if (!fight_present) return SF2_ANIM_OK;
    if (!vis) return SF2_ANIM_UNSUPPORTED;
    if (vis->entry_count>SIZE_MAX/sizeof *vis->entries) return SF2_ANIM_RANGE;
    if (vis->entry_count && !vis->entries) return SF2_ANIM_ARGUMENT;
    if (target==UINT32_MAX) return SF2_ANIM_OK;
    for (size_t i=0;i<vis->entry_count;++i) {
        Sf2PerkVisibilityEntry *e=&vis->entries[i];
        if (e->actor!=target) continue;
        if (e->part_count>SIZE_MAX/sizeof *e->parts) return SF2_ANIM_RANGE;
        if (e->part_count && !e->parts) return SF2_ANIM_ARGUMENT;
        ((volatile Sf2PerkVisibilityEntry *)e)->visible=visible&255u;
        for (size_t j=0;j<e->part_count;++j) {
            for (unsigned k=0;k<3;++k) {
                volatile Sf2PerkVisibilitySprite *sp=e->parts[j].sprites[k];
                if (!sp) return SF2_ANIM_ARGUMENT;
                sp->visible=visible&255u;
                if (sp->batch_node && !(sp->recursive_dirty&255u)) {
                    sp->recursive_dirty=1u;
                    sp->dirty=1u;
                }
            }
        }
        return SF2_ANIM_OK;
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_tactic_apply(Sf2PerkTactics *t,uint32_t target,Sf2ItemText name) {
    if (!valid(name)) return SF2_ANIM_ARGUMENT;
    if (!t) return SF2_ANIM_UNSUPPORTED;
    if (t->entry_count>SIZE_MAX/sizeof *t->entries || t->actor_count>SIZE_MAX/sizeof *t->actor_tactics) return SF2_ANIM_RANGE;
    if ((t->entry_count&&!t->entries) || (t->actor_count&&!t->actor_tactics)) return SF2_ANIM_ARGUMENT;
    if (target>=t->actor_count) return SF2_ANIM_RANGE;
    for (size_t i=0;i<t->entry_count;++i) if (!valid(t->entries[i].name)) return SF2_ANIM_ARGUMENT;
    /* 4a42dcf4 compares strlen(name) == tactic_name.size() and memcmp == 0. */
    size_t c_len=0;while (c_len<name.length && name.data[c_len]!='\0') ++c_len;
    Sf2ItemText query={name.data,c_len};
    uint32_t handle=t->fallback_handle;
    for (size_t i=0;i<t->entry_count;++i) if (eq(t->entries[i].name,query)) { handle=t->entries[i].handle;break; }
    /* 4a443294 writes *(ai + 0x6c) = tactic ONLY when tactic != NULL (strne). */
    if (handle!=0u) ((volatile uint32_t *)t->actor_tactics)[target]=handle;
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_health_add(Sf2PerkHealth *h,uint32_t target,uint32_t delta_bits) {
    if (!h) return SF2_ANIM_UNSUPPORTED;
    if (h->actor_count>SIZE_MAX/sizeof *h->actors) return SF2_ANIM_RANGE;
    if (h->actor_count && !h->actors) return SF2_ANIM_ARGUMENT;
    if (target>=h->actor_count) return SF2_ANIM_RANGE;
    /* 4a40ab54 -> 4a2a1734: *(Fight->0x22c + 0x140) == 0 disables HP change and death write. */
    if (!h->fight_type) return SF2_ANIM_OK;
    volatile Sf2PerkHealthActor *a=&h->actors[target];
    /* 4a6d541c: ordered < 0 -> +0; else ordered > max_hp -> max_hp; else keep raw bits (-0, NaN). */
    volatile float sum=f32(a->health_bits)+f32(delta_bits);
    float hp=sum;
    uint32_t next_bits;
    if (hp<0.0f) next_bits=0u;
    else if (hp>f32(a->max_health_bits)) next_bits=a->max_health_bits;
    else next_bits=bits(hp);
    a->health_bits=next_bits;
    /* 4a6d54b8: VCMPE s15,#0 -> movhi 0/movls 1 -> ordered (hp <= 0.0f) is dead;
     * NaN yields HI (not dead). 4a40ab84 writes 1 ONLY when dead (strbne). */
    if (f32(next_bits)<=0.0f) a->is_dead=1u;
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_lifesteal_apply(Sf2PerkHealth *h,const Sf2PerkModActor *actors,size_t actor_count,
    const Sf2PerkHitFields *hits,uint32_t fight_present,uint32_t source,uint32_t target,uint32_t damage_part_bits) {
    if (!fight_present) return SF2_ANIM_OK;
    if (!h || !hits) return SF2_ANIM_UNSUPPORTED;
    if (!actors) return SF2_ANIM_ARGUMENT;
    if (actor_count>SIZE_MAX/sizeof *actors || h->actor_count>SIZE_MAX/sizeof *h->actors || actor_count>SIZE_MAX/sizeof *hits) return SF2_ANIM_RANGE;
    if (h->actor_count && !h->actors) return SF2_ANIM_ARGUMENT;
    if (target>=actor_count || target>=h->actor_count || source>=actor_count || source>=h->actor_count) return SF2_ANIM_RANGE;
    uint32_t target_enemy=actors[target].enemy,hit_player=h->actors[source].hit_player;
    if (target_enemy>=h->actor_count || hit_player>=h->actor_count) return SF2_ANIM_RANGE;
    /* Exact 4a6fb16c..4a6fb1a0 ARM VFP binary32 evaluation order. */
    volatile float scaled=f32(damage_part_bits)*f32(hits[source].damage_bits);
    volatile float ratio=f32(h->actors[target_enemy].damage_converter_bits)/f32(h->actors[hit_player].damage_converter_bits);
    volatile float delta=scaled*ratio;
    return sf2_perk_health_add(h,target,bits(delta));
}
Sf2AnimResult sf2_perk_mod_effect_apply(Sf2PerkModEffects *fx,const Sf2PerkModActor *actors,size_t actor_count,
    uint32_t fight_present,uint32_t target,const Sf2PerkModRecord *matched,uint32_t effect_type) {
    if (!fight_present) return SF2_ANIM_OK;
    if (!actors) return SF2_ANIM_ARGUMENT;
    if (actor_count>SIZE_MAX/sizeof *actors || target>=actor_count) return SF2_ANIM_RANGE;
    if (!fx) return SF2_ANIM_UNSUPPORTED;
    Sf2PerkIconPanel *panel=(actors[target].is_player&255u)?fx->player_panel:fx->enemy_panel;
    if (!panel) return SF2_ANIM_OK;
    if (panel->capacity>SIZE_MAX/sizeof *panel->icons || panel->count>panel->capacity) return SF2_ANIM_RANGE;
    if (panel->count && !panel->icons) return SF2_ANIM_ARGUMENT;
    for (size_t i=0;i<panel->count;++i) {
        if (panel->icons[i].record==matched && effect_type==1u) {
            volatile uint32_t *pulse=&panel->icons[i].pulse_count;
            *pulse=*pulse+1u;
        }
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_mod_icon_apply(Sf2PerkModEffects *fx,const Sf2PerkModActor *actors,size_t actor_count,
    uint32_t fight_present,const Sf2PerkModRecord *rec,uint32_t undo) {
    if (!rec || !rec->data) return SF2_ANIM_ARGUMENT;
    const Sf2PerkModData *d=rec->data;
    if (!valid(d->payload.icon_image) || !valid(d->payload.icon_stack) || !valid(d->perk_icon_dir) || !valid(d->perk_default_icon)) return SF2_ANIM_ARGUMENT;
    if (!fight_present) return SF2_ANIM_OK;
    if (!actors) return SF2_ANIM_ARGUMENT;
    if (actor_count>SIZE_MAX/sizeof *actors || rec->target>=actor_count) return SF2_ANIM_RANGE;
    if (!fx) return SF2_ANIM_UNSUPPORTED;
    Sf2PerkIconPanel *panel=(actors[rec->target].is_player&255u)?fx->player_panel:fx->enemy_panel;
    if (!panel) return SF2_ANIM_OK;
    if (undo) {
        /* 4a401fc8 -> 4a3f6888: linear scan for FIRST icon with +0x128 == rec;
         * writes active (+0x140) = 0 and fading (+0x141) = 1, then returns. */
        if (panel->capacity>SIZE_MAX/sizeof *panel->icons || panel->count>panel->capacity) return SF2_ANIM_RANGE;
        if (panel->count && !panel->icons) return SF2_ANIM_ARGUMENT;
        for (size_t i=0;i<panel->count;++i) {
            if (panel->icons[i].record==rec) {
                volatile Sf2PerkIcon *ic=&panel->icons[i];
                ic->active=0u;
                ic->fading=1u;
                return SF2_ANIM_OK;
            }
        }
        return SF2_ANIM_OK;
    }
    /* 4a401fa8 -> 4a3f8048 -> 4a3f7a20 graphical boundary: resolve exact icon_path
     * (Image empty -> parent+0x48 default_icon; Image non-empty -> parent+0x3c + Image + ".png")
     * and record the non-graphical add-icon handoff in caller-owned storage. */
    if (panel->add_capacity>SIZE_MAX/sizeof *panel->adds || panel->add_count>panel->add_capacity || panel->path_used>panel->path_capacity) return SF2_ANIM_RANGE;
    if ((panel->add_capacity && !panel->adds) || (panel->path_capacity && !panel->path_buffer)) return SF2_ANIM_ARGUMENT;
    if (panel->add_count==panel->add_capacity) return SF2_ANIM_RANGE;
    size_t need;
    if (!d->payload.icon_image.length) need=d->perk_default_icon.length;
    else {
        if (d->perk_icon_dir.length>SIZE_MAX-d->payload.icon_image.length || d->perk_icon_dir.length+d->payload.icon_image.length>SIZE_MAX-4u) return SF2_ANIM_RANGE;
        need=d->perk_icon_dir.length+d->payload.icon_image.length+4u;
    }
    if (need>panel->path_capacity-panel->path_used) return SF2_ANIM_RANGE;
    const char *path_ptr=need?(panel->path_buffer+panel->path_used):"";
    if (need) {
        char *dst=panel->path_buffer+panel->path_used;
        if (!d->payload.icon_image.length) {
            memcpy(dst,d->perk_default_icon.data,d->perk_default_icon.length);
        } else {
            if (d->perk_icon_dir.length) memcpy(dst,d->perk_icon_dir.data,d->perk_icon_dir.length);
            memcpy(dst+d->perk_icon_dir.length,d->payload.icon_image.data,d->payload.icon_image.length);
            memcpy(dst+d->perk_icon_dir.length+d->payload.icon_image.length,".png",4u);
        }
        panel->path_used+=need;
    }
    panel->adds[panel->add_count++]=(Sf2PerkIconAdd){rec,{path_ptr,need},d->payload.icon_stack,d->payload.icon_show_expiration&255u,d->payload.icon_expiration_ver};
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_mod_transform(const Sf2PerkModAspect *a,uint32_t raw,uint32_t level,uint32_t range,uint32_t step,uint32_t *out) {
    if (!a || !out) return SF2_ANIM_ARGUMENT;
    float x=((float)signed32(raw)-(float)signed32(level*step))/f32(range);
    float limit=f32(a->limit_bits),power=sf2_pow2f(x<0.0f?x:-x);
    *out=arm_int((double)(limit*(x<0.0f?power:2.0f-power)));return SF2_ANIM_OK;
}
/* A sum that almost vanishes is written as (-6e-06), 0+6e-06 or 0-6e-06. The parser of the original does not know the letter: it steps over it and
 * over what stands before the number, and answers mantissa - exponent (here 6 - 6). Measured on 0x4a6fb678, verify-perk-modvariable.py. */
static int stray_exponent(const char *s,double *out) {
    char *end;
    if (*s!='(') { double zero=strtod(s,&end);if (end==s || zero!=0.0) return 0;s=end;if (*s!='+' && *s!='-') return 0;++s; }
    uint32_t bracket=0;
    if (*s=='(') { ++s;bracket=1;if (*s++!='-') return 0; }
    double mantissa=0.0,scale=1.0;
    if (*s<'0' || *s>'9') return 0;
    while (*s>='0' && *s<='9') mantissa=mantissa*10.0+(double)(*s++-'0');
    if (*s=='.') for (++s;*s>='0' && *s<='9';++s) { mantissa=mantissa*10.0+(double)(*s-'0');scale*=10.0; }
    if (s[0]!='e' || s[1]!='-') return 0;
    s+=2;
    uint32_t digits=0;double exponent=0.0;
    for (;*s>='0' && *s<='9';++s,++digits) exponent=exponent*10.0+(double)(*s-'0');
    if (!digits || (bracket&&*s++!=')') || *s) return 0;
    *out=mantissa/scale-exponent;return 1;
}
Sf2AnimResult sf2_perk_action_float(Sf2ItemText t,void *scratch,size_t size,uint32_t *value) {
    if (!value || !valid(t) || !scratch) return SF2_ANIM_ARGUMENT;
    if (t.length>=size) return SF2_ANIM_RANGE;
    /* strtod requires termination; the borrowed span need not have it. The
     * numeric parser reuses this scratch only after the prefix is consumed. */
    char *text=scratch,*end=NULL;if (t.length) memcpy(text,t.data,t.length);text[t.length]=0;
    double prefix=strtod(text,&end);
    float f=isnan(prefix)?f32(0x7fc00000u):(float)prefix;
    if (f==0.0f) {
        double d,stray;const int strayed=stray_exponent(text,&stray),prefixed=end!=text;       /* the parser below writes over text */
        Sf2AnimResult s=sf2_perk_numeric_text(t,scratch,size,&d);
        if (s==SF2_ANIM_FORMAT && strayed) d=stray;else if (s==SF2_ANIM_FORMAT && prefixed) d=prefix;else if (s) return s;
        f=(float)d;
    }
    *value=bits(f);return SF2_ANIM_OK;
}
typedef struct { Sf2PerkConditionRuntime *r;uint32_t owner; } Resolver;
static Sf2AnimResult resolve(void *ctx,const Sf2PerkStringQuery *q,char *out,size_t cap,size_t *len) { Resolver *b=ctx;return b->r->resolve?b->r->resolve(b->r->resolve_context,b->owner,q,out,cap,len):SF2_ANIM_END; }
static Sf2PerkModParent *parent_owner(Sf2PerkModFight *f,uint32_t identity) {
    if (!f || (f->parent_count&&!f->parents) || f->parent_count>SIZE_MAX/sizeof *f->parents) return NULL;
    for (size_t i=0;i<f->parent_count;++i) if (f->parents[i].identity==identity) return &f->parents[i];
    return NULL;
}
static Sf2AnimResult current_owner(Sf2PerkModData *d,Sf2PerkModRuntime *r,uint32_t *out) {
    *out=d->owner;
    if (r->fight) { Sf2PerkModParent *parent=parent_owner(r->fight,d->perk_identity);if (!parent) return SF2_ANIM_ARGUMENT;*out=parent->owner; }
    return SF2_ANIM_OK;
}
static Sf2AnimResult evaluate_text(Sf2PerkModData *d,Sf2PerkStringProgram *p,Sf2PerkModRuntime *r,size_t *n) {
    Sf2PerkConditionRuntime *e=r->expressions;if (!e) return SF2_ANIM_ARGUMENT;
    uint32_t owner;Sf2AnimResult s=current_owner(d,r,&owner);if (s) return s;
    Resolver b={e,owner};return sf2_perk_string_run(p,resolve,&b,&e->workspace,e->first_output,e->output_capacity,n);
}
static Sf2AnimResult evaluate(Sf2PerkModData *d,Sf2PerkStringProgram *p,Sf2PerkModRuntime *r,uint32_t *out) {
    size_t n;Sf2AnimResult s=evaluate_text(d,p,r,&n);
    if (s) return s;
    Sf2PerkConditionRuntime *e=r->expressions;
    return sf2_perk_action_integer((Sf2ItemText){e->first_output,n},e->numeric_scratch,e->numeric_size,out);
}
static const Sf2PerkModAspect *aspect(Sf2PerkModRuntime *r,Sf2ItemText name) { for (size_t i=0;i<r->aspect_count;++i) if (eq(r->aspects[i].name,name)) return &r->aspects[i];return NULL; }
static Sf2AnimResult base_name(Sf2PerkModRuntime *r,Sf2ItemText name,Sf2ItemText *out) {
    for (size_t i=0;i<=r->aspect_count;++i) { const Sf2PerkModAspect *a=aspect(r,name);if (!a) { *out=name;return SF2_ANIM_OK; }name=a->attribute; }
    return SF2_ANIM_RANGE;
}
static Sf2AnimResult actor_ok(Sf2PerkModActor *a) {
    if (a->capacity>SIZE_MAX/sizeof *a->attributes || a->damage_capacity>SIZE_MAX/sizeof *a->damage_perks) return SF2_ANIM_RANGE;
    if (a->count>a->capacity || (a->capacity&&!a->attributes) || a->damage_count>a->damage_capacity || (a->damage_capacity&&!a->damage_perks)) return SF2_ANIM_ARGUMENT;
    for (size_t i=0;i<a->count;++i) if (!valid(a->attributes[i].name)) return SF2_ANIM_ARGUMENT;
    return SF2_ANIM_OK; }
static uint32_t read_attribute(Sf2PerkModActor *a,Sf2ItemText name) { for (size_t i=0;i<a->count;++i) if (eq(a->attributes[i].name,name)) return a->attributes[i].bits;return 0; }
static Sf2AnimResult write_attribute(Sf2PerkModActor *a,Sf2ItemText name,uint32_t value) {
    size_t i;for (i=0;i<a->count;++i) if (eq(a->attributes[i].name,name)) break;
    if (i==a->count) { if (i==a->capacity) return SF2_ANIM_RANGE;a->attributes[i].name=name;++a->count; }
    a->attributes[i].bits=value;return SF2_ANIM_OK;
}
static Sf2AnimResult evaluate_float(Sf2PerkModData *d,Sf2PerkStringProgram *p,Sf2PerkModRuntime *r,uint32_t *out) {
    size_t n;Sf2AnimResult status=evaluate_text(d,p,r,&n);if (status) return status;
    Sf2PerkConditionRuntime *e=r->expressions;
    return sf2_perk_action_float((Sf2ItemText){e->first_output,n},e->numeric_scratch,e->numeric_size,out);
}
static Sf2AnimResult mod_variable(Sf2PerkModRecord *rec,Sf2PerkModRuntime *r) {
    Sf2PerkModData *d=rec->data;uint32_t value;
    if (d->payload.attribute_count!=(d->payload.kind==18?3u:1u) || !d->attributes || !valid(d->payload.name)) return SF2_ANIM_ARGUMENT;
    Sf2AnimResult status=evaluate_float(d,&d->attributes[0].expression,r,&value);if (status) return status;
    if (d->payload.kind==18) for (unsigned i=0;i<2;++i) if (d->payload.bound_flags&(1u<<i)) {
        uint32_t bound;status=evaluate_float(d,&d->attributes[i+1].expression,r,&bound);if (status) return status;
        /* Preserve Value's exact bits on equal/unordered comparisons, including
         * signed zero and NaN. Each conversion precedes the next tree run. */
        if (i?f32(value)>f32(bound):f32(value)<f32(bound)) value=bound;
    }
    /* The real body evaluates/converts before resolving target's map. */
    if (rec->target>=r->actor_count) return SF2_ANIM_RANGE;
    if (!r->variables) return SF2_ANIM_UNSUPPORTED;
    Sf2PerkModVariables *v=&r->variables[rec->target];
    if (v->capacity>SIZE_MAX/sizeof *v->values) return SF2_ANIM_RANGE;
    if (v->count>v->capacity || (v->capacity&&!v->values)) return SF2_ANIM_ARGUMENT;
    size_t i;for (i=0;i<v->count;++i) { if (!valid(v->values[i].name)) return SF2_ANIM_ARGUMENT;if (eq(v->values[i].name,d->payload.name)) break; }
    if (i==v->count) { if (i==v->capacity) return SF2_ANIM_RANGE;v->values[i].name=d->payload.name;++v->count; }
    v->values[i].bits=value;return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_mod_attributes(Sf2PerkModRecord *rec,Sf2PerkModRuntime *r,uint32_t undo) {
    if (!rec || !r || !rec->data || (r->aspect_count&&!r->aspects)) return SF2_ANIM_ARGUMENT;
    if (r->aspect_count>SIZE_MAX/sizeof *r->aspects || r->actor_count>SIZE_MAX/sizeof *r->actors || rec->data->payload.attribute_count>SIZE_MAX/sizeof *rec->data->attributes) return SF2_ANIM_RANGE;
    for (size_t i=0;i<r->aspect_count;++i) if (!valid(r->aspects[i].name) || !valid(r->aspects[i].attribute)) return SF2_ANIM_ARGUMENT;
    Sf2PerkModData *d=rec->data;if (d->payload.kind!=3) return SF2_ANIM_UNSUPPORTED;
    if (!d->payload.attribute_count) return SF2_ANIM_OK;
    if (!r->actors || rec->target>=r->actor_count || rec->source>=r->actor_count || d->owner>=r->actor_count || !d->attributes) return SF2_ANIM_RANGE;
    Sf2PerkModActor *target=&r->actors[rec->target],*source=&r->actors[rec->source];Sf2AnimResult s=actor_ok(target);if (s) return s;s=actor_ok(source);if (s) return s;
    for (size_t i=0;i<d->payload.attribute_count;++i) {
        Sf2PerkModAttribute *attr=&d->attributes[i];if (!valid(attr->name)) return SF2_ANIM_ARGUMENT;
        uint32_t delta;s=evaluate(d,&attr->expression,r,&delta);if (s) return s;
        const Sf2PerkModAspect *a=aspect(r,attr->name);Sf2ItemText key;
        s=base_name(r,attr->name,&key);if (s) return s;
        uint32_t old=read_attribute(target,key);
        if (a) { uint32_t converted;s=sf2_perk_mod_transform(a,delta,r->level,r->range_bits,r->per_level,&converted);if (s) return s;if (eq(a->attribute,attr->name)) converted+=delta;delta=converted; }
        s=write_attribute(target,a?a->attribute:attr->name,undo?old-delta:old+delta);if (s) return s;
        uint32_t owner; s=current_owner(d,r,&owner);if (s) return s;
        if (owner>=r->actor_count) return SF2_ANIM_RANGE;
        if (!undo && literal(attr->name,"DamageFactor") && (r->actors[owner].is_player&255u)) {
            size_t j;for (j=0;j<source->damage_count;++j) if (source->damage_perks[j]==d->perk_id) break;
            if (j==source->damage_count) { if (j==source->damage_capacity) return SF2_ANIM_RANGE;source->damage_perks[source->damage_count++]=d->perk_id; }
        }
    }
    return SF2_ANIM_OK;
}
static Sf2AnimResult ns_find(Sf2PerkModNamespaces *ns,Sf2ItemText name,Sf2PerkModState **out) {
    if (!ns || ns->capacity>SIZE_MAX/sizeof *ns->entries || ns->count>ns->capacity || (ns->capacity&&!ns->entries) || !valid(name)) return SF2_ANIM_ARGUMENT;
    size_t i;for (i=0;i<ns->count;++i) { if (!valid(ns->entries[i].name)) return SF2_ANIM_ARGUMENT;if (eq(name,ns->entries[i].name)) break; }
    if (i==ns->count) { if (i==ns->capacity) return SF2_ANIM_RANGE;ns->entries[i].name=name;ns->entries[i].values.count=0;++ns->count; }
    *out=&ns->entries[i].values;return SF2_ANIM_OK;
}
static Sf2AnimResult append(Sf2PerkModState *s,Sf2PerkModRecord *r) { if (!s || s->capacity>SIZE_MAX/sizeof *s->records || s->count>s->capacity || (s->capacity&&!s->records)) return SF2_ANIM_ARGUMENT;if (s->count==s->capacity) return SF2_ANIM_RANGE;s->records[s->count++]=r;return SF2_ANIM_OK; }
static Sf2AnimResult clear(Sf2PerkModState *s,Sf2PerkModData *d) { if (s->capacity>SIZE_MAX/sizeof *s->records || s->count>s->capacity || (s->count&&!s->records)) return SF2_ANIM_ARGUMENT;for (size_t i=0;i<s->count;++i) { Sf2PerkModRecord *p=s->records[i];if (!p || !p->data) return SF2_ANIM_ARGUMENT;if (!d->payload.name.length || eq(d->payload.name,p->data->payload.name)) p->expired=1; }return SF2_ANIM_OK; }
static Sf2AnimResult start_use(Sf2PerkModData *d,Sf2PerkModRuntime *r) {
    uint32_t owner;Sf2AnimResult status=current_owner(d,r,&owner);if (status) return status;
    if (!r->actors || owner>=r->actor_count) return SF2_ANIM_RANGE;
    if (!(r->actors[owner].is_player&255u) || !r->fight_present) return SF2_ANIM_OK;
    if (!r->expressions || !valid(d->perk_name)) return SF2_ANIM_ARGUMENT;
    Sf2PerkConditionRuntime *e=r->expressions;uint32_t count;
    status=sf2_perk_start_count(e->starts,e->start_account,d->perk_name,&count);if (status) return status;
    /* The original commits the decrement before consulting consumable flags. */
    for (size_t i=0;i<e->starts->count;++i) if (eq(e->starts->entries[i].name,d->perk_name)) { e->starts->entries[i].count=count-1u;break; }
    Sf2PerkModStartUsage *u=r->start_usage;if (!u) return SF2_ANIM_UNSUPPORTED;
    if (u->flag_count>SIZE_MAX/sizeof *u->flags || (u->flag_count&&!u->flags)) return SF2_ANIM_ARGUMENT;
    uint32_t flag=0;
    for (size_t i=0;i<u->flag_count;++i) { if (!valid(u->flags[i].name)) return SF2_ANIM_ARGUMENT;if (eq(u->flags[i].name,d->perk_name)) { flag=u->flags[i].flag&255u;break; } }
    if (!flag || !u->player_result_present) return SF2_ANIM_OK;
    if (u->capacity>SIZE_MAX/sizeof *u->uses || u->count>u->capacity || (u->capacity&&!u->uses)) return SF2_ANIM_ARGUMENT;
    if (u->count==u->capacity) return SF2_ANIM_RANGE;
    u->uses[u->count++]=(Sf2PerkModUse){d->perk_id,u->time};return SF2_ANIM_OK;
}
static Sf2AnimResult set_frames_pass(Sf2PerkModState *s,Sf2ItemText name,uint32_t frames) {
    if (!s || s->capacity>SIZE_MAX/sizeof *s->records || s->count>s->capacity || (s->count&&!s->records)) return SF2_ANIM_ARGUMENT;
    for (size_t i=0;i<s->count;++i) {
        Sf2PerkModRecord *p=s->records[i];if (!p || !p->data || !valid(p->data->payload.name)) return SF2_ANIM_ARGUMENT;
        /* Empty Name is an exact empty-name match here, unlike ClearMods. */
        if (eq(name,p->data->payload.name)) { p->frames=frames;p->elapsed_bits=0; }
    }
    return SF2_ANIM_OK;
}
static Sf2AnimResult set_frames(Sf2PerkModState *s,Sf2PerkModData *d,Sf2PerkModRuntime *r) {
    Sf2AnimResult status=start_use(d,r);if (status) return status;
    size_t ignored;status=evaluate_text(d,&d->set_frames,r,&ignored);if (status) return status;
    uint32_t frames;status=evaluate(d,&d->set_frames,r,&frames);if (status) return status;
    status=set_frames_pass(s,d->payload.name,frames);if (status) return status;
    if (d->payload.namespace_name.length) { Sf2PerkModState *list;status=ns_find(r->namespaces,d->payload.namespace_name,&list);if (status) return status;return set_frames_pass(list,d->payload.name,frames); }
    return SF2_ANIM_OK;
}
static Sf2AnimResult apply_mod_effect(Sf2PerkModState *s,Sf2PerkModData *d,Sf2PerkModRuntime *r) {
    if (!s || s->capacity>SIZE_MAX/sizeof *s->records || s->count>s->capacity || (s->count&&!s->records)) return SF2_ANIM_ARGUMENT;
    if (!d->payload.namespace_name.length) {
        /* 4a6fedc4..4a6fee3c: empty Namespace scans ALL records in state->active
         * with exact Name match (empty Name matches only empty Name) and calls
         * 4a494d84(m->target, m, record) for EACH match. */
        for (size_t i=0;i<s->count;++i) {
            Sf2PerkModRecord *m=s->records[i];
            if (!m || !m->data || !valid(m->data->payload.name)) return SF2_ANIM_ARGUMENT;
            if (eq(d->payload.name,m->data->payload.name)) {
                Sf2AnimResult status=sf2_perk_mod_effect_apply(r->effects,r->actors,r->actor_count,r->fight_present,m->target,m,d->payload.effect_type);
                if (status) return status;
            }
        }
        return SF2_ANIM_OK;
    }
    /* 4a6fed8c..4a6fedac -> 4a6fecc0: non-empty Namespace inserts empty key via
     * 4a6fe8f8 even when Fight==NULL, then calls 4a494d84 ONLY for the FIRST
     * matching record in that namespace (never falls back to state->active). */
    Sf2PerkModState *list;
    Sf2AnimResult status=ns_find(r->namespaces,d->payload.namespace_name,&list);
    if (status) return status;
    if (list->capacity>SIZE_MAX/sizeof *list->records || list->count>list->capacity || (list->count&&!list->records)) return SF2_ANIM_ARGUMENT;
    for (size_t i=0;i<list->count;++i) {
        Sf2PerkModRecord *m=list->records[i];
        if (!m || !m->data || !valid(m->data->payload.name)) return SF2_ANIM_ARGUMENT;
        if (eq(d->payload.name,m->data->payload.name)) {
            return sf2_perk_mod_effect_apply(r->effects,r->actors,r->actor_count,r->fight_present,m->target,m,d->payload.effect_type);
        }
    }
    return SF2_ANIM_OK;
}
static Sf2AnimResult event_slot(Sf2PerkEventNamespace *ns,const char *key,Sf2PerkNamespaceEntry **out) {
    if (!ns || ns->count>ns->capacity || ns->capacity>SIZE_MAX/sizeof *ns->entries || (ns->capacity&&!ns->entries)) return SF2_ANIM_ARGUMENT;
    for (size_t i=0;i<ns->count;++i) {
        if (!valid(ns->entries[i].key)) return SF2_ANIM_ARGUMENT;
        if (literal(ns->entries[i].key,key)) { *out=&ns->entries[i];return SF2_ANIM_OK; }
    }
    if (ns->count==ns->capacity) return SF2_ANIM_RANGE;
    *out=&ns->entries[ns->count++];**out=(Sf2PerkNamespaceEntry){.key={key,strlen(key)}};return SF2_ANIM_OK;
}
static Sf2AnimResult expire(Sf2PerkModState *s,Sf2PerkModRecord *rec,Sf2PerkModRuntime *r) {
    Sf2PerkModFight *fight=r->fight;
    Sf2PerkModPerkState *state=NULL;
    if (r->fight_present) {
        if (!fight || !fight->event_namespace) return SF2_ANIM_UNSUPPORTED;
        if (fight->manager_find_state) state=fight->manager_find_state(fight->manager_context,s);
        else {
            if (!fight->states) return SF2_ANIM_UNSUPPORTED;
            for (size_t j=0;j<fight->state_count;++j) if (fight->states[j] && &fight->states[j]->active==s) { state=fight->states[j];break; }
        }
        if (!state && r->provoke) {
            Sf2PerkProvoke *pr=r->provoke;
            if (pr->extra_capacity>SIZE_MAX/sizeof *pr->extra_states || pr->extra_count>pr->extra_capacity || (pr->extra_count&&!pr->extra_states)) return SF2_ANIM_ARGUMENT;
            for (size_t j=0;j<pr->extra_count;++j) if (pr->extra_states[j] && &pr->extra_states[j]->active==s) { state=pr->extra_states[j];break; }
        }
        if (!state) return SF2_ANIM_UNSUPPORTED;
        if (!rec->data->perk_identity) return SF2_ANIM_ARGUMENT;
    }
    rec->frames=0;Sf2AnimResult status;
    if (rec->data->payload.frames.length) { status=evaluate(rec->data,&rec->data->frames,r,&rec->frames);if (status) return status; }
    if (rec->data->payload.kind==1) { status=sf2_perk_mod_icon_apply(r->effects,r->actors,r->actor_count,r->fight_present,rec,1u);if (status) return status; }
    if (rec->data->payload.kind==3) { status=sf2_perk_mod_attributes(rec,r,1);if (status) return status; }
    if (rec->data->payload.kind==15) { status=sf2_perk_invisibility_apply(r->visibility,r->fight_present,rec->target,1u);if (status) return status; }
    if (rec->data->payload.kind==20) {
        if (r->actor_count>SIZE_MAX/sizeof *r->impulses || rec->target>=r->actor_count) return SF2_ANIM_RANGE;
        if (!r->impulses) return SF2_ANIM_UNSUPPORTED;
        volatile Sf2PerkImpulse *v=&r->impulses[rec->target];
        v->bits[0]=0x3f800000u;v->bits[1]=0x3f800000u;v->bits[2]=0x3f800000u;
    }
    if (rec->data->payload.kind==21) {
        if (r->actor_count>SIZE_MAX/sizeof *r->hit_effect_scales || rec->target>=r->actor_count) return SF2_ANIM_RANGE;
        if (!r->hit_effect_scales) return SF2_ANIM_UNSUPPORTED;
        ((volatile uint32_t *)r->hit_effect_scales)[rec->target]=0x3f800000u;
    }
    if (rec->data->payload.kind==22) {
        if (r->actor_count>SIZE_MAX/sizeof *r->additional_damage_values || rec->target>=r->actor_count) return SF2_ANIM_RANGE;
        if (!r->additional_damage_values) return SF2_ANIM_UNSUPPORTED;
        ((volatile uint32_t *)r->additional_damage_values)[rec->target]=0;
    }
    /* With no Fight the original skips namespace removal and ModExpires.
     * Preserve the remaining namespace reference; never reclaim this record. */
    size_t i;for (i=0;i<s->count;++i) if (s->records[i]==rec) break;
    if (i<s->count) { memmove(s->records+i,s->records+i+1,(s->count-i-1)*sizeof *s->records);--s->count; }
    if (r->fight_present && rec->data->payload.retained) {
        Sf2PerkModData *d=rec->data;
        if (d->payload.namespace_name.length) {
            Sf2PerkModState *list;status=ns_find(r->namespaces,d->payload.namespace_name,&list);if (status) return status;
            if (list->count>list->capacity || list->capacity>SIZE_MAX/sizeof *list->records || (list->count&&!list->records)) return SF2_ANIM_ARGUMENT;
            size_t j;for (j=0;j<list->count;++j) if (list->records[j]==rec) break;
            if (j<list->count) { memmove(list->records+j,list->records+j+1,(list->count-j-1)*sizeof *list->records);--list->count; }
        }
        Sf2PerkNamespaceEntry *name,*space,*parent;
        status=event_slot(fight->event_namespace,"ModExpires",&name);if (status) return status;
        if (name->kind!=SF2_PERK_NS_NONE) {
            if (name->kind!=SF2_PERK_NS_TEXT || !valid(name->text)) return SF2_ANIM_ARGUMENT;
            if (state->old_capacity>SIZE_MAX/sizeof *state->old_names || state->old_count>state->old_capacity || (state->old_capacity&&!state->old_names)) return SF2_ANIM_ARGUMENT;
            if (state->old_count==state->old_capacity) return SF2_ANIM_RANGE;
            state->old_names[state->old_count++]=name->text;
        }
        name->kind=SF2_PERK_NS_TEXT;name->text=d->payload.name;
        status=event_slot(fight->event_namespace,"Namespace",&space);if (status) return status;
        space->kind=SF2_PERK_NS_TEXT;space->text=d->payload.namespace_name;
        status=event_slot(fight->event_namespace,"ParentPerk",&parent);if (status) return status;
        parent->kind=SF2_PERK_NS_PERK;parent->word=d->perk_identity;
        status=sf2_perk_mod_deliver(r,rec->target,11);if (status) return status;
        return append(&fight->retired,rec);
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_mod_sweep(Sf2PerkModState *s,Sf2PerkModRuntime *r) {
    if (!s || !r || s->capacity>SIZE_MAX/sizeof *s->records || s->count>s->capacity || (s->count&&!s->records)) return SF2_ANIM_ARGUMENT;
    for (size_t i=0;i<s->count;) { if (!s->records[i] || !s->records[i]->data) return SF2_ANIM_ARGUMENT;if (s->records[i]->expired&255u) { Sf2AnimResult status=expire(s,s->records[i],r);if (status) return status; }else ++i; }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_mod_tick(Sf2PerkModState *s,Sf2PerkModRuntime *r) {
    if (!s || !r || s->capacity>SIZE_MAX/sizeof *s->records || s->count>s->capacity || (s->count&&!s->records)) return SF2_ANIM_ARGUMENT;
    size_t end=s->count;
    for (size_t i=0;i<end;++i) {
        Sf2PerkModRecord *rec=s->records[i];if (!rec || !rec->data) return SF2_ANIM_ARGUMENT;
        /* 4a701160..4a70118c: ModHealthChange (kind 12) calls 4a40ab44 when
         * Fight is present BEFORE checking rec->frames > 0 or expiration. */
        if (rec->data->payload.kind==12 && r->fight_present) {
            Sf2AnimResult status=sf2_perk_health_add(r->health,rec->target,rec->data->payload.health_change_bits);
            if (status) return status;
        }
        if (signed32(rec->frames)>0) {
            if ((f32(rec->elapsed_bits)>=(float)signed32(rec->frames)) || (rec->expired&255u)) { Sf2AnimResult status=expire(s,rec,r);if (status) return status; }
            rec->elapsed_bits=bits(f32(rec->elapsed_bits)+1.0f);
        }
        /* Real 7010d8 retains the old end and advances after erase. Read the
         * mutated buffer, including its stale tail: shifted records may be
         * skipped and the last retained allocation may be processed again. */
    }
    return SF2_ANIM_OK;
}
static Sf2AnimResult sync_hit_ns(Sf2PerkModRuntime *r,uint32_t source,const volatile Sf2PerkHitFields *hit) {
    if (!r->fight || !r->fight->event_namespace || r->hit_actor!=source) return SF2_ANIM_OK;
    Sf2PerkEventNamespace *ns=r->fight->event_namespace;
    if (ns->count>ns->capacity || ns->capacity>SIZE_MAX/sizeof *ns->entries || (ns->capacity&&!ns->entries)) return SF2_ANIM_ARGUMENT;
    for (size_t i=0;i<ns->count;++i) {
        Sf2PerkNamespaceEntry *slot=&ns->entries[i];
        if (!valid(slot->key)) return SF2_ANIM_ARGUMENT;
        if (slot->kind==SF2_PERK_NS_BYTE && literal(slot->key,"Critical")) slot->word=hit->critical;
        else if (slot->kind==SF2_PERK_NS_BYTE && literal(slot->key,"Shock")) slot->word=hit->shock;
        else if (slot->kind==SF2_PERK_NS_BYTE && literal(slot->key,"Block")) slot->word=hit->block;
        else if (slot->kind==SF2_PERK_NS_FLOAT && literal(slot->key,"Damage")) slot->word=hit->damage_bits;
    }
    return SF2_ANIM_OK;
}
static Sf2AnimResult set_hit(Sf2PerkModRecord *rec,Sf2PerkModRuntime *r) {
    Sf2PerkModData *d=rec->data;
    if (d->payload.attribute_count>1u || (d->payload.attribute_count && !d->attributes)) return SF2_ANIM_ARGUMENT;
    if (r->actor_count>SIZE_MAX/sizeof *r->hits || rec->source>=r->actor_count) return SF2_ANIM_RANGE;
    if (!r->hits) return SF2_ANIM_UNSUPPORTED;
    volatile Sf2PerkHitFields *hit=&r->hits[rec->source];
    int32_t critical=signed32(d->payload.hit_flags[0]),block=signed32(d->payload.hit_flags[1]);
    int32_t shock=signed32(d->payload.hit_flags[2]),disarm=signed32(d->payload.hit_flags[3]);
    /* Exact 6fca30 write order on SOURCE (+0x1c3/+0x1c4/+0x1c5/+0x1c2). */
    if (critical>=0) hit->critical=critical>0?1u:0u;
    if (shock>=0) hit->shock=shock>0?1u:0u;
    if (disarm>=0) hit->disarm=disarm>0?1u:0u;
    if (block>=0) hit->block=block>0?1u:0u;
    Sf2AnimResult status=sync_hit_ns(r,rec->source,hit);if (status) return status;
    if (d->payload.attribute_count) {
        size_t n;status=evaluate_text(d,&d->attributes[0].expression,r,&n);if (status) return status;
        Sf2PerkConditionRuntime *e=r->expressions;Sf2ItemText text={e->first_output,n};
        /* 6fca30 evaluates Damage once, then converts that same string twice:
         * first into source+0x1a8 (raw_damage_bits), then source+0x1a4 (damage_bits). */
        uint32_t value;
        status=sf2_perk_action_float(text,e->numeric_scratch,e->numeric_size,&value);if (status) return status;
        hit->raw_damage_bits=value;
        status=sf2_perk_action_float(text,e->numeric_scratch,e->numeric_size,&value);if (status) return status;
        hit->damage_bits=value;
        status=sync_hit_ns(r,rec->source,hit);if (status) return status;
    }
    /* 6fca30 statistics: current parent owner raw isPlayer != 0 AND Critical != 0
     * (true for Critical > 0 AND Critical < 0 including absent -1; false only for 0). */
    uint32_t owner;status=current_owner(d,r,&owner);if (status) return status;
    if (!r->actors || owner>=r->actor_count) return SF2_ANIM_RANGE;
    if ((r->actors[owner].is_player&255u) && critical!=0) {
        Sf2PerkModActor *source=&r->actors[rec->source];
        if (source->damage_capacity>SIZE_MAX/sizeof *source->damage_perks) return SF2_ANIM_RANGE;
        if (source->damage_count>source->damage_capacity || (source->damage_capacity&&!source->damage_perks)) return SF2_ANIM_ARGUMENT;
        size_t j;for (j=0;j<source->damage_count;++j) if (source->damage_perks[j]==d->perk_id) break;
        if (j==source->damage_count) { if (j==source->damage_capacity) return SF2_ANIM_RANGE;source->damage_perks[source->damage_count++]=d->perk_id; }
    }
    return SF2_ANIM_OK;
}
static Sf2AnimResult add_bullets(Sf2PerkModRecord *rec,Sf2PerkModRuntime *r) {
    Sf2PerkModData *d=rec->data;
    if (d->payload.attribute_count!=1u || !d->attributes || !valid(d->payload.bullet_type)) return SF2_ANIM_ARGUMENT;
    uint32_t delta;
    Sf2AnimResult status=evaluate(d,&d->attributes[0].expression,r,&delta);
    if (status) return status;
    return sf2_perk_add_bullets_apply(r->magic,r->actors,r->actor_count,rec->target,d->payload.bullet_type,delta);
}
static Sf2AnimResult add_magic_charge(Sf2PerkModRecord *rec,Sf2PerkModRuntime *r) {
    Sf2PerkModData *d=rec->data;
    if (d->payload.attribute_count!=1u || !d->attributes) return SF2_ANIM_ARGUMENT;
    uint32_t amount_bits;
    Sf2AnimResult status=evaluate_float(d,&d->attributes[0].expression,r,&amount_bits);
    if (status) return status;
    return sf2_perk_magic_charge_apply(r->magic,r->actors,r->actor_count,rec->target,amount_bits);
}
static Sf2AnimResult views(Sf2PerkModFight *f,Sf2PerkModRuntime *r,Sf2PerkModifierNamespaces *map);
static Sf2AnimResult prepare_record(Sf2PerkModRecord *rec,Sf2PerkModData *d,uint32_t incoming,uint32_t source,Sf2PerkModRuntime *r);
static Sf2AnimResult dispatch_record(Sf2PerkModState *s,Sf2PerkModRecord *rec,Sf2PerkModRuntime *r);
static Sf2PerkModPerkState *find_perk_state(Sf2PerkModFight *f,Sf2PerkProvoke *pr,uint32_t actor,uint32_t identity) {
    for (size_t i=0;i<f->state_count;++i) if (f->states[i] && f->states[i]->owner==actor && f->states[i]->perk_identity==identity) return f->states[i];
    for (size_t i=0;i<pr->extra_count;++i) if (pr->extra_states[i] && pr->extra_states[i]->owner==actor && pr->extra_states[i]->perk_identity==identity) return pr->extra_states[i];
    return NULL;
}
/* 4a7013e4 -> 4a6fb29c -> 4a6f8fd4 -> 4a700298:
 * Fight-gated, exact Trigger name match on parent Perk+0xcc triggers, ignores
 * Events and association enabled byte, preserves parent Perk+0xe8 owner,
 * evaluates all matching Conditions against the single pre-scan local modifier
 * snapshot of (target, perk_identity), then executes every passing trigger
 * synchronously via 4a700298 (dynamically claiming a spare PerkState if target
 * is registered in actor_entries without an existing PerkState). */
static Sf2AnimResult provoke_run(Sf2PerkModRecord *rec,Sf2PerkModRuntime *r) {
    if (!r->fight_present) return SF2_ANIM_OK;
    Sf2PerkModFight *f=r->fight;Sf2PerkProvoke *pr=r->provoke;Sf2PerkModData *d=rec->data;
    if (!f || !pr) return SF2_ANIM_UNSUPPORTED;
    if (!r->expressions || !r->actors || !valid(d->payload.provoke_trigger) || !d->perk_identity) return SF2_ANIM_ARGUMENT;
    if (f->state_count>SIZE_MAX/sizeof *f->states || f->actor_count>SIZE_MAX/sizeof *f->actors) return SF2_ANIM_RANGE;
    if (!f->event_namespace || (f->state_count&&!f->states) || !f->actors || f->actor_count!=r->actor_count) return SF2_ANIM_ARGUMENT;
    if (pr->trigger_count>SIZE_MAX/sizeof *pr->triggers || pr->actor_entry_count>SIZE_MAX/sizeof *pr->actor_entries || pr->extra_capacity>SIZE_MAX/sizeof *pr->extra_states || pr->matched_capacity>SIZE_MAX/sizeof *pr->matched) return SF2_ANIM_RANGE;
    if ((pr->trigger_count&&!pr->triggers) || (pr->actor_entry_count&&!pr->actor_entries) || pr->extra_count>pr->extra_capacity || (pr->extra_capacity&&!pr->extra_states) || pr->matched_used>pr->matched_capacity || (pr->matched_capacity&&!pr->matched)) return SF2_ANIM_ARGUMENT;
    for (size_t a=0;a<pr->actor_entry_count;++a) if (pr->actor_entries[a]>=r->actor_count) return SF2_ANIM_RANGE;
    if (rec->target>=r->actor_count && rec->target!=UINT32_MAX) return SF2_ANIM_RANGE;
    if (f->depth>=32) return SF2_ANIM_RANGE;
    ++f->depth;
    size_t mark=pr->matched_used;
    Sf2AnimResult status=SF2_ANIM_OK;
    Sf2PerkModPerkState *existing=find_perk_state(f,pr,rec->target,d->perk_identity);
    size_t local_count=0;
    if (existing) {
        if (f->local_capacity>SIZE_MAX/sizeof *f->local_names || existing->active.capacity>SIZE_MAX/sizeof *existing->active.records) { status=SF2_ANIM_RANGE;goto done; }
        if (existing->active.count>existing->active.capacity || (existing->active.count&&!existing->active.records) || existing->active.count>f->local_capacity || (f->local_capacity&&!f->local_names)) { status=SF2_ANIM_RANGE;goto done; }
        for (size_t j=0;j<existing->active.count;++j) {
            if (!existing->active.records[j] || !existing->active.records[j]->data) { status=SF2_ANIM_ARGUMENT;goto done; }
            f->local_names[j]=existing->active.records[j]->data->payload.name;
        }
        local_count=existing->active.count;
    }
    Sf2PerkConditionRuntime *e=r->expressions;
    for (size_t i=0;i<pr->trigger_count;++i) {
        const Sf2PerkProvokeTrigger *t=&pr->triggers[i];
        if (!valid(t->name)) { status=SF2_ANIM_ARGUMENT;goto done; }
        if (t->perk_identity!=d->perk_identity || !eq(t->name,d->payload.provoke_trigger)) continue;
        uint32_t perk_owner;status=current_owner(d,r,&perk_owner);if (status) goto done;
        Sf2PerkModifierNamespaces map;status=views(f,r,&map);if (status) goto done;
        Sf2PerkModifierNamespaces *previous=e->namespaces;uint32_t prev_owner=e->owner;
        const Sf2PerkLiveIntervals *previous_intervals=e->live_intervals;
        const Sf2PerkMagicActor *previous_magic=e->live_magic;
        const Sf2PerkHealthActor *previous_health=e->live_health;
        e->namespaces=&map;e->owner=perk_owner;if (r->intervals) e->live_intervals=r->intervals;
        if (r->magic && r->magic->actors && r->magic->actor_count==r->actor_count) e->live_magic=r->magic->actors;
        if (r->health && r->health->actors && r->health->actor_count==r->actor_count) e->live_health=r->health->actors;
        Sf2PerkPredicateContext ctx={f->actors,f->actor_count,rec->target,NULL,f->local_names,local_count,f->event_namespace,e};
        uint32_t pass=0;status=sf2_perk_trigger_conditions(t->conditions,t->condition_count,&ctx,&pass);
        e->namespaces=previous;e->owner=prev_owner;e->live_intervals=previous_intervals;e->live_magic=previous_magic;e->live_health=previous_health;
        Sf2AnimResult reconcile=SF2_ANIM_OK;
        for (size_t j=r->namespaces->count;j<map.count;++j) { Sf2PerkModState *ignored;reconcile=ns_find(r->namespaces,map.entries[j].name,&ignored);if (reconcile) break; }
        if (status) goto done;
        if (reconcile) { status=reconcile;goto done; }
        if (!pass) continue;
        if (pr->matched_used==pr->matched_capacity) { status=SF2_ANIM_RANGE;goto done; }
        pr->matched[pr->matched_used++]=t;
    }
    size_t end=pr->matched_used;
    for (size_t i=mark;i<end;++i) {
        int registered=0;
        for (size_t a=0;a<pr->actor_entry_count;++a) if (pr->actor_entries[a]==rec->target) { registered=1;break; }
        if (!registered) continue;
        const Sf2PerkProvokeTrigger *t=pr->matched[i];
        Sf2PerkModPerkState *ps=find_perk_state(f,pr,rec->target,d->perk_identity);
        if (!ps) {
            if (pr->extra_count==pr->extra_capacity) { status=SF2_ANIM_RANGE;goto done; }
            ps=pr->extra_states[pr->extra_count++];
            if (!ps) { status=SF2_ANIM_ARGUMENT;goto done; }
            ps->owner=rec->target;ps->perk_identity=d->perk_identity;ps->enabled=1u;
            ps->active.count=0;ps->pending.count=0;ps->used=0;ps->old_count=0;
        }
        if (!t->action_count) continue;
        if (ps->used>ps->capacity || ps->capacity>SIZE_MAX/sizeof *ps->pool || (ps->capacity&&!ps->pool) || !t->actions) { status=SF2_ANIM_ARGUMENT;goto done; }
        size_t base=ps->used;
        for (size_t j=0;j<t->action_count;++j) {
            if (ps->used==ps->capacity) { status=SF2_ANIM_RANGE;goto done; }
            Sf2PerkModData *act=t->actions[j];if (!act) { status=SF2_ANIM_ARGUMENT;goto done; }
            act->perk_identity=d->perk_identity;
            Sf2PerkModRecord *sub=&ps->pool[ps->used++];
            status=prepare_record(sub,act,rec->target,rec->target,r);if (status) goto done;
        }
        for (size_t j=0;j<t->action_count;++j) {
            status=dispatch_record(&ps->active,&ps->pool[base+j],r);if (status) goto done;
        }
        status=sf2_perk_mod_sweep(&ps->active,r);if (status) goto done;
    }
done:
    pr->matched_used=mark;
    --f->depth;
    return status;
}
static Sf2AnimResult prepare_record(Sf2PerkModRecord *rec,Sf2PerkModData *d,uint32_t incoming,uint32_t source,Sf2PerkModRuntime *r) {
    if (d && (!valid(d->payload.name) || !valid(d->payload.namespace_name) || !valid(d->payload.frames))) return SF2_ANIM_ARGUMENT;
    if (!d || (d->payload.kind!=1 && d->payload.kind!=3 && d->payload.kind!=4 && d->payload.kind!=5 && d->payload.kind!=6 && d->payload.kind!=7 && d->payload.kind!=8 && d->payload.kind!=9 && d->payload.kind!=10 && d->payload.kind!=11 && d->payload.kind!=12 && d->payload.kind!=13 && d->payload.kind!=14 && d->payload.kind!=15 && d->payload.kind!=16 && d->payload.kind!=17 && d->payload.kind!=18 && d->payload.kind!=19 && d->payload.kind!=20 && d->payload.kind!=21 && d->payload.kind!=22)) return SF2_ANIM_UNSUPPORTED;
    *rec=(Sf2PerkModRecord){d,0,source,d->payload.player==1?incoming:d->payload.player==2?r->actors[incoming].enemy:UINT32_MAX,0,0};
    return d->payload.frames.length?evaluate(d,&d->frames,r,&rec->frames):SF2_ANIM_OK;
}
static Sf2AnimResult dispatch_record(Sf2PerkModState *s,Sf2PerkModRecord *rec,Sf2PerkModRuntime *r) {
    Sf2PerkModData *d=rec->data;Sf2AnimResult status;
    if (d->payload.kind==1) {
        /* 4a6fd790(undo=0): calls 4a6fd408 (PerkStart) BEFORE 4a494d50 HUD addIcon. */
        status=start_use(d,r);if (status) return status;
        status=sf2_perk_mod_icon_apply(r->effects,r->actors,r->actor_count,r->fight_present,rec,0u);if (status) return status;
    } else if (d->payload.kind==3) { status=sf2_perk_mod_attributes(rec,r,0);if (status) return status; }
    else if (d->payload.kind==4) {
        status=clear(s,d);if (status) return status;
        if (d->payload.namespace_name.length) { Sf2PerkModState *list;status=ns_find(r->namespaces,d->payload.namespace_name,&list);if (status) return status;status=clear(list,d);if (status) return status; }
    } else if (d->payload.kind==6) {
        if (d->payload.interval_name.length || d->payload.interval_type.length) {
            if (rec->target>=r->actor_count || r->actor_count>SIZE_MAX/sizeof *r->intervals) return SF2_ANIM_RANGE;
            if (!r->intervals) return SF2_ANIM_UNSUPPORTED;
        }
        status=sf2_perk_disable_interval(r->intervals && rec->target<r->actor_count?&r->intervals[rec->target]:NULL,d->payload.interval_name,d->payload.interval_type);if (status) return status;
    } else if (d->payload.kind==7) { status=add_bullets(rec,r);if (status) return status; }
    else if (d->payload.kind==8) { status=add_magic_charge(rec,r);if (status) return status; }
    else if (d->payload.kind==9) { status=set_hit(rec,r);if (status) return status; }
    else if (d->payload.kind==10) { status=set_frames(s,d,r);if (status) return status; }
    else if (d->payload.kind==11) { status=apply_mod_effect(s,d,r);if (status) return status; }
    else if (d->payload.kind==13) { status=provoke_run(rec,r);if (status) return status; }
    else if (d->payload.kind==14) { status=sf2_perk_lifesteal_apply(r->health,r->actors,r->actor_count,r->hits,r->fight_present,rec->source,rec->target,d->payload.lifesteal_damage_part_bits);if (status) return status; }
    else if (d->payload.kind==15) { status=sf2_perk_invisibility_apply(r->visibility,r->fight_present,rec->target,0u);if (status) return status; }
    else if (d->payload.kind==16) {
        if (rec->target>=r->actor_count) return SF2_ANIM_RANGE;
        status=sf2_perk_tactic_apply(r->tactics,rec->target,d->payload.name);if (status) return status;
    }
    else if (d->payload.kind==17 || d->payload.kind==18) { status=mod_variable(rec,r);if (status) return status; }
    else if (d->payload.kind==19) { status=sf2_perk_cooldown_apply(r->cooldown,rec->target,d->payload.cooldown_button,d->payload.cooldown_frames);if (status) return status; }
    else if (d->payload.kind==20) {
        if (r->actor_count>SIZE_MAX/sizeof *r->impulses || rec->target>=r->actor_count) return SF2_ANIM_RANGE;
        if (!r->impulses) return SF2_ANIM_UNSUPPORTED;
        volatile Sf2PerkImpulse *v=&r->impulses[rec->target];
        v->bits[0]=d->payload.impulse_bits[0];v->bits[1]=d->payload.impulse_bits[1];v->bits[2]=d->payload.impulse_bits[2];
    }
    else if (d->payload.kind==21) {
        if (r->actor_count>SIZE_MAX/sizeof *r->hit_effect_scales || rec->target>=r->actor_count) return SF2_ANIM_RANGE;
        if (!r->hit_effect_scales) return SF2_ANIM_UNSUPPORTED;
        ((volatile uint32_t *)r->hit_effect_scales)[rec->target]=d->payload.hit_effect_scale_bits;
    }
    else if (d->payload.kind==22) {
        if (r->actor_count>SIZE_MAX/sizeof *r->additional_damage_values || rec->target>=r->actor_count) return SF2_ANIM_RANGE;
        if (!r->additional_damage_values) return SF2_ANIM_UNSUPPORTED;
        ((volatile uint32_t *)r->additional_damage_values)[rec->target]=d->payload.additional_damage_bits;
        /* 6fce8c commits the target setter BEFORE consulting owner/statistics.
         * Source, target and the current shared parent owner are independent. */
        uint32_t owner;status=current_owner(d,r,&owner);if (status) return status;
        if (!r->actors || owner>=r->actor_count) return SF2_ANIM_RANGE;
        if (r->actors[owner].is_player&255u) {
            if (rec->source>=r->actor_count) return SF2_ANIM_RANGE;
            Sf2PerkModActor *source=&r->actors[rec->source];
            if (source->damage_capacity>SIZE_MAX/sizeof *source->damage_perks) return SF2_ANIM_RANGE;
            if (source->damage_count>source->damage_capacity || (source->damage_capacity&&!source->damage_perks)) return SF2_ANIM_ARGUMENT;
            size_t j;for (j=0;j<source->damage_count;++j) if (source->damage_perks[j]==d->perk_id) break;
            if (j==source->damage_count) { if (j==source->damage_capacity) return SF2_ANIM_RANGE;source->damage_perks[source->damage_count++]=d->perk_id; }
        }
    }
    else if (d->payload.kind!=5 && d->payload.kind!=12) return SF2_ANIM_UNSUPPORTED;
    if (d->payload.retained) {
        status=append(s,rec);if (status) return status;
        if (d->payload.namespace_name.length) { Sf2PerkModState *list;status=ns_find(r->namespaces,d->payload.namespace_name,&list);if (status) return status;size_t j;for (j=0;j<list->count;++j) if (list->records[j]==rec) break;if (j==list->count) { status=append(list,rec);if (status) return status; } }
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_mod_batch(Sf2PerkModState *s,Sf2PerkModRecord *records,Sf2PerkModData *const *data,size_t count,uint32_t incoming,uint32_t source,Sf2PerkModRuntime *r) {
    if (!s || !r || (count&&(!records||!data)) || !r->actors || incoming>=r->actor_count || source>=r->actor_count) return SF2_ANIM_ARGUMENT;
    if (count>SIZE_MAX/sizeof *records || r->actor_count>SIZE_MAX/sizeof *r->actors) return SF2_ANIM_RANGE;
    for (size_t i=0;i<count;++i) { Sf2AnimResult status=prepare_record(&records[i],data[i],incoming,source,r);if (status) return status; }
    /* ALL Frames before the first body. */
    for (size_t i=0;i<count;++i) { Sf2AnimResult status=dispatch_record(s,&records[i],r);if (status) return status; }
    return sf2_perk_mod_sweep(s,r);
}
/* Snapshot names for the Conditions r2 copy and live namespace projection.
 * A namespace predicate can insert empty keys; reconcile those even on error. */
static Sf2AnimResult views(Sf2PerkModFight *f,Sf2PerkModRuntime *r,Sf2PerkModifierNamespaces *map) {
    Sf2PerkModNamespaces *ns=r->namespaces;
    if (!ns || ns->capacity>SIZE_MAX/sizeof *ns->entries || ns->count>ns->capacity || (ns->capacity&&!ns->entries)) return SF2_ANIM_ARGUMENT;
    if (f->namespace_view_capacity>SIZE_MAX/sizeof *f->namespace_views || f->namespace_capacity>SIZE_MAX/sizeof *f->namespace_names) return SF2_ANIM_RANGE;
    if (ns->count>f->namespace_view_capacity || (f->namespace_view_capacity&&!f->namespace_views) || (f->namespace_capacity&&!f->namespace_names)) return SF2_ANIM_RANGE;
    size_t used=0;
    for (size_t i=0;i<ns->count;++i) {
        Sf2PerkModState *s=&ns->entries[i].values;
        if (s->count>s->capacity || (s->count&&!s->records)) return SF2_ANIM_ARGUMENT;
        if (s->count>f->namespace_capacity-used) return SF2_ANIM_RANGE;
        f->namespace_views[i]=(Sf2PerkModifierNamespace){ns->entries[i].name,f->namespace_names?f->namespace_names+used:NULL,s->count};
        for (size_t j=0;j<s->count;++j) { if (!s->records[j] || !s->records[j]->data) return SF2_ANIM_ARGUMENT;f->namespace_names[used++]=s->records[j]->data->payload.name; }
    }
    *map=(Sf2PerkModifierNamespaces){f->namespace_views,ns->count,f->namespace_view_capacity};return SF2_ANIM_OK;
}
static Sf2AnimResult deliver(Sf2PerkModRuntime *r,uint32_t emitter,uint32_t code) {
    Sf2PerkModFight *f=r->fight;Sf2PerkConditionRuntime *e=r->expressions;
    Sf2PerkNamespaceEntry *space;Sf2AnimResult status=event_slot(f->event_namespace,"Namespace",&space);if (status) return status;
    Sf2ItemText ns={0};
    if (space->kind==SF2_PERK_NS_TEXT) { ns=space->text;if (!valid(ns)) return SF2_ANIM_ARGUMENT; }
    else if (space->kind!=SF2_PERK_NS_NONE) return SF2_ANIM_ARGUMENT;
    for (size_t i=0;i<f->trigger_count;++i) {
        const Sf2PerkModTrigger *t=&f->triggers[i];Sf2PerkModPerkState *p=t->state;
        if (!p || p->owner>=r->actor_count) return SF2_ANIM_ARGUMENT;
        size_t registered;for (registered=0;registered<f->state_count;++registered) if (f->states[registered]==p) break;
        if (registered==f->state_count) return SF2_ANIM_ARGUMENT;
        if (code>=32 || !(t->event_mask&(1u<<code)) || !(p->enabled&255u)) continue;
        if (f->local_capacity>SIZE_MAX/sizeof *f->local_names || p->active.capacity>SIZE_MAX/sizeof *p->active.records) return SF2_ANIM_RANGE;
        if (p->active.count>p->active.capacity || (p->active.count&&!p->active.records) || p->active.count>f->local_capacity || (f->local_capacity&&!f->local_names)) return SF2_ANIM_RANGE;
        for (size_t j=0;j<p->active.count;++j) { if (!p->active.records[j] || !p->active.records[j]->data) return SF2_ANIM_ARGUMENT;f->local_names[j]=p->active.records[j]->data->payload.name; }
        Sf2PerkModParent *parent=parent_owner(f,p->perk_identity);if (!parent) return SF2_ANIM_ARGUMENT;
        parent->owner=p->owner; /* 700814 writes this even if Events later fails. */
        Sf2PerkModifierNamespaces map;status=views(f,r,&map);if (status) return status;
        Sf2PerkModifierNamespaces *previous=e->namespaces;uint32_t owner=e->owner;
        const Sf2PerkLiveIntervals *previous_intervals=e->live_intervals;
        const Sf2PerkMagicActor *previous_magic=e->live_magic;
        const Sf2PerkHealthActor *previous_health=e->live_health;
        e->namespaces=&map;e->owner=p->owner;if (r->intervals) e->live_intervals=r->intervals;
        if (r->magic && r->magic->actors && r->magic->actor_count==r->actor_count) e->live_magic=r->magic->actors;
        if (r->health && r->health->actors && r->health->actor_count==r->actor_count) e->live_health=r->health->actors;
        Sf2PerkPredicateEvent event={code,p->owner,emitter,f->actors[p->owner].stage,1,ns};
        Sf2PerkPredicateContext ctx={f->actors,f->actor_count,p->owner,&event,f->local_names,p->active.count,f->event_namespace,e};
        uint32_t pass=0;status=sf2_perk_trigger_events(t->events,t->event_count,&ctx,&pass);
        if (!status && pass) status=sf2_perk_trigger_conditions(t->conditions,t->condition_count,&ctx,&pass);
        e->namespaces=previous;e->owner=owner;e->live_intervals=previous_intervals;e->live_magic=previous_magic;e->live_health=previous_health;
        Sf2AnimResult reconcile=SF2_ANIM_OK;
        for (size_t j=r->namespaces->count;j<map.count;++j) { Sf2PerkModState *ignored;reconcile=ns_find(r->namespaces,map.entries[j].name,&ignored);if (reconcile) break; }
        if (status) return status;
        if (reconcile) return reconcile;
        if (!pass) continue;
        if (p->used>p->capacity || p->capacity>SIZE_MAX/sizeof *p->pool || (p->capacity&&!p->pool) || (t->action_count&&!t->actions)) return SF2_ANIM_ARGUMENT;
        for (size_t j=0;j<t->action_count;++j) {
            if (p->used==p->capacity) return SF2_ANIM_RANGE;
            Sf2PerkModData *d=t->actions[j];if (!d) return SF2_ANIM_ARGUMENT;
            d->owner=p->owner;d->perk_identity=p->perk_identity;
            Sf2PerkModRecord *rec=&p->pool[p->used++];
            status=prepare_record(rec,d,p->owner,emitter,r);if (status) return status;
            status=append(&p->pending,rec);if (status) return status;
        }
    }
    /* 700238: registration order; 7001b4 skips empty pending states. Capture
     * old end and use stable caller storage across recursive expiration. */
    for (size_t i=0;i<f->state_count;++i) {
        Sf2PerkModPerkState *p=f->states[i];if (!p) return SF2_ANIM_ARGUMENT;
        size_t end=p->pending.count;if (!end) continue;
        if (end>p->pending.capacity || !p->pending.records) return SF2_ANIM_ARGUMENT;
        for (size_t j=0;j<end;++j) { status=dispatch_record(&p->active,p->pending.records[j],r);if (status) return status; }
        /* Original clears the temporary vector end BEFORE scanning expired
         * records, so a nested delivery cannot execute these bodies again. */
        p->pending.count=0;
        status=sf2_perk_mod_sweep(&p->active,r);if (status) return status;
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_mod_deliver(Sf2PerkModRuntime *r,uint32_t emitter,uint32_t code) {
    if (!r || !r->fight_present || !r->fight || !r->expressions || !r->actors) return SF2_ANIM_ARGUMENT;
    Sf2PerkModFight *f=r->fight;
    if (f->manager_deliver) return f->manager_deliver(f->manager_context,r,emitter,code);
    if (code!=5 && code!=6 && code!=7 && code!=11) return SF2_ANIM_UNSUPPORTED;
    if (f->state_count>SIZE_MAX/sizeof *f->states || f->trigger_count>SIZE_MAX/sizeof *f->triggers || f->actor_count>SIZE_MAX/sizeof *f->actors) return SF2_ANIM_RANGE;
    if (!f->event_namespace || (f->state_count&&!f->states) || (f->trigger_count&&!f->triggers) || !f->actors || f->actor_count!=r->actor_count) return SF2_ANIM_ARGUMENT;
    /* A ModFlag with Player=Both can expire with null emitter. Predicate
     * identity filtering supports that, but actions requiring a source actor
     * must reject the absent source rather than invent an actor. */
    if (emitter>=r->actor_count && emitter!=UINT32_MAX) return SF2_ANIM_RANGE;
    if (f->depth>=32) return SF2_ANIM_RANGE;
    ++f->depth;Sf2AnimResult status=deliver(r,emitter,code);--f->depth;return status;
}
Sf2AnimResult sf2_perk_mod_prepare(Sf2PerkModRecord *rec,Sf2PerkModData *data,uint32_t incoming,uint32_t source,Sf2PerkModRuntime *runtime) {
    if (!rec || !runtime || !runtime->actors || incoming>=runtime->actor_count) return SF2_ANIM_ARGUMENT;
    if (source>=runtime->actor_count && source!=UINT32_MAX) return SF2_ANIM_RANGE;
    return prepare_record(rec,data,incoming,source,runtime);
}
Sf2AnimResult sf2_perk_mod_dispatch(Sf2PerkModState *state,Sf2PerkModRecord *rec,Sf2PerkModRuntime *runtime) {
    if (!state || !rec || !rec->data || !runtime) return SF2_ANIM_ARGUMENT;
    return dispatch_record(state,rec,runtime);
}
Sf2AnimResult sf2_perk_mod_remove(Sf2PerkModState *state,Sf2PerkModRecord *rec,Sf2PerkModRuntime *runtime) {
    if (!state || !rec || !rec->data || !runtime) return SF2_ANIM_ARGUMENT;
    return expire(state,rec,runtime);
}
Sf2AnimResult sf2_perk_mod_namespace_views(Sf2PerkModFight *fight,Sf2PerkModRuntime *runtime,Sf2PerkModifierNamespaces *map) {
    if (!fight || !runtime || !map) return SF2_ANIM_ARGUMENT;
    return views(fight,runtime,map);
}
Sf2AnimResult sf2_perk_mod_namespace_reconcile(Sf2PerkModRuntime *runtime,const Sf2PerkModifierNamespaces *map) {
    if (!runtime || !runtime->namespaces || !map) return SF2_ANIM_ARGUMENT;
    for (size_t j=runtime->namespaces->count;j<map->count;++j) {
        Sf2PerkModState *ignored;
        Sf2AnimResult s=ns_find(runtime->namespaces,map->entries[j].name,&ignored);
        if (s) return s;
    }
    return SF2_ANIM_OK;
}
Sf2AnimResult sf2_perk_mod_event_slot(Sf2PerkEventNamespace *ns,const char *key,Sf2PerkNamespaceEntry **out) {
    if (!key || !out) return SF2_ANIM_ARGUMENT;
    return event_slot(ns,key,out);
}
