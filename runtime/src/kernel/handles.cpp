// The kernel handle table. Moved text-for-text from kernel.cpp so the unit tests can link it alone (they stub
// g_kernel_lock and current_thread()).
#include "kernel.h"

#include "debug_flags.h"

namespace kern {

// HOS-like handle values (non-zero, low bits set): (index << 15) | 0x10 with a 15-bit index, so bits 30 and 31 stay
// clear as in HOS (its handles are a 15-bit linear id over a 15-bit slot). Bit 30 matters: a guest mutex word holds
// the owner's handle and uses bit 30 as "has waiters". With a wider index, every handle opened after the 32767th
// carried bit 30, so the game read the owner of a contended mutex wrongly and its threads waited for each other
// forever (issues #2 and #4: a freeze ~30000 short-lived threads in, 20-40 minutes of play). The index wraps after
// 32767 handles (FEW opens one per short-lived thread, about every frame); values still open are skipped, so a wrap
// never replaces a live handle.
Handle HandleTable::add(ObjectPtr obj) {
    KGuard g(g_kernel_lock);
    constexpr u32 kIndexEnd = 1u << 15;
    if (next_ == 0) {  // first handle: HWDER_HANDLE_START lets a test reach the wrap at once
        const int start = debug::value(debug::HandleStart, 1);
        next_ = start >= 1 && start < (int)kIndexEnd ? (u32)start : 1;
    }
    for (u32 tries = 1; tries < kIndexEnd; tries++) {
        Handle h = (next_ << 15) | 0x10;
        next_ = next_ + 1 == kIndexEnd ? 1 : next_ + 1;
        if (table_.count(h)) continue;
        table_[h] = std::move(obj);
        return h;
    }
    hw_fatal("handle table full");
    return 0;
}
ObjectPtr HandleTable::get(Handle h) const {
    KGuard g(g_kernel_lock);
    if (h == kCurrentThread) {
        Thread* t = current_thread();
        // The current thread's object is kept alive by its own handle entry.
        for (auto& [k, v] : table_)
            if (v.get() == t) return v;
        return nullptr;
    }
    auto it = table_.find(h);
    return it == table_.end() ? nullptr : it->second;
}
bool HandleTable::close(Handle h) {
    KGuard g(g_kernel_lock);
    return table_.erase(h) != 0;
}

}  // namespace kern
