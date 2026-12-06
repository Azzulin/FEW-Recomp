// Fire Emblem Warriors: the game's own frame limiter, sleeping instead of spinning.
//
// Every logic tick of the main loop ends in Game_FrameLimiter (main 1.5.0, docs/few.md "Relógio da lógica"): it reads
// nn::os::GetSystemTick and calls nn::os::YieldThread in a loop until 60/(int)g_TargetFps periods of 1/59.94 s have
// passed since it last returned (16.68 ms at the game's 60). On the Switch a yield with nothing else to run costs
// nothing. Here it returns at once (svc SleepThread(0) -> host::thread_yield), so the main thread kept a CPU core
// busy for whatever was left of every tick: in menus and light scenes most of it. A handheld pays that core in heat
// and, since the CPU and GPU share one power budget, in GPU clock.
//
// The hook sleeps until just before the same deadline (host::sleep_most_of), then runs the original, which spins only
// the last fraction of a millisecond and stores its tick exactly as before. HWDER_LIMITER_SPIN=1 keeps the old spin
// (comparison). Measured on the Steam Deck (2026-12-06, 60 fps battle): main thread 99% -> 24% of a core, APU
// 10.9 -> 6.1 W, same frame times.
#include "debug_flags.h"
#include "game/guest.h"
#include "game/hook.h"
#include "host/platform.h"
#include "host/timing.h"
#include "hwder/runtime.h"

#ifdef HW_ADDR_Game_FrameLimiter
HW_HOOK(Game_FrameLimiter) {
    static u64 last_ns = 0;  // when the original last returned: the tick it measures from
    static const bool spin = debug::flag(debug::LimiterSpin);
    if (last_ns) {
        float fps = 60.0f;
#ifdef HW_ADDR_g_TargetFps
        fps = game::read<float>(HW_ADDR_g_TargetFps);
#endif
        const int frames = fps >= 1.0f ? 60 / (int)fps : 0;    // the game's own integer math
        const u64 deadline = last_ns + (u64)(frames * 1e9 / 59.94);  // what the original waits for
        const u64 now = host::monotonic_ns();
        if (now < deadline && !spin) host::sleep_most_of((s64)(deadline - now));
    }
    HW_ORIG(Game_FrameLimiter)(c);
    last_ns = host::monotonic_ns();
}
#endif
