#ifndef SF2_REWARD_H
#define SF2_REWARD_H
#include "sf2/data_tree.h"
#ifdef __cplusplus
extern "C" {
#endif
/* A <Reward> of stages.xml for a player of a level: its own numbers, those of its <NormalModeReward> and of the <Level Min Max>
 * rows in it that fit (docs/QUESTS.md, 8). The currencies of the forge are not read yet. */
typedef struct { int64_t money, experience; int32_t bonus; float prize_base; int64_t forge[2]; } Sf2StageReward;  /* prize_base: -1, there is none */
/* number: 0 defeat, 1 victory; in a Survival the enemies beaten. Past the last Reward it is the last one. */
int sf2_stage_reward(const Sf2Tree *stages, uint32_t fight, uint32_t number, uint32_t level, Sf2StageReward *out);
uint32_t sf2_stage_rewards(const Sf2Tree *stages, uint32_t fight);         /* how many there are */
/* The same in the mode of the eclipse (eclipse 1): 0x4a27e7c4 keeps a <Reward>, its <NormalModeReward> and its <EclipseModeReward>; in
 * the eclipse the last one counts instead of the second. forge: the <Currency Name="ForgeMaterial1|2" ShowReward="1"> of it, their
 * ExpectedValue whole (the forge is not ported: the port keeps them, docs/ECLIPSE_PLAN.md). */
int sf2_stage_reward_mode(const Sf2Tree *stages, uint32_t fight, uint32_t number, uint32_t level, int eclipse, Sf2StageReward *out);
#ifdef __cplusplus
}
#endif
#endif
