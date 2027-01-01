#include "sf2/action.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

typedef struct { Sf2ActionGate *gate; const Sf2ActionBase *rows; unsigned calls; } Context;
static uint32_t calls, order[4];
static void execute(void *action, void *model)
{
    assert(model == &calls);
    order[calls++] = *(uint32_t *)action;
}

static void listener(void *opaque, uint32_t event, const uint32_t *indices, uint32_t count)
{
    Context *ctx = opaque;
    assert(event == 4 && count == 2 && indices[0] == 0 && indices[1] == 2);
    assert(ctx->gate->frame_changed == 0 && ctx->gate->phase_boundary == 1);
    ++ctx->calls;
    uint32_t selected = 123;
    /* Reentry after consumption must not overwrite the live temporary list. */
    assert(sf2_actions_dispatch(ctx->gate, ctx->rows, 3, NULL, 0, &selected, listener, ctx) == SF2_ANIM_OK);
    assert(selected == 0 && indices[0] == 0 && indices[1] == 2 && ctx->calls == 1);
    ctx->gate->frame_changed = 1; /* A listener's rearm survives return. */
}

int main(void)
{
    const Sf2ActionBase rows[] = {{1,0,7},{1,1,7},{1,0,7}};
    Sf2ActionGate gate = {5,4,0,1,1}, saved = gate;
    uint32_t scratch[] = {0xa5a5a5a5,0xa5a5a5a5}, selected = 123;
    assert(sf2_actions_dispatch(&gate, rows, 3, scratch, 1, &selected, NULL, NULL) == SF2_ANIM_RANGE);
    assert(memcmp(&saved,&gate,sizeof(gate)) == 0 && selected == 123 && scratch[0] == 0xa5a5a5a5);
    assert(sf2_actions_dispatch(&gate, NULL, 3, scratch, 2, &selected, NULL, NULL) == SF2_ANIM_ARGUMENT);
    assert(gate.frame_changed == 1 && selected == 123);
    assert(sf2_actions_dispatch(&gate, rows, 3, NULL, 2, &selected, NULL, NULL) == SF2_ANIM_ARGUMENT);
    Context context = {&gate,rows,0};
    assert(sf2_actions_dispatch(&gate, rows, 3, scratch, 2, &selected, listener, &context) == SF2_ANIM_OK);
    assert(context.calls == 1 && gate.frame_changed == 1 && selected == 2);
    gate.phase_boundary = 0;
    assert(sf2_actions_dispatch(&gate, NULL, 99, NULL, 0, &selected, NULL, NULL) == SF2_ANIM_OK);
    assert(gate.frame_changed == 1 && selected == 0);
    gate.phase_boundary = 1;
    assert(sf2_actions_dispatch(&gate, NULL, 0, NULL, 0, &selected, NULL, NULL) == SF2_ANIM_OK);
    assert(gate.frame_changed == 0 && selected == 0);
    gate = (Sf2ActionGate){UINT32_MAX,3,0,1,1};
    assert(sf2_action_source_frame(&gate) == 0);
    gate.working_index = UINT32_MAX;
    assert(sf2_action_source_frame(&gate) == UINT32_MAX-3);
    uint32_t ids[] = {4,7};
    Sf2ActionExecutor executors[] = {{ids,execute},{ids+1,execute}};
    const uint32_t selection[] = {1,0,1}, invalid[] = {0,2};
    assert(sf2_actions_execute(executors,2,invalid,2,&calls) == SF2_ANIM_RANGE && calls == 0);
    assert(sf2_actions_execute(executors,2,selection,3,&calls) == SF2_ANIM_OK);
    assert(calls == 3 && order[0] == 7 && order[1] == 4 && order[2] == 7);
    puts("Action gate, borrowed vector/reentry and atomic errors: PASS");
    return 0;
}
