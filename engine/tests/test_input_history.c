#include "sf2/input_history.h"
#include <assert.h>
#include <string.h>

int main(void) {
    Sf2InputHistory s, before;
    Sf2InputNotification n;
    sf2_input_history_init(&s);
    assert(s.button_count == 150 && s.buttons[149].physical == 150);
    assert(sf2_input_history_press(&s,13,&n)==0 && n.emitted && n.channel==0);
    assert(sf2_input_history_release(&s,13,&n)==0 && !n.emitted);
    assert(s.current.hold_count==1); /* release in Tap leaves Hold until tick */
    assert(sf2_input_history_tick(&s)==0 && s.current.hold_count==0);
    assert(sf2_input_history_press(&s,13,&n)==0 && s.current.tap_count==2);
    for (unsigned i=0;i<15;++i) assert(sf2_input_history_tick(&s)==0);
    assert(s.recent_count==2);
    assert(sf2_input_history_tick(&s)==0 && s.recent_count==0 && s.current.tap_count==2);
    s.frame_ticks=30;
    assert(sf2_input_history_tick(&s)==0 && s.current.tap_count==0);
    assert(sf2_input_history_release(&s,13,&n)==0 && n.emitted && n.channel==1);
    assert(s.current.release_count==1 && s.current.hold_count==0);
    s.current.orientation=255;s.published.orientation=3;s.published.opaque[4]=0xabcdef01;
    assert(sf2_input_history_publish(&s)==0 && s.published.release[0]==13);
    assert(s.published.orientation==3 && s.published.opaque[4]==0xabcdef01);
    s.frame_ticks=0xffffffff;s.recent_ticks=0xffffffff;
    assert(sf2_input_history_tick(&s)==0 && s.frame_ticks==0 && s.recent_ticks==0);
    assert(sf2_input_history_reset(&s)==0 && s.current.orientation==255);
    assert(s.published.orientation==3 && s.published.opaque[4]==0xabcdef01);
    s.current.release_count=151;before=s;n.emitted=123;
    assert(sf2_input_history_press(&s,1,&n)==SF2_ANIM_ARGUMENT && !memcmp(&s,&before,sizeof(s)) && n.emitted==123);
    assert(sf2_input_history_tick(&s)==SF2_ANIM_ARGUMENT && !memcmp(&s,&before,sizeof(s)));
    assert(sf2_input_history_reset(NULL)==SF2_ANIM_ARGUMENT);
    sf2_input_history_init(NULL);
    /* Caller-provided aliases and full Release storage: reject before mutation. */
    sf2_input_history_init(&s);s.current.hold_count=1;s.current.hold[0]=13;
    s.current.release_count=150;before=s;
    assert(sf2_input_history_release(&s,13,&n)==SF2_ANIM_RANGE && !memcmp(&s,&before,sizeof(s)));
    return 0;
}
