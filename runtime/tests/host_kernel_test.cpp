// Synthetic guest-thread integration: no generated code, game files, saves or keys.
#include "host/platform.h"
#include "kernel/kernel.h"
#include "kernel/sync.h"
#include <atomic>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <vector>

namespace {
std::atomic<int> entered{0}, finished{0};
std::atomic<bool> woke{false};
void* ready;
void* done;
void check(bool condition, const char* text) {
    if (!condition) { std::fprintf(stderr, "FAIL: %s\n", text); std::exit(1); }
}

// Guest-style mutex and condition variable, as nn::os/libnx do them: lock and unlock are a CAS on the mutex word
// outside the kernel, which only sees the contended cases (ArbitrateLock/Unlock, WaitProcessWideKeyAtomic).
constexpr u32 kWaiters = 0x40000000;
alignas(64) u32 g_mutex;
alignas(64) u32 g_key;
int g_inside;  // threads inside the critical section: must stay 0 or 1
std::atomic<int> g_overlaps{0}, g_stress_done{0};
std::atomic<bool> g_stress_stop{false};
void* g_stress_event;
void guest_lock() {
    const kern::Handle self = kern::current_thread()->handle;
    for (;;) {
        u32 v = 0;
        if (__atomic_compare_exchange_n(&g_mutex, &v, self, false, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED)) break;
        if (!(v & kWaiters) &&
            !__atomic_compare_exchange_n(&g_mutex, &v, v | kWaiters, false, __ATOMIC_RELAXED, __ATOMIC_RELAXED))
            continue;
        kern::arbitrate_lock(v & ~kWaiters, (u64)&g_mutex, self);
        if ((__atomic_load_n(&g_mutex, __ATOMIC_ACQUIRE) & ~kWaiters) == self) break;
    }
    if (++g_inside != 1) g_overlaps++;
}
void guest_unlock() {
    --g_inside;
    u32 v = kern::current_thread()->handle;
    if (!__atomic_compare_exchange_n(&g_mutex, &v, 0u, false, __ATOMIC_RELEASE, __ATOMIC_RELAXED) && (v & kWaiters))
        kern::arbitrate_unlock((u64)&g_mutex);
}
// Waiters sleep on the condition variable, churners take and drop the mutex, the signaler wakes the condition
// variable without holding it. Every lock path is exercised: userland CAS, ArbitrateLock/Unlock and the hand-off of
// a signaled waiter.
void stress_body(u64 role) {
    const kern::Handle self = kern::current_thread()->handle;
    while (!g_stress_stop.load(std::memory_order_relaxed)) {
        if (role == 3) {
            guest_lock();
            --g_inside;
            if (kern::wait_process_wide_key((u64)&g_mutex, (u64)&g_key, self, 200000) != 0) guest_lock();
            else if (++g_inside != 1) g_overlaps++;
            guest_unlock();
        } else if (role == 4) {
            guest_lock();
            guest_unlock();
        } else {
            kern::signal_process_wide_key((u64)&g_key, -1);
        }
    }
    g_stress_done++;
    host::event_signal(g_stress_event);
}
}
extern "C" void hw_log(const char* format, ...) { va_list args; va_start(args, format); std::vfprintf(stderr, format, args); va_end(args); std::fputc('\n', stderr); }
extern "C" void hw_fatal(const char* text) { std::fprintf(stderr, "FATAL: %s\n", text); std::abort(); }
extern "C" void hw_call(Ctx* context, u64 entry) {
    auto* self = kern::current_thread();
    check(self && self->ctx == context, "guest context/thread binding");
    check(context->x[0] == 0x1234 && context->sp == 0x4000100000ull, "guest argument/stack");
    check(context->tpidrro_el0 == self->tls, "guest TLS register");
    if (entry == 1) {
        entered++;
        kern::g_kernel_lock.lock();
        kern::g_kernel_lock.lock();
        host::event_signal(ready);
        woke = kern::park_current_thread(2000000000);
        // Releasing both levels after the wait exercises recursion-depth restoration.
        kern::g_kernel_lock.unlock();
        kern::g_kernel_lock.unlock();
        check(finished.load() == 1, "other thread acquired kernel lock while parked");
        host::event_signal(done);
    } else if (entry == 2) {
        // A short-lived thread: returns at once (ExitThread).
    } else if (entry >= 3 && entry <= 5) {
        stress_body(entry);
    } else check(false, "synthetic entry");
}
int main() {
    kern::mem::init();
    ready = host::event_create(); done = host::event_create();
    check(ready && done, "test events");
    auto thread = kern::create_thread(1, 0x1234, 0x400010000full, 44, 0);
    thread->handle = kern::g_handles.add(thread);
    check(!entered && !thread->started, "creation is dormant until StartThread");
    check(reinterpret_cast<std::uintptr_t>(thread->ctx) % 64 == 0, "CPU context alignment");
    check(!host::event_wait(ready, 1000000), "dormant callback never runs");
    kern::start_thread(thread.get());
    check(host::event_wait(ready, 2000000000), "guest callback started");
    {
        kern::KGuard lock(kern::g_kernel_lock);
        finished++;
        kern::wake_thread(thread.get());
    }
    check(host::event_wait(done, 2000000000), "guest resumed after wake");
    host::thread_join_release(thread->host_handle);
    thread->host_handle = nullptr;
    check(woke && thread->exited && thread->is_signaled(), "ExitThread publishes thread signal");
    host::event_release(thread->wake_event); thread->wake_event = nullptr;
    host::event_release(ready); host::event_release(done);
    host::aligned_release(thread->ctx); thread->ctx = nullptr;

    // Threads that ended and whose handle was closed give their TLS slot back (issue #2: the 16 MiB TLS region
    // ran out after ~32768 short-lived threads). Far more threads than the region holds, a few alive at a time.
    const auto threads_before = kern::all_threads().size();
    u64 first_tls = 0;
    for (int i = 0; i < 40000; i++) {
        auto t = kern::create_thread(2, 0x1234, 0x400010000full, 44, 0);
        t->handle = kern::g_handles.add(t);
        if (!first_tls) first_tls = t->tls;
        check(t->tls >= kern::mem::kTlsBase && t->tls < kern::mem::kTlsBase + 0x1000, "TLS slot reused");
        kern::start_thread(t.get());
        while (!t->exited) host::thread_yield();
        kern::g_handles.close(t->handle);  // the game's CloseHandle after joining the thread
    }
    check(kern::all_threads().size() <= threads_before + 1, "ended threads released");
    check(first_tls != 0, "short-lived threads ran");

    // Contended guest mutexes once more than 32767 handles were opened (the 40000 threads above). Handles with bit 30
    // set, the mutex word's "has waiters" flag, made threads wait for each other forever (issues #2 and #4: the game
    // froze ~30000 short-lived threads in).
    g_stress_event = host::event_create();
    const u64 roles[] = {3, 3, 4, 4, 5, 5};
    std::vector<std::shared_ptr<kern::Thread>> stress;
    for (u64 role : roles) {
        auto t = kern::create_thread(role, 0x1234, 0x400010000full, 44, 0);
        t->handle = kern::g_handles.add(t);
        stress.push_back(t);
    }
    for (auto& t : stress) kern::start_thread(t.get());
    // Run for 3 s, then every thread must leave within 10 s: one stuck on the mutex never does.
    host::event_wait(g_stress_event, 3000000000ll);
    g_stress_stop = true;
    const u64 start = host::monotonic_ns();
    while (g_stress_done.load() < (int)stress.size() && host::monotonic_ns() - start < 10000000000ull)
        host::event_wait(g_stress_event, 100000000);
    if (g_stress_done.load() < (int)stress.size()) {
        std::fprintf(stderr, "FAIL: condvar/mutex stress deadlocked (mutex word 0x%08x, %d of %zu threads done)\n",
                     __atomic_load_n(&g_mutex, __ATOMIC_SEQ_CST), g_stress_done.load(), stress.size());
        for (size_t i = 0; i < stress.size(); i++) {
            const char* kind = stress[i]->wait_kind.load();
            std::fprintf(stderr, "  role %llu handle 0x%x: %s%s, last wait %s 0x%llx\n", (unsigned long long)roles[i],
                         stress[i]->handle, stress[i]->exited ? "done" : "stuck",
                         stress[i]->waiting ? " (parked)" : "", kind ? kind : "none",
                         (unsigned long long)stress[i]->wait_obj.load());
        }
        std::_Exit(1);
    }
    check(g_overlaps.load() == 0, "condvar signal gave a held mutex to a second owner");
    check(__atomic_load_n(&g_mutex, __ATOMIC_SEQ_CST) == 0, "mutex free after the stress");
    for (auto& t : stress) {
        while (!t->exited) host::thread_yield();
        kern::g_handles.close(t->handle);
    }
    std::puts("host kernel thread/lock/TLS checks passed");
}
