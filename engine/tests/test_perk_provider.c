#include "sf2/perk_interpreter.h"
#include <assert.h>
#include <string.h>
#define T(s) {s,sizeof(s)-1}
static Sf2AnimResult get(void *ctx,const Sf2PerkStringQuery *q,char *out,size_t cap,size_t *n)
{
    unsigned *calls=ctx;++*calls;(void)q;
    if (cap<2) return SF2_ANIM_RANGE;
    out[0]='7';out[1]=0;*n=1;return SF2_ANIM_OK;
}
int main(void)
{
    unsigned ordinary=0,external=0;char out[8];size_t n=99;
    Sf2PerkStringBindings b={NULL,get,NULL,NULL,&ordinary,&external};
    Sf2PerkStringQuery q={2,T("_$A"),T(""),NULL,0,T("old")};
    memset(out,0xa5,sizeof out);
    assert(sf2_perk_string_bound_resolve(&b,&q,out,sizeof out,&n)==SF2_ANIM_END && !ordinary && !external);
    assert(n==99 && (unsigned char)out[0]==0xa5);
    b.external=get;
    assert(sf2_perk_string_bound_resolve(&b,&q,out,sizeof out,&n)==SF2_ANIM_OK && !ordinary && external==1);
    q.name=(Sf2ItemText)T("_A$");
    assert(sf2_perk_string_bound_resolve(&b,&q,out,sizeof out,&n)==SF2_ANIM_OK && ordinary==1 && external==1);
    q.name=(Sf2ItemText){NULL,2};
    assert(sf2_perk_string_bound_resolve(&b,&q,out,sizeof out,&n)==SF2_ANIM_ARGUMENT);
    q.name=(Sf2ItemText)T("_$A");b.external=NULL;
    assert(sf2_perk_string_bound_resolve(&b,&q,out,sizeof out,&n)==SF2_ANIM_END && external==1);
    return 0;
}
