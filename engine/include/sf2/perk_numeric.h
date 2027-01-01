#ifndef SF2_PERK_NUMERIC_H
#define SF2_PERK_NUMERIC_H

#include "sf2/animation.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Numeric RPN stage 4a214614/4a210508. The offline compiler supplies the
 * original precedence and binary64 literals; this is executable arithmetic,
 * not the earlier parameter substitution plan. INPUT reads a numeric value
 * supplied by the caller. It does NOT resolve an actor query or reproduce the
 * string/decimal rounding boundaries of 4a20e7dc. */
typedef enum {
    SF2_NUM_LITERAL = 0, SF2_NUM_INPUT, SF2_NUM_ADD, SF2_NUM_SUB,
    SF2_NUM_MUL, SF2_NUM_DIV, SF2_NUM_MOD, SF2_NUM_POW, SF2_NUM_OR,
    SF2_NUM_SIN, SF2_NUM_MAX
} Sf2NumericOp;

typedef struct {
    uint32_t op;
    uint32_t input;
    double literal;
} Sf2NumericInstruction;

/* Caller-owned, disjoint stack is disposable, including on failure. No heap.
 * Validate the complete program/indices/capacity before executing. *out only
 * changes on success. Division by zero returns RANGE (original logs an error
 * and returns zero). MOD truncates/saturates operands as ARM VCVT.S32.F64;
 * a zero converted divisor returns RANGE. IEEE NaN/Inf otherwise propagate.
 * No fast-math or contracted multiply/add. libm pow/sin are required. */
Sf2AnimResult sf2_perk_numeric_eval(double *out,
    const Sf2NumericInstruction *code, uint32_t count,
    const double *inputs, uint32_t input_count,
    double *stack, size_t capacity);

/* Numeric condition primitive 4a209958 -> 4a209258: narrow both operands to
 * binary32 before comparing. Codes: 1 Equal, 2 Greater, 3 GreaterEqual,
 * 4 Less, 5 LessEqual. Unknown codes are false. This does not dispatch a
 * Trigger's Events/Conditions or implement string comparisons. */
uint32_t sf2_perk_numeric_compare(const double *left, const double *right,
    uint32_t comparison);

/* Aspect query arithmetic 4a6dcae0, after argument text -> float conversion.
 * Settings are the original three floats {scale, positive, negative}.
 * Returns raw float bits, before the query's fixed-7 decimal formatting.
 * Argument/settings/output must be disjoint; no actor or Settings loader. */
Sf2AnimResult sf2_perk_aspect_number(uint32_t *out_bits,
    const uint32_t *argument_bits, const uint32_t settings_bits[3]);

typedef struct {
    uint32_t parent, enemy; /* UINT32_MAX for an absent link */
    uint32_t health_bits, pain_bits, style_gain_bits, combo, magic_bullet;
    uint32_t magic_charge_bits, damage_converter_bits, default_aspect_bits;
    uint32_t shock, disarm, is_player;
} Sf2PerkActorNumbers;

typedef enum {
    SF2_PLAYER_HEALTH = 1, SF2_PLAYER_PAIN, SF2_PLAYER_SHOCK,
    SF2_PLAYER_DISARM, SF2_PLAYER_STYLE_GAIN, SF2_PLAYER_COMBO,
    SF2_PLAYER_MAGIC_BULLET, SF2_PLAYER_MAGIC_CHARGE,
    SF2_PLAYER_DAMAGE_CONVERTER, SF2_PLAYER_DEFAULT_ASPECT,
    SF2_PLAYER_IS_PLAYER, SF2_PLAYER_RAID_CHARGE_BULLET
} Sf2PerkPlayerProperty;

typedef struct {
    uint32_t kind; /* 0 boolean, 1 signed int32 decimal, 2 float fixed decimal */
    uint32_t bits;
    uint32_t precision; /* 16 for float query values, 0 otherwise */
} Sf2PerkQueryNumber;

/* Numeric PlayerParameter branch 4a6e0360 -> 4a6dd67c. Snapshot fields are
 * already decoded getter values, not a full actor/ModelInfo. Only an exact
 * "Enemy" argument selects enemy (resolve that text before this call).
 * Combo reads the ROOT PARENT of the selected actor; other fields stay local.
 * Missing actor/unknown property/RaidChargeBullet returns END without writing:
 * original leaves the existing result string unchanged, it does not emit 0.
 * Style is a string and is outside this numeric API. No text formatting here.
 */
Sf2AnimResult sf2_perk_player_number(Sf2PerkQueryNumber *out,
    const Sf2PerkActorNumbers *actors, uint32_t count, uint32_t me,
    uint32_t enemy_argument, uint32_t property);

#ifdef __cplusplus
}
#endif
#endif
