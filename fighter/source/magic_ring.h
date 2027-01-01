#pragma once
#include "figure_mesh.h"
#include "ui.h"
#include "sf2/fight_cooldown.h"

/* The charge of the magic of the player, a button of the touch screen in the original (0x4a417cfc -> 0x4a417a30 -> 0x4a16420c, +0x134 of the
 * buttons); here it stands on the bottom screen beside the pause and only shows, the magic is on X:
 *
 *   the ring     magic_progress.png from the top clockwise (0x4a194b08), current x 3.6 degrees; current goes to its target by 1 in a frame of the
 *                fight (0x4a16436c), so after a throw the ring runs back in 100 frames; it stands still while the fight does (0x4a4165f4)
 *   the target   100 with a ready magic, or the charge, 97 at most (0x4a4983a4 -> 0x4a496e1c -> 0x4a4076ac)
 *   full         magic_full.png lies on the button while current is 100 (0x4a164154). It does not pulse: 0x4a4173a0 belongs to the button of a
 *                raid (0x4a417b88, btn_charge_normal.png)
 *   no magic     no button (0x4a40bb78 compares the thing with the bare one, NoMagic); <NoButton> takes away only Punch and Kick in the data
 *
 * The target is read from the fighter in every frame, not told by a message: the original tells it at every change, so both are the same. The one
 * difference would be an InitialCharge in round 1, which the original hides (0x4a414e54 -> 0x4a418180 sets the ring to 0 behind it); in the
 * data RechargeMagicEachRound is only for the bot. */
struct MagicRing {
    Sf2PerkCooldownIndicator state{0u, 0x3f800000u, 0u};
    float degrees = 0.0f;
    uint32_t full = 0;
    bool there = false, pressed = false;

    float percent() const { return degrees / 3.6f; }
    bool moves() const { return there && state.current_bits != state.target_bits; }
    /* Another opponent (stay) finds the ring where it was. */
    void begin(bool is_there, bool stay) {
        if (!stay) { state = {0u, 0x3f800000u, 0u}; degrees = 0.0f; full = 0u; }
        there = is_there;
        pressed = false;
    }
    void snap_full() {
        state = {0x42c80000u, 0x3f800000u, 0x42c80000u};
        degrees = 360.0f;
        full = 1u;
    }
    /* Behind every frame of the fight. */
    void step(float charge, int32_t ready) { follow(ready > 0 ? 1.0f : charge); }
    /* The button of the thing that is thrown (+0x130 of the buttons, 0x4a417cfc: the same ring, ranged_full.png on it) tells the time of a mine:
     * a Perk sets it (SetCooldown), 0x4a497588 tells its part in every frame. */
    void follow(float part) {
        if (!there) return;
        Sf2FightCooldownMessage told = {16u, 0u, UINT32_MAX, UINT32_MAX};
        std::memcpy(&told.fraction_bits, &part, sizeof(part));
        const Sf2FightCooldownHud hud = {{nullptr, nullptr, nullptr, &state, nullptr}};
        (void)sf2_fight_cooldown_notify(&hud, &told);
        degrees = sf2_fight_cooldown_step(&state, &full);
    }
};

/* Its pictures: only while a fight with a magic is open. */
class MagicButton {
    ui::Atlas pictures;
    const char *file, *plain, *held, *whole;
    static constexpr float kScale = 2.0f;                   /* a texel for a pixel (tools/sf2_ui_assets.py magic) */

public:
    static constexpr float kRadius = 55.0f * kScale;        /* units */
    MagicButton(const char *f = "romfs:/ui/magic.sf2", const char *p = "btn_magic_normal", const char *h = "btn_magic_action", const char *w = "magic_full")
        : file(f), plain(p), held(h), whole(w) {}
    bool load() { return pictures.loaded() || pictures.load(file, true); }
    void destroy() { pictures.destroy(); }
    bool loaded() const { return pictures.loaded(); }
    void draw(const ui::View &v, const MagicRing &ring, float x, float y) const {
        pictures.draw(v, ring.pressed ? held : plain, x, y, kScale);
        if (ring.full) pictures.draw(v, whole, x, y, kScale);
        const ui::Picture *p = pictures.find("magic_progress");
        if (ui::Look::counting) { ui::Look::all(v.px(x), v.py(y), p ? ring.degrees : -1.0f); return; }
        if (!p || ring.degrees <= 0.0f) return;
        C3D_Tex *t = pictures.texture(p);
        const float texels = static_cast<float>(p->width) / p->w, pixels = kScale * v.unit;      /* of a unit of the picture */
        const float u = static_cast<float>(p->x) + (p->canvas_w * 0.5f - p->left) * texels, w = static_cast<float>(p->y) + (p->canvas_h * 0.5f - p->top) * texels;
        FigureMesh::sector(t, v.px(x), v.py(y), kRadius * v.unit, u / static_cast<float>(t->width), 1.0f - w / static_cast<float>(t->height),
                           texels / pixels / static_cast<float>(t->width), -texels / pixels / static_cast<float>(t->height), ring.degrees / 360.0f);
    }
};
