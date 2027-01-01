#include "sf2/fight_messages.h"
#include <assert.h>
#include <stdio.h>
int main(void) {
    static Sf2FightMessages list;
    Sf2FightMessagePlace place = {0.0f, 0.0f, 0.0f, 0.0f};
    assert(sf2_fight_messages_init(0, 0u, 1280.0f, 60, 90, 3) && !sf2_fight_messages_init(&list, 0u, 1280.0f, 60, 90, 3));
    assert(list.start == -840.0f && list.rest == 525.0f && list.side == -1);
    assert(sf2_fight_messages_add(&list, SF2_MESSAGE_COMBO) && sf2_fight_messages_add(&list, 9u) && sf2_fight_messages_add(0, 0u));
    assert(!sf2_fight_messages_hit(&list, 0u, 1u, 0u, 1u, 0u) && list.count == 2u && list.items[1].y == -50.0f);
    for (int i = 0; i < 16; ++i) sf2_fight_messages_update(&list);
    assert(list.items[0].x == -520.0f && !list.items[0].arrived);
    for (int i = 0; i < 200; ++i) sf2_fight_messages_update(&list);
    assert(list.count == 0u);
    assert(!sf2_fight_messages_combo(&list, 2, 0) && list.count == 0u && !sf2_fight_messages_combo(&list, 3, 0) && list.count == 1u);
    for (int i = 0; i < 30; ++i) sf2_fight_messages_update(&list);
    assert(list.items[0].shown == 3u && !list.items[0].changing && list.items[0].number_scale >= 1.0f);
    assert(!sf2_fight_messages_combo(&list, 4, -100) && list.count == 1u && list.items[0].frames == 0);
    sf2_fight_message_place(&list, 0u, 138.0f, &place);
    sf2_fight_message_place(&list, 5u, 138.0f, &place);
    sf2_fight_message_place(0, 0u, 138.0f, &place);
    assert(place.picture_y == -260.0f && place.number_x > place.picture_x);
    unsigned finished = 0u;
    for (int i = 0; i < 200; ++i) { sf2_fight_messages_update(&list); finished += list.finished_combo; }
    assert(finished == 4u && list.best_combo == 4 && list.count == 0u);
    {   /* The seconds of a HotGround: one message, its number changes, it stays for its own time. */
        Sf2FightMessages hot;
        assert(!sf2_fight_messages_init(&hot, 0u, 1280.0f, 60, 90, 3) && sf2_fight_messages_hot_ground(&hot, -1, 200) && sf2_fight_messages_hot_ground(0, 1, 200));
        assert(!sf2_fight_messages_hot_ground(&hot, 6, 200) && hot.count == 1u && hot.items[0].type == SF2_MESSAGE_HOT_GROUND && hot.items[0].frames == 200);
        for (int i = 0; i < 60; ++i) sf2_fight_messages_update(&hot);
        assert(hot.items[0].shown == 6u && hot.items[0].arrived && !sf2_fight_messages_hot_ground(&hot, 5, 200) && hot.count == 1u);
        for (int i = 0; i < 20; ++i) sf2_fight_messages_update(&hot);
        assert(hot.items[0].shown == 5u && !sf2_fight_messages_hot_ground(&hot, 0, 200));
        for (int i = 0; i < 400; ++i) sf2_fight_messages_update(&hot);
        assert(!hot.count);
    }
    for (int i = 0; i < SF2_FIGHT_MESSAGES_MAX; ++i) assert(!sf2_fight_messages_add(&list, SF2_MESSAGE_SHOCK));
    assert(sf2_fight_messages_hit(&list, 1u, 1u, 1u, 1u, 1u) == 1);
    for (int i = 0; i < 500; ++i) sf2_fight_messages_update(&list);
    sf2_fight_messages_round(&list);
    sf2_fight_messages_round(0);
    sf2_fight_messages_update(0);
    assert(list.count == 0u);
    puts("test_fight_messages: PASS");
}
