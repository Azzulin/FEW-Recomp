// Kernel core: lock, handle table, threads, and the waiting primitives used by SVCs.
#include "host/sampler.h"
#include "kernel.h"

#include "host/platform.h"
#include "host/timing.h"

#include <algorithm>
#include <cstring>
#include <iterator>

#include "sync.h"
#include "debug_flags.h"
#include "perf_stats.h"

Ctx* hw_ctx_new(u64 stack_top);
void hw_ctx_bind(Ctx* c);

namespace kern {

KernelLock g_kernel_lock;
HandleTable g_handles;
ProcessInfo g_process;

// ------------------------------------------------------------------ lock
void KernelLock::lock() {
    u32 self = host::thread_id();
    if (owner_.load(std::memory_order_relaxed) == self) {
        depth_++;
        return;
    }
    m_.lock();
    owner_.store(self, std::memory_order_relaxed);
    depth_ = 1;
}
void KernelLock::unlock() {
    if (--depth_ == 0) {
        owner_.store(0, std::memory_order_relaxed);
        m_.unlock();
    }
}
int KernelLock::release_all() {
    int d = depth_;
    depth_ = 0;
    owner_.store(0, std::memory_order_relaxed);
    m_.unlock();
    return d;
}
void KernelLock::reacquire(int depth) {
    m_.lock();
    owner_.store(host::thread_id(), std::memory_order_relaxed);
    depth_ = depth;
}

// ------------------------------------------------------------------ objects
void Object::notify_waiters() {
    for (Thread* t : waiters) wake_thread(t);
}
void ReadableEvent::signal() {
    KGuard g(g_kernel_lock);
    signaled = true;
    notify_waiters();
}

// ------------------------------------------------------------------ threads
static thread_local Thread* t_current;
static std::atomic<u64> g_next_thread_id{0x50};


static std::mutex g_threads_lock;
static std::vector<std::shared_ptr<Thread>> g_threads;
static u64 g_threads_created = 0;  // under g_threads_lock

Thread* current_thread() { return t_current; }
std::vector<std::shared_ptr<Thread>> all_threads() {
    std::lock_guard<std::mutex> l(g_threads_lock);
    return g_threads;
}

// Releases threads that ended and that nothing else references: their handle was closed (HOS frees a thread's TLS
// and kernel object at that point too) and no all_threads() copy is in use. Both conditions are checked under
// g_threads_lock, the only place a new reference could come from once the handle is gone. FEW creates a short-lived
// thread about every frame; keeping them all exhausted the TLS region (issue #2) and leaked a Ctx, a host thread
// handle and an event per thread.
static void reap_ended_threads() {
    std::vector<std::shared_ptr<Thread>> ended;
    {
        std::lock_guard<std::mutex> l(g_threads_lock);
        auto keep = std::stable_partition(g_threads.begin(), g_threads.end(), [](const std::shared_ptr<Thread>& t) {
            return !t->exited.load() || t.use_count() > 1;
        });
        std::move(keep, g_threads.end(), std::back_inserter(ended));
        g_threads.erase(keep, g_threads.end());
    }
    for (auto& t : ended) {
        // exited is set just before host::thread_exit, so the join waits at most for that thread to finish leaving.
        if (t->host_handle) host::thread_join_release(t->host_handle);
        t->host_handle = nullptr;
        if (t->wake_event) host::event_release(t->wake_event);
        t->wake_event = nullptr;
        if (t->ctx) host::aligned_release(t->ctx);
        t->ctx = nullptr;
        if (t->tls) mem::free_tls_slot(t->tls);
        t->tls = 0;
    }
}

static void thread_main(void* p) {
    Thread* t = (Thread*)p;
    t_current = t;
    Ctx* c = t->ctx;
    hw_ctx_bind(c);
    c->x[0] = t->arg;
    c->x[30] = 0;
    hw_call(c, t->entry);
    // Guest threads end with svcExitThread; returning from the entry is equivalent.
    exit_current_thread();
}

std::shared_ptr<Thread> create_thread(u64 entry, u64 arg, u64 stack_top, s32 priority, s32 core) {
    reap_ended_threads();
    auto t = std::make_shared<Thread>();
    t->entry = entry;
    t->arg = arg;
    t->stack_top = stack_top;
    t->priority = priority;
    t->ideal_core = core < 0 ? 0 : core;
    t->core_mask = 1ull << t->ideal_core;
    t->id = g_next_thread_id++;
    t->tls = mem::alloc_tls_slot();
    t->ctx = hw_ctx_new(stack_top);
    t->ctx->tpidrro_el0 = t->tls;
    t->wake_event = host::event_create();
    // The host stack only holds host frames (recompiled functions keep guest state in Ctx and
    // use the guest stack for guest data), but deep guest call chains still nest host frames.
    t->host_handle = host::thread_create(thread_main, t.get(), 8 << 20);
    if (!t->wake_event || !t->host_handle) hw_fatal("host thread/event creation failed");
    {
        std::lock_guard<std::mutex> l(g_threads_lock);
        g_threads.push_back(t);
        // Every 10000 threads (~3 minutes at one per frame): a growing "kept" count means threads that end but
        // whose handle the game never closes.
        if (++g_threads_created % 10000 == 0)
            hw_log("kernel: %llu guest threads created, %zu kept", (unsigned long long)g_threads_created,
                   g_threads.size());
    }
    return t;
}

void start_thread(Thread* t) {
    if (!t->started.exchange(true) && !host::thread_start(t->host_handle))
        hw_fatal("host thread start failed");
}

void exit_current_thread() {
    Thread* t = current_thread();
    {
        KGuard g(g_kernel_lock);
        t->exited = true;
        t->notify_waiters();
    }
    // Make sure no kernel lock depth leaks out of this thread.
    host::thread_exit();
}

bool park_current_thread(s64 timeout_ns, const char* kind, u64 obj) {
    Thread* t = current_thread();
    t->waiting = true;
    // Kept after waking (only the next park replaces it): a report then shows the last wait of a thread that runs.
    if (t->wait_kind.load(std::memory_order_relaxed) != kind || t->wait_obj.load(std::memory_order_relaxed) != obj) {
        t->wait_obj.store(obj, std::memory_order_relaxed);
        t->wait_kind.store(kind, std::memory_order_relaxed);
        t->wait_since_ms.store(host::ticks_ms(), std::memory_order_relaxed);
    }
    int depth = g_kernel_lock.release_all();
    bool signaled;
    {
        perf::WaitScope ws(perf::kWaitKernel);
        signaled = host::event_wait(t->wake_event, timeout_ns);
    }
    host::timeline("woke");
    g_kernel_lock.reacquire(depth);
    t->waiting = false;
    return signaled;
}

void wake_thread(Thread* t) { host::event_signal(t->wake_event); }

// ------------------------------------------------------------------ guest mutexes (ArbitrateLock)
// The guest mutex word holds the owner's thread handle, with bit 30 set while there are waiters.
constexpr u32 kHasWaiters = 0x40000000;

struct MutexWaiter {
    Thread* thread;
    Handle handle;  // the waiter's own handle (becomes the new owner value)
    bool acquired = false;
};
static std::multimap<u64, MutexWaiter*> g_mutex_waiters;

Result arbitrate_lock(Handle owner, u64 addr, Handle self) {
    KGuard g(g_kernel_lock);
    u32 v = *(volatile u32*)addr;
    if (v != (owner | kHasWaiters)) return ResultSuccess;  // state changed; userland retries
    MutexWaiter w{current_thread(), self};
    auto it = g_mutex_waiters.insert({addr, &w});
    while (!w.acquired) park_current_thread(-1, "mutex", addr);
    (void)it;
    return ResultSuccess;
}

static void release_mutex(u64 addr) {
    auto range = g_mutex_waiters.equal_range(addr);
    if (range.first == range.second) {
        __atomic_store_n((u32*)addr, 0u, __ATOMIC_SEQ_CST);
        return;
    }
    // Hand ownership to the first waiter (highest priority = lowest number).
    auto best = range.first;
    for (auto it = range.first; it != range.second; ++it)
        if (it->second->thread->priority < best->second->thread->priority) best = it;
    MutexWaiter* w = best->second;
    g_mutex_waiters.erase(best);
    bool more = g_mutex_waiters.count(addr) != 0;
    __atomic_store_n((u32*)addr, w->handle | (more ? kHasWaiters : 0u), __ATOMIC_SEQ_CST);
    w->acquired = true;
    wake_thread(w->thread);
}

Result arbitrate_unlock(u64 addr) {
    KGuard g(g_kernel_lock);
    release_mutex(addr);
    return ResultSuccess;
}

// ------------------------------------------------------------------ condition variables
struct CvWaiter {
    Thread* thread;
    u64 mutex_addr;
    Handle handle;
    bool signaled = false;
    MutexWaiter mw{};
};
static std::multimap<u64, CvWaiter*> g_cv_waiters;

// A timeout is a minimum: a wait may always last longer, and a signal still wakes the waiter at once. In battle a
// job worker waits on its condition variable with a sub-10 us timeout ~6600 times a frame (all time out); the
// bookkeeping alone outlasts such a timeout, so each call returned without sleeping and the worker became a host
// busy loop that burned most of a core (and, on a power-limited handheld, the GPU's share of the budget).
// HWDER_MIN_TIMED_WAIT_US raises such timeouts to a real sleep; 0 or unset keeps the exact requested timeout.
static s64 min_timed_wait_ns() {
    static const s64 ns = std::max(0, debug::value(debug::MinTimedWaitUs, 0)) * 1000ll;
    return ns;
}

Result wait_process_wide_key(u64 mutex_addr, u64 key, Handle self, s64 timeout_ns) {
    KGuard g(g_kernel_lock);
    release_mutex(mutex_addr);
    CvWaiter w{current_thread(), mutex_addr, self};
    auto it = g_cv_waiters.insert({key, &w});
    __atomic_store_n((u32*)key, 1u, __ATOMIC_SEQ_CST);
    if (timeout_ns == 0) {
        g_cv_waiters.erase(it);
        return ResultTimedOut;
    }
    if (timeout_ns > 0 && timeout_ns < min_timed_wait_ns()) timeout_ns = min_timed_wait_ns();
    const u64 start = host::monotonic_ns();
    for (;;) {
        if (w.mw.acquired) return ResultSuccess;
        s64 left = -1;
        if (timeout_ns > 0) {
            s64 elapsed = static_cast<s64>(host::monotonic_ns() - start);
            left = timeout_ns - elapsed;
            if (left <= 0) break;
        }
        host::timeline("cv wait", key);
        park_current_thread(left, "condvar", key);
    }
    // Timed out: if still waiting on the condvar, leave it; if already queued on the mutex, leave that.
    if (!w.signaled) {
        for (auto i = g_cv_waiters.begin(); i != g_cv_waiters.end(); ++i)
            if (i->second == &w) { g_cv_waiters.erase(i); break; }
    } else if (!w.mw.acquired) {
        for (auto i = g_mutex_waiters.begin(); i != g_mutex_waiters.end(); ++i)
            if (i->second == &w.mw) { g_mutex_waiters.erase(i); break; }
    }
    return w.mw.acquired ? ResultSuccess : ResultTimedOut;
}

void signal_process_wide_key(u64 key, s32 count) {
    KGuard g(g_kernel_lock);
    s32 n = 0;
    while (count <= 0 || n < count) {
        auto range = g_cv_waiters.equal_range(key);
        if (range.first == range.second) break;
        auto best = range.first;
        for (auto it = range.first; it != range.second; ++it)
            if (it->second->thread->priority < best->second->thread->priority) best = it;
        CvWaiter* w = best->second;
        g_cv_waiters.erase(best);
        w->signaled = true;
        // Try to acquire the mutex on the waiter's behalf, in one atomic step as HOS does (UpdateLockAtomic): free
        // -> the waiter's handle, held -> set the waiters bit. Guest lock/unlock is a CAS outside the kernel lock,
        // so a load followed by a separate store or OR raced with it: an unlock in between left 0x40000000 (waiters,
        // no owner), which nobody would ever release, and every later locker slept forever (host_kernel_test's
        // stress hits it within seconds; with the handle fix of issues #2/#4 it was the remaining deadlock).
        u32 v = __atomic_load_n((u32*)w->mutex_addr, __ATOMIC_SEQ_CST);
        while (!__atomic_compare_exchange_n((u32*)w->mutex_addr, &v, v == 0 ? w->handle : v | kHasWaiters, false,
                                            __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST)) {
        }
        if (v == 0) {
            w->mw.acquired = true;
            wake_thread(w->thread);
        } else {
            w->mw.thread = w->thread;
            w->mw.handle = w->handle;
            g_mutex_waiters.insert({w->mutex_addr, &w->mw});
        }
        n++;
    }
    if (g_cv_waiters.count(key) == 0) __atomic_store_n((u32*)key, 0u, __ATOMIC_SEQ_CST);
}

// ------------------------------------------------------------------ address arbiter
struct AddrWaiter {
    Thread* thread;
    bool signaled = false;
};
static std::multimap<u64, AddrWaiter*> g_addr_waiters;

Result wait_for_address(u64 addr, u32 type, s32 value, s64 timeout_ns) {
    KGuard g(g_kernel_lock);
    s32 cur = __atomic_load_n((s32*)addr, __ATOMIC_SEQ_CST);
    switch (type) {
    case 0:  // WaitIfLessThan
        if (cur >= value) return MakeResult(1, 125);
        break;
    case 1:  // DecrementAndWaitIfLessThan
        if (cur >= value) return MakeResult(1, 125);
        __atomic_store_n((s32*)addr, cur - 1, __ATOMIC_SEQ_CST);
        break;
    case 2:  // WaitIfEqual
        if (cur != value) return MakeResult(1, 125);
        break;
    default:
        return ResultInvalidEnumValue;
    }
    if (timeout_ns == 0) return ResultTimedOut;
    AddrWaiter w{current_thread()};
    auto it = g_addr_waiters.insert({addr, &w});
    while (!w.signaled) {
        host::timeline("addr wait", addr);
        if (!park_current_thread(timeout_ns, "address", addr) && timeout_ns >= 0 && !w.signaled) {
            g_addr_waiters.erase(it);
            return ResultTimedOut;
        }
    }
    return ResultSuccess;
}

Result signal_to_address(u64 addr, u32 type, s32 value, s32 count) {
    KGuard g(g_kernel_lock);
    auto wake_n = [&](s32 n) {
        s32 woken = 0;
        while ((n <= 0 || woken < n)) {
            auto it = g_addr_waiters.find(addr);
            if (it == g_addr_waiters.end()) break;
            it->second->signaled = true;
            wake_thread(it->second->thread);
            g_addr_waiters.erase(it);
            woken++;
        }
    };
    s32 cur = __atomic_load_n((s32*)addr, __ATOMIC_SEQ_CST);
    switch (type) {
    case 0:  // Signal
        break;
    case 1:  // SignalAndIncrementIfEqual
        if (cur != value) return MakeResult(1, 125);
        __atomic_store_n((s32*)addr, cur + 1, __ATOMIC_SEQ_CST);
        break;
    case 2: {  // SignalAndModifyByWaitingCountIfEqual
        if (cur != value) return MakeResult(1, 125);
        s32 waiting = (s32)g_addr_waiters.count(addr);
        s32 nv;
        if (count <= 0) nv = waiting > 0 ? value - 2 : value + 1;
        else if (waiting > 0) nv = waiting <= count ? value + 1 : value - 1;
        else nv = value + 1;
        __atomic_store_n((s32*)addr, nv, __ATOMIC_SEQ_CST);
        break;
    }
    default:
        return ResultInvalidEnumValue;
    }
    wake_n(count);
    return ResultSuccess;
}

// ------------------------------------------------------------------ shared memory
std::shared_ptr<SharedMemory> create_shared_memory(u64 size) {
    auto s = std::make_shared<SharedMemory>();
    s->size = (size + 0xFFF) & ~0xFFFull;
    s->backing = static_cast<u8*>(host::memory_reserve(nullptr, s->size));
    if (!s->backing || !host::memory_commit(s->backing, s->size))
        hw_fatal("shared memory allocation failed");
    return s;
}
Result map_shared_memory(SharedMemory* s, u64 addr, u64 size, u32 perm) {
    KGuard g(g_kernel_lock);
    mem::map(addr, s->size, mem::Shared, perm);
    memcpy((void*)addr, s->backing, s->size);
    s->mapped_at = addr;
    return ResultSuccess;
}
void unmap_shared_memory(SharedMemory* s) {
    KGuard g(g_kernel_lock);
    if (!s->mapped_at) return;
    memcpy(s->backing, (void*)s->mapped_at, s->size);
    mem::unmap(s->mapped_at, s->size);
    s->mapped_at = 0;
}

// ------------------------------------------------------------------ WaitSynchronization
static Result wait_synchronization_impl(const Handle* handles, s32 count, s64 timeout_ns, s32* out_index) {
    KGuard g(g_kernel_lock);
    std::vector<ObjectPtr> objs;
    for (s32 i = 0; i < count; i++) {
        ObjectPtr o = g_handles.get(handles[i]);
        if (!o) return ResultInvalidHandle;
        objs.push_back(o);
    }
    Thread* self = current_thread();
    const u64 start = host::monotonic_ns();
    for (;;) {
        for (s32 i = 0; i < count; i++) {
            if (objs[i]->is_signaled()) {
                *out_index = i;
                return ResultSuccess;
            }
        }
        if (self->cancel_requested) {
            self->cancel_requested = false;
            return ResultCancelled;
        }
        s64 left = -1;
        if (timeout_ns >= 0) {
            s64 elapsed = static_cast<s64>(host::monotonic_ns() - start);
            left = timeout_ns - elapsed;
            if (left <= 0) return ResultTimedOut;
        }
        for (auto& o : objs) o->waiters.push_back(self);
        host::timeline("sync wait", (unsigned long long)count, handles[0]);
        // The first object's type and handle; the count of handles in the upper half. No handle: a plain timed wait.
        park_current_thread(left, count ? objs[0]->type_name() : "WaitSynchronization(no handles)",
                            count ? ((u64)count << 32) | handles[0] : 0);
        for (auto& o : objs) {
            auto& w = o->waiters;
            w.erase(std::remove(w.begin(), w.end(), self), w.end());
        }
    }
}

// Wrapper logging waits that block a guest thread for a long time (stall diagnostics).
Result wait_synchronization(const Handle* handles, s32 count, s64 timeout_ns, s32* out_index) {
    const u64 start = host::monotonic_ns();
    Result r = wait_synchronization_impl(handles, count, timeout_ns, out_index);
    double ms = (host::monotonic_ns() - start) / 1000000.0;
    static const bool trace = debug::flag(debug::WaitTrace);
    if (trace && ms > 150.0) {
        ObjectPtr o = g_handles.get(handles[0]);
        hw_log("kernel: wait on %d handle(s) [0x%x %s %p%s] took %.0f ms (timeout %lld ms, result 0x%x, index %d)", count,
               handles[0], o ? o->type_name() : "?", (void*)o.get(), count > 1 ? ", ..." : "", ms,
               (long long)(timeout_ns < 0 ? -1 : timeout_ns / 1000000), r, *out_index);
    }
    return r;
}

}  // namespace kern
