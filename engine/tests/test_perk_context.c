#include "sf2/perk_context.h"
#include <assert.h>
#include <string.h>
#define T(s) {s, sizeof(s)-1}

int main(void)
{
    Sf2PerkContext s = {0};
    Sf2PerkStringQuery q = {1,T("Hit"),T("Animations"),NULL,0,T("Me")};
    char out[128]; size_t n = 99;
    memset(out,0xa5,sizeof out);
    assert(sf2_perk_context_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_END);
    assert(n==99 && (unsigned char)out[0]==0xa5);
    s.queries.fight_present=s.hit.present=1;
    const Sf2ItemText names[]={T(""),T("A"),T("")};
    s.hit.animations=names;s.hit.animation_count=3;
    assert(sf2_perk_context_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_OK);
    assert(!strcmp(out,"|A|") && n==3);
    memset(out,0xa5,sizeof out);n=99;
    assert(sf2_perk_context_resolve(&s,&q,out,3,&n)==SF2_ANIM_RANGE);
    assert(n==99 && (unsigned char)out[0]==0xa5);
    s.hit.animations=NULL;
    assert(sf2_perk_context_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_ARGUMENT);
    q.property=(Sf2ItemText)T("Player");s.queries.numbers.me=3;
    assert(sf2_perk_context_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_RANGE);
    q.property=(Sf2ItemText)T("DefenseAttribute");s.hit.defense_attribute=(Sf2ItemText){NULL,1};
    assert(sf2_perk_context_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_ARGUMENT);
    q.name=(Sf2ItemText)T("UniformFloatRandom");
    uint32_t seed=s.random_state;
    assert(sf2_perk_context_resolve(&s,&q,out,1,&n)==SF2_ANIM_RANGE);
    assert(s.random_state!=seed && n==99 && (unsigned char)out[0]==0xa5);
    uint32_t scale=0x3f800000,bits=99;
    assert(sf2_perk_uniform(NULL,&scale,&bits)==SF2_ANIM_ARGUMENT && bits==99);
    assert(sf2_perk_uniform(&seed,&scale,&seed)==SF2_ANIM_ARGUMENT);
    assert(sf2_perk_hit_base(NULL,&bits)==SF2_ANIM_ARGUMENT && bits==99);
    assert(sf2_perk_round(&bits,&scale,0,4)==SF2_ANIM_RANGE && bits==99);
    q.name=(Sf2ItemText)T("Round");q.argument_count=1;q.arguments=NULL;
    assert(sf2_perk_context_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_ARGUMENT);
    q.argument_count=0;
    assert(sf2_perk_context_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_OK);
    assert(!strcmp(out,"RoundingError"));
    const Sf2ItemText args[]={T("1"),T("9999999999999999999999999999999999999")};
    q.arguments=args;q.argument_count=2;
    memset(out,0xa5,sizeof out);n=99;
    assert(sf2_perk_context_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_RANGE);
    assert(n==99 && (unsigned char)out[0]==0xa5);
    const Sf2ItemText bad_args[]={T("1"),T("2"),{NULL,1}};
    q.arguments=bad_args;q.argument_count=3;
    assert(sf2_perk_context_resolve(&s,&q,out,sizeof out,&n)==SF2_ANIM_ARGUMENT);
    return 0;
}
