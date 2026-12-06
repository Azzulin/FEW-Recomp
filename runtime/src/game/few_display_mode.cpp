// Fire Emblem Warriors: 60 fps battles through the game's own Performance mode ("60 fps na batalha"), and the
// experimental 40 fps mode.
//
// How the game picks its frame rate (main 1.5.0, read from the code; names in tools/recomp/symbols.txt and the
// details in docs/few.md "Modos de exibição" and "Relógio da lógica"):
//   Display_SetMode (sys, mode) stores mode 0..5 at sys+0x9cb4 (and a configuration id at sys+0x44). The mode is
//     chosen from the console's operation mode and the Performance option: handheld 2, docked 0 (quality) or 1
//     (performance); 3..5 are the same three plus 3 (another layout the game switches to). The main loop calls it
//     once per logic step, right after storing the step (1/g_TargetFps s, 60 steps a second) at sys+0x9cb0.
//   Display_GetSize: modes 0, 1, 3, 4 output 1920x1080; 2 and 5 output 1280x720.
//   Display_GetPresentInterval: modes 1 and 4 always present every vsync (60 Hz). The others present every second
//     vsync (30 Hz) as soon as the scene has content (a battle), 60 Hz otherwise (menus).
//   The logic always runs 60 steps a second. At swap interval 2 the game draws a frame only when the previous one is
//     done and runs two steps per frame (measured: 59.9 steps/s at 30 fps); at interval 1 it draws every step, so a
//     host that shows its frames late slows the game down (the Steam Deck's 30 fps limiter halved its speed).
//     Display_IsQualityMode (modes 0, 2, 3, 5) also tunes the dynamic resolution controller (DynRes_Update averages
//     30 frames instead of 60) and Display_ModelDrawDistance gives characters 2000 units of draw distance, not 1500.
// The runtime reports a docked console (service/applet.cpp), so a new save runs in mode 0: 30 fps battles. With the
// option on (the default), this hook turns quality modes 0 and 3 into their performance twins 1 and 4, which is what
// choosing Performance in the game's options does. While the byte at sys+0xa6b2 is set (real-time cutscenes) the
// frame function forces interval 2 anyway; the hook leaves those calls alone.
// Display_SetMode also stores a configuration id at sys+0x44 (mode 0: 0, 1: 3, 2: 5, 3: 7, 4: 8, 5: 9) that picks the
// 3D render size; with fps60_1080p the hook gives Performance mode the Quality id (1920x1080 instead of 1280x720),
// and with fps30_720p (the Steam Deck's default) it gives Quality mode the Performance id: 30 fps at 1280x720, the
// height of the Deck's screen, with everything else as in Quality mode (effects, character draw distance).
//
// The 40 fps mode (fps40, experimental): the game stays in Quality mode at the Performance mode's 1280x720,
// Display_GetPresentInterval answers 2 everywhere (menus too), and the presenter releases those frames every 25 ms
// instead of 33 (display::set_two_vsync_hz). The logic keeps its 60 steps a second and the game draws a frame when the
// previous one is done, so it draws 40 a second, each one or two steps on, at its normal speed (Windows test,
// 2026-12-06: 25.0 ms per frame, 59.9 steps/s). The first try set g_TargetFps to 40 instead: the main step followed,
// but much of the game advances per step, and on the Deck everything ran at two thirds of its speed.
#include <cstdio>

#include "game/guest.h"
#include "game/hook.h"
#include "gpu/display.h"
#include "gpu/settings.h"
#include "host/platform.h"
#include "hwder/runtime.h"

namespace {
// 40 fps mode in effect: chosen in the menu and not overridden by 60 fps battles (F2 goes back to 40 from 60).
bool fps40_on() {
    const settings::Video& video = settings::video();
    return video.fps40 && !video.battle_60fps;
}

// Every ~10 s: logic steps per second and game seconds per real second, from the step the main loop just stored.
// 60 steps/s at 1.00x is normal; a host that shows interval-1 frames slower than the game asked runs it in slow
// motion (a 50 Hz screen with 60 fps battles: 50 steps/s, 0.83x; the Steam Deck's 30 fps limiter: 0.5x). Real-time
// cutscenes read about 2x with the game's own settings too (Deck, 2026-12-06: 120 steps/s): the game runs two steps
// per frame there, alternating the cutscene byte, so the line says how many of its steps were in one.
void report_clock(u64 sys, bool cutscene) {
    static u64 start = 0;
    static u32 steps = 0, cutscene_steps = 0;
    static double game_s = 0;
    const u64 now = host::monotonic_ns();
    if (!start) {
        start = now;
        return;
    }
    steps++;
    if (cutscene) cutscene_steps++;
    const float step = game::read<float>(sys + 0x9cb0);
    if (step > 0.0f && step < 1.0f) game_s += step;
    const double wall = (now - start) / 1e9;
    if (wall < 10.0) return;
    char note[48] = "";
    if (cutscene_steps) snprintf(note, sizeof(note), ", %u%% in a real-time cutscene", cutscene_steps * 100 / steps);
    hw_log("few: game clock: %.1f steps/s, %.2fx speed%s", steps / wall, game_s / wall, note);
    start = now;
    steps = cutscene_steps = 0;
    game_s = 0;
}
}  // namespace

// gen_main leaves a symbol out when it cannot find its code in the user's release (tools/recomp/symbol_sigs.py,
// GitHub issue #1): the hook is then not built and the game keeps its own behaviour.
#ifdef HW_ADDR_Display_SetMode
HW_HOOK(Display_SetMode) {
    const u64 sys = c->x[0];
    const u32 mode = (u32)c->x[1];
    const settings::Video& video = settings::video();
#ifdef HW_ADDR_Display_GetPresentInterval
    const bool fps40 = fps40_on();
#else
    const bool fps40 = false;  // the interval hook was not built for this release: no 40 fps mode
#endif
    const bool cutscene = game::read<u8>(sys + 0xa6b2) != 0;
    u32 to = mode;
    if (video.battle_60fps && (mode == 0 || mode == 3) && !cutscene) to = mode + 1;
    // The game calls this once per logic step: log only the first few distinct calls.
    static u32 last = ~0u, logged = 0;
    if (((mode << 8) | to) != last && logged < 4) {
        last = (mode << 8) | to;
        logged++;
        if (to != mode) hw_log("few: display mode %u -> %u (60 fps battles, the game's Performance mode)", mode, to);
        else hw_log("few: display mode %u%s", mode, fps40 ? " (40 fps mode)" : "");
    }
    c->x[1] = to;
    HW_ORIG(Display_SetMode)(c);
    // Performance mode renders its 3D at configuration 3 (1280x720, down to 1120x630); configuration 0 is Quality's
    // 1920x1080. The configuration id only picks render target sizes (DynRes_Update and its tables), so 60 Hz keeps
    // the Quality picture with it. The 40 fps mode always takes the Performance size.
    if (to != mode && video.full_res_60) game::write<u32>(sys + 0x44, mode == 0 ? 0u : 7u);
    if (to == mode && (mode == 0 || mode == 3) && (video.low_res_30 || fps40))
        game::write<u32>(sys + 0x44, mode == 0 ? 3u : 8u);
    display::set_two_vsync_hz(fps40 ? 40 : 0);
    report_clock(sys, cutscene);
}
#endif

// 40 fps mode: every frame at swap interval 2, menus included, so the game always draws only when the previous frame
// is done and keeps its 60 logic steps a second (at interval 1 it draws every step and waits for the screen). The
// presenter shows those frames every 25 ms. g_PresentInterval, Display_Apply and the presenter all see the 2.
#ifdef HW_ADDR_Display_GetPresentInterval
HW_HOOK(Display_GetPresentInterval) {
    HW_ORIG(Display_GetPresentInterval)(c);
    if (fps40_on()) c->x[0] = 2;
}
#endif

// The dynamic resolution controller steps the configuration id within its mode's group (0-2, 3-4, 5-6; 7-9 fixed) from
// the GPU time it reads in its timestamp reports. Here those report when the command thread reaches them, not when the
// GPU did the work, so the "GPU time" includes command-thread latency and the picture drops to the lowest step while
// the GPU idles. Keep each group's first (largest) configuration, or with res_630p the Performance group's lower
// step (id 4: 1120x630 instead of 1280x720; docs/few.md "Resolução dinâmica").
#ifdef HW_ADDR_DynRes_Update
HW_HOOK(DynRes_Update) {
    static const u32 kGroupTop[10] = {0, 0, 0, 3, 3, 5, 5, 7, 8, 9};
    const u32 id = (u32)c->x[0];
    u32 to = id < 10 ? kGroupTop[id] : id;
    if (to == 3 && settings::video().res_630p) to = 4;
    static u32 last = ~0u;
    if (to != last && (to == 3 || to == 4)) {
        last = to;
        hw_log("few: 3D resolution configuration %u (%s)", to, to == 4 ? "1120x630" : "1280x720");
    }
    c->x[0] = to;
}
#endif
