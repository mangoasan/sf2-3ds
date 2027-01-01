#pragma once
#include "battle_data.h"
#include "hud_texture.h"
#include "ui.h"

/* Portraits of the fighters, 0x4a400e04: the places are sf2_fight_panel_portrait. The same files as in the dialogs,
 * where the pictures are drawn at 0.9. */
class HudFaces {
    ui::Atlas faces[2];

public:
    /* A portrait of 270 rows is 70 pixels high here: with half of its rows it is still finer than the screen, and the sheets of 512 x 512 that
     * six of them have take 512 KB of VRAM instead of 1 MB, which the pictures of the location need. */
    bool load(const BattleSpec &battle, const char *own) { return faces[0].load(own, true, true) && faces[1].load(battle.faces[1], true, true); }
    void destroy() { for (auto &f : faces) f.destroy(); }
    void draw(unsigned side) const {
        Sf2FightPlace place;
        sf2_fight_panel_portrait(side, &place);
        const ui::View top = {200.0f, 0.0f, kHudUnit};
        faces[side].draw(top, faces[side].find("face"), place.x, place.y, place.scale_x / 0.9f, place.scale_y / 0.9f);
    }
};
