#include "sf2/fight_sparks.h"
#include "sf2/arctan.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
int main(void) {
    const Sf2Vec3 point = {900.0f, -80.0f, 3.0f}, along = {12.0f, -5.0f, 1.0f};
    const float frame = 1.0f / 60.0f;
    Sf2FightSpark spark;
    sf2_fight_spark_init(&spark);
    sf2_fight_spark_init(0);
    assert(!sf2_fight_spark_start(&spark, 0u, 29u, frame, &point, &along, 1.0f) && spark.visible && !spark.frame);
    unsigned ticks = 0u;
    while (spark.visible && ticks < 100u) { sf2_fight_spark_tick(&spark, frame); sf2_fight_spark_settle(&spark); ++ticks; }
    assert(ticks == 30u && spark.frame == 29u && spark.angle > 22.0f);
    for (unsigned i = 0; i < SF2_SPARK_RUNS; ++i) assert(!sf2_fight_spark_start(&spark, i, 24u, frame * 0.5f, &point, &along, 2.0f));
    assert(sf2_fight_spark_start(&spark, 9u, 24u, frame * 0.5f, &point, &along, 2.0f) == 1);
    sf2_fight_spark_tick(&spark, frame);
    assert(spark.clip == 9u && spark.frame == 1u && spark.run_count == SF2_SPARK_RUNS);
    float place[2];
    sf2_fight_spark_place(&spark, 10.0f, 0.0f, place);
    assert(fabsf(place[0] - 918.46f) < 0.01f && fabsf(place[1] + 87.69f) < 0.01f);
    assert(sf2_fight_spark_start(&spark, 0u, 0u, frame, &point, &along, 1.0f) == 1 && sf2_fight_spark_start(0, 0u, 1u, frame, &point, &along, 1.0f) == 1);
    Sf2FightDrops drops;
    uint32_t state = 12345u;
    sf2_fight_drops_init(&drops);
    sf2_fight_drops_release(&drops, &state);
    assert(!drops.count && state == 12345u);
    sf2_fight_drops_ask(&drops, &point, &along);
    sf2_fight_drops_release(&drops, &state);
    assert(drops.count == 4u && !drops.asked && state != 12345u);
    for (unsigned i = 0; i < 91u; ++i) { sf2_fight_drops_step(&drops); assert(drops.count == 4u); }
    sf2_fight_drops_step(&drops);
    assert(!drops.count && drops.drops[0].y > point.y);
    sf2_fight_drops_step(0);
    assert(sf2_arctan(INFINITY) > 1.57 && sf2_arctan2f(1.0f, 0.0f) > 1.57f && sf2_arctan2f(0.0f, -1.0f) > 3.14f && isnan(sf2_arctan(NAN)));
    puts("test_fight_sparks: PASS");
}
