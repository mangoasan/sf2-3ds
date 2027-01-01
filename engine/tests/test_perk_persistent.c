#include "sf2/perk_interpreter.h"
#include <assert.h>
#include <string.h>
#define T(s) {s,sizeof(s)-1}
static unsigned char storage[32768], other[32768], scratch[32768];
static const char *variable;
static Sf2AnimResult resolve(void *ctx,const Sf2PerkStringQuery *q,char *out,size_t cap,size_t *n)
{
    (void)ctx;
    if (q->kind!=2 || !variable) return SF2_ANIM_END;
    size_t length=strlen(variable);
    if (length>=cap) return SF2_ANIM_RANGE;
    memcpy(out,variable,length+1);*n=length;return SF2_ANIM_OK;
}
int main(void)
{
    Sf2PerkStringProgram p={0},old;
    Sf2PerkStringWorkspace store={storage,sizeof storage,64,8},work={scratch,sizeof scratch,64,8};
    char source[]="?F[_A]*3";
    assert(sf2_perk_string_compile(&p,(Sf2ItemText){source,strlen(source)},&store)==SF2_ANIM_OK);
    memset(source,0xa5,sizeof source);
    char out[128];size_t n=0;
    variable="1/3";
    assert(sf2_perk_string_run(&p,resolve,NULL,&work,out,sizeof out,&n)==SF2_ANIM_OK);
    assert(!strcmp(out,"0.999999"));
    variable=NULL;memset(scratch,0xa5,sizeof scratch);
    assert(sf2_perk_string_run(&p,resolve,NULL,&work,out,sizeof out,&n)==SF2_ANIM_OK);
    assert(!strcmp(out,"0.999999"));
    /* Output failure does not roll back a variable already assigned. */
    variable="7";memset(out,0xa5,sizeof out);n=99;
    assert(sf2_perk_string_run(&p,resolve,NULL,&work,out,1,&n)==SF2_ANIM_RANGE);
    assert(n==99 && (unsigned char)out[0]==0xa5);
    variable=NULL;
    assert(sf2_perk_string_run(&p,resolve,NULL,&work,out,sizeof out,&n)==SF2_ANIM_OK);
    assert(!strcmp(out,"21"));
    old=p;Sf2PerkStringWorkspace small={other,1,64,8};
    assert(sf2_perk_string_compile(&p,(Sf2ItemText)T("_B"),&small)==SF2_ANIM_RANGE);
    assert(!memcmp(&p,&old,sizeof p));
    work.query_capacity=63;memset(out,0xa5,sizeof out);n=99;
    assert(sf2_perk_string_run(&p,resolve,NULL,&work,out,sizeof out,&n)==SF2_ANIM_RANGE);
    assert(n==99 && (unsigned char)out[0]==0xa5);
    work.query_capacity=64;
    Sf2PerkStringWorkspace next={other,sizeof other,64,8};
    assert(sf2_perk_string_compile(&p,(Sf2ItemText)T("_A"),&next)==SF2_ANIM_OK);
    assert(sf2_perk_string_run(&p,resolve,NULL,&work,out,sizeof out,&n)==SF2_ANIM_OK);
    assert(!n && !out[0]); /* New tree has no stale value from the previous tree. */
    variable="";
    assert(sf2_perk_string_run(&p,resolve,NULL,&work,out,sizeof out,&n)==SF2_ANIM_OK && !n);
    sf2_perk_string_release(&p);
    assert(!p.root && !p.query_capacity && !p.max_depth);
    assert(sf2_perk_string_run(&p,resolve,NULL,&work,out,sizeof out,&n)==SF2_ANIM_ARGUMENT);
    sf2_perk_string_release(&p);sf2_perk_string_release(NULL);
    return 0;
}
