#pragma once
#include "app.h"
#include "sf2/perk_tree.h"

/* The red circle with a number at a button: (35; -25) from its centre, the number 50 in fedfb3 (0x4a4fbbf4, 0x4a5d9c74). From ten on an
 * ellipse. */
inline void draw_notice(const App &app, const ui::View &v, float x, float y, unsigned number, float scale = 1.0f, float alpha = 1.0f) {
    if (!number) return;
    char text[12];
    std::snprintf(text, sizeof(text), "%u", number);
    x += 35.0f * scale;
    y -= 25.0f * scale;
    app.common.draw(v, number < 10u ? "notification_circle" : "notification_ellipse", x, y, scale, alpha);
    app.text.draw(v, text, x, y, 50.0f * scale, ui::faded(ui::kBeige, alpha));
}
/* 0x4a5da248, 0x4a4fef9c: the rewards that wait and the rows of the perk tree; the button Profile has the sum. */
inline void count_notices(App &app) {
    app.rewards_waiting = sf2_feats_waiting(&app.feats);
    app.perks_waiting = sf2_perk_waiting(&app.progress.tree, &app.account);
}
