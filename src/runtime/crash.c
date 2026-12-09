/*
 * CPU exception handler. The kernel enters it at our NSO's entry point (the
 * process entry point) for any thread that faults, so it also catches game
 * threads. It runs on libnx's single exception stack and must not use libnx
 * thread state: built with -mgeneral-regs-only, logs through the lock-free
 * ring only, then ends the faulting thread so the stack is free again.
 */

#include <switch/types.h>
#include <switch/arm/thread_context.h>
#include <switch/kernel/svc.h>
#include <switch/result.h>

#include "o2n/commit.h"
#include "o2n/gate.h"
#include "o2n/giveback.h"
#include "o2n/log.h"
#include "o2n/pack.h"
#include "o2n/util.h"

alignas(16) u8 __nx_exception_stack[0x8000];
u64 __nx_exception_stack_size = sizeof(__nx_exception_stack);

uint64_t g_o2n_launcher_tid;
static uint32_t g_crash_count;

bool o2n_gate_readable(uint64_t addr, uint64_t size);

/* Called when the launcher's own main thread faults: write what we have. */
__attribute__((weak)) void o2n_on_launcher_crash(void)
{
}

static const char *ec_name(uint32_t ec)
{
    switch (ec) {
    case 0x00:
        return "undefined instruction";
    case 0x0E:
        return "illegal execution state";
    case 0x15:
        return "svc";
    case 0x18:
        return "system register trap";
    case 0x20:
    case 0x21:
        return "instruction abort";
    case 0x22:
        return "pc alignment";
    case 0x24:
    case 0x25:
        return "data abort";
    case 0x26:
        return "sp alignment";
    case 0x2F:
        return "serror";
    case 0x3C:
        return "brk";
    default:
        return "other";
    }
}

void __libnx_exception_handler(ThreadExceptionDump *ctx)
{
    uint32_t n = __atomic_fetch_add(&g_crash_count, 1, __ATOMIC_ACQ_REL);
    u64 tid = 0;
    svcGetThreadId(&tid, CUR_THREAD_HANDLE);

    char pc[48], lr[48];
    o2n_gate_describe(ctx->pc.x, pc, sizeof(pc));
    o2n_gate_describe(ctx->lr.x, lr, sizeof(lr));
    uint32_t ec = ctx->esr >> 26;
    O2N_ERR("crash #%u on thread %lu: %s (desc 0x%x, esr 0x%x) at %s, lr %s, far 0x%lx", n,
            (unsigned long)tid, ec_name(ec), ctx->error_desc, ctx->esr, pc, lr,
            (unsigned long)ctx->far.x);
    /* A fault in the lazy heap that the exception entry passed on. */
    bool out_of_memory = false;
    if (ec == 0x24 && (ctx->esr & 0x3c) == 0x04 && o2n_commit_inside(&g_o2n_commit, ctx->far.x)) {
        if (g_o2n_commit.fail_count) {
            out_of_memory = true;
            O2N_ERR("lazy memory: no memory for the chunk at 0x%lx (map result 0x%x) with %lu "
                    "MiB mapped: the game ran out of memory here",
                    (unsigned long)g_o2n_commit.fail_addr, g_o2n_commit.fail_rc,
                    (unsigned long)(o2n_commit_bytes(&g_o2n_commit) >> 20));
        } else if (g_o2n_commit.gave_up) {
            O2N_ERR("lazy memory: the chunk is marked mapped but the access kept faulting");
        }
    }
    if (__atomic_load_n(&g_o2n_gate_phys.maps, __ATOMIC_RELAXED)) {
        O2N_ERR("game memory: %lu MiB mapped by the game itself (%lu MiB of it given back by the "
                "runtime; peak %lu MiB), %lu failed map(s)%s",
                (unsigned long)(__atomic_load_n(&g_o2n_gate_phys.mapped, __ATOMIC_RELAXED) >> 20),
                (unsigned long)(__atomic_load_n(&g_o2n_gb.out, __ATOMIC_RELAXED) >> 20),
                (unsigned long)(__atomic_load_n(&g_o2n_gate_phys.peak, __ATOMIC_RELAXED) >> 20),
                (unsigned long)__atomic_load_n(&g_o2n_gate_phys.failed, __ATOMIC_RELAXED),
                __atomic_load_n(&g_o2n_gate_phys.pending, __ATOMIC_RELAXED)
                    ? ", the last one too: no map has succeeded since"
                    : "");
    }

    if (n == 0) {
        for (int r = 0; r < 28; r += 4) {
            O2N_ERR("  x%-2d %016lx %016lx %016lx %016lx", r, (unsigned long)ctx->cpu_gprs[r].x,
                    (unsigned long)ctx->cpu_gprs[r + 1].x, (unsigned long)ctx->cpu_gprs[r + 2].x,
                    (unsigned long)ctx->cpu_gprs[r + 3].x);
        }
        O2N_ERR("  x28 %016lx fp %016lx lr %016lx sp %016lx pstate %x",
                (unsigned long)ctx->cpu_gprs[28].x, (unsigned long)ctx->fp.x,
                (unsigned long)ctx->lr.x, (unsigned long)ctx->sp.x, ctx->pstate);
        uint64_t p = ctx->pc.x & ~3ULL;
        if (o2n_gate_readable(p - 8, 20)) {
            const uint32_t *w = (const uint32_t *)(uintptr_t)(p - 8);
            O2N_ERR("  code at pc-8: %08x %08x [%08x] %08x %08x", w[0], w[1], w[2], w[3], w[4]);
        }
        /* Frame-pointer backtrace. */
        uint64_t fp = ctx->fp.x;
        for (int depth = 0; depth < 24 && fp && !(fp & 0xF); depth++) {
            if (!o2n_gate_readable(fp, 16)) {
                break;
            }
            const uint64_t *frame = (const uint64_t *)(uintptr_t)fp;
            char where[48];
            o2n_gate_describe(frame[1], where, sizeof(where));
            O2N_ERR("  #%-2d %s", depth, where);
            if (frame[0] <= fp) {
                break;
            }
            fp = frame[0];
        }
        /* What the registers point at: the first two words (an object's vtable pointer, for
           one), and for x0 (this, at a virtual call) the first 16 words of what its first word
           points at. */
        for (int r = 0; r < 29; r++) {
            uint64_t v = ctx->cpu_gprs[r].x;
            if (v < 0x10000 || (v & 7) || !o2n_gate_readable(v, 16)) {
                continue;
            }
            const uint64_t *q = (const uint64_t *)(uintptr_t)v;
            char a[48], b[48];
            o2n_gate_describe(q[0], a, sizeof(a));
            o2n_gate_describe(q[1], b, sizeof(b));
            O2N_ERR("  [x%d] %s %s", r, a, b);
        }
        uint64_t vt = 0;
        if (!(ctx->cpu_gprs[0].x & 7) && o2n_gate_readable(ctx->cpu_gprs[0].x, 8)) {
            vt = *(const uint64_t *)(uintptr_t)ctx->cpu_gprs[0].x;
        }
        if (vt && !(vt & 7) && o2n_gate_readable(vt, 128)) {
            const uint64_t *s = (const uint64_t *)(uintptr_t)vt;
            for (int k = 0; k < 16; k += 4) {
                char w0[48], w1[48], w2[48], w3[48];
                o2n_gate_describe(s[k], w0, sizeof(w0));
                o2n_gate_describe(s[k + 1], w1, sizeof(w1));
                o2n_gate_describe(s[k + 2], w2, sizeof(w2));
                o2n_gate_describe(s[k + 3], w3, sizeof(w3));
                O2N_ERR("  [[x0]+0x%02x] %s %s %s %s", k * 8, w0, w1, w2, w3);
            }
        }
        /* What memory packing did to the chunks the registers point into
           (stale data after a restore, EVT60b): one note per chunk. */
        static const char *const k_rn[29] = {
            "x0",  "x1",  "x2",  "x3",  "x4",  "x5",  "x6",  "x7",  "x8",  "x9",
            "x10", "x11", "x12", "x13", "x14", "x15", "x16", "x17", "x18", "x19",
            "x20", "x21", "x22", "x23", "x24", "x25", "x26", "x27", "x28"};
        uint64_t noted[30];
        uint32_t nn = 0;
        for (int r = 0; r < 30; r++) {
            uint64_t v = r < 29 ? ctx->cpu_gprs[r].x : ctx->far.x;
            uint64_t ch = v & ~0xffffull;
            bool dup = false;
            for (uint32_t i = 0; i < nn && !dup; i++) {
                dup = noted[i] == ch;
            }
            if (dup || v < 0x10000) {
                continue;
            }
            noted[nn++] = ch;
            o2n_pack_crash_note(r < 29 ? k_rn[r] : "far", v);
        }
    }

    if (tid == g_o2n_launcher_tid) {
        o2n_on_launcher_crash();
        svcBreak(BreakReason_Panic, 0, 0);
    }
    o2n_gate_stop(out_of_memory ? O2N_STOP_MEMORY : O2N_STOP_CRASH, ctx->error_desc, ctx->pc.x,
                  ctx->far.x, ctx->pc.x);
    svcExitThread();
}
