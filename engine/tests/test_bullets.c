#include "sf2/bullets.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

typedef struct { Sf2BulletModel *models; uint32_t events; } Context;
static void notify(void *opaque, uint32_t model, uint32_t event, const Sf2BulletEvent *payload)
{
    Context *ctx = opaque;
    assert(model == 0 && payload->kind == 17);
    if (ctx->events == 0) {
        assert(event == 12 && payload->fraction_bits == 0);
        ctx->models[0].raid_count = 5;
    } else assert(event == 18 && payload->value_0c == 5);
    ++ctx->events;
}
int main(void)
{
    Sf2BulletModel models[] = {{UINT32_MAX,1,0,1,1,0,UINT32_MAX},{0,1,0,1,1,0,0}};
    Sf2ActionAddBullets action = {{1,0,0},1,UINT32_MAX};
    Sf2BulletModel saved[2];memcpy(saved,models,sizeof(models));
    models[0].parent=1;
    assert(sf2_bullets_apply(models,2,0,&action,NULL,NULL,NULL) == SF2_ANIM_RANGE);
    assert(models[0].raid_count == 1 && models[0].raid_spends == UINT32_MAX);
    memcpy(models,saved,sizeof(models));
    action.bullet_type=2;
    assert(sf2_bullets_apply(models,2,0,&action,NULL,NULL,NULL) == SF2_ANIM_UNSUPPORTED);
    assert(memcmp(models,saved,sizeof(models)) == 0);
    action.bullet_type=1;
    Context ctx = {models,0};
    assert(sf2_bullets_apply(models,2,0,&action,notify,NULL,&ctx) == SF2_ANIM_OK);
    assert(ctx.events == 3 && models[0].raid_count == 5 && models[0].raid_spends == 0);
    puts("Bullets: parent cycle/type rejection, wrap and listener reload passed");
    return 0;
}
