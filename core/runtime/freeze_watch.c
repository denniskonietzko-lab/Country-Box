// Country-Box: freeze watchdog, the part that is the same on every platform. prof_start (prof_linux.c, prof_win.c) calls
// freeze_watch_start. A thread wakes once a second; when the present counter has not moved for CB_WATCHDOG_S seconds
// (default 10; CB_WATCHDOG=0 turns it off) it logs, once per stall, "wd:" lines: the fences (done / newest submitted), the GPU
// state vk_sync_stall_report gives (breadcrumbs, the present path, the oldest unfinished submission's ops) and, for every other
// thread of the process, what the platform can say about it (freeze_watch_threads: prof_linux.c reads /proc, prof_win.c the
// thread list of the process).
// A GPU that has stopped has work it was given and has not finished (7 or 11 submissions in every freeze seen). With nothing
// pending the game is just not presenting (a minimized or hidden window): one line, no dump; CB_WATCHDOG_IDLE=1 dumps anyway.
// CB_WATCHDOG=2 asks the platform for call chains too (Linux only, see prof_linux.c). CB_WATCHDOG_EXIT=1 ends the process with
// status 99 after the dump (a test loop).
// The start also logs the MP4_* and CB_* settings the process was started with ("env:" lines), so a test says in its log what ran.
// Values that are paths (the launcher sets some to the user's home) are left out: logs are posted in issues.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifndef _WIN32
#include <unistd.h>
#endif

#include "gfx.h"
#include "host.h"
#include "platform/platform.h"

uint64_t vk_sync_fence_done(void);   // vk_sync.c (vk.h needs the Vulkan headers)
uint64_t vk_sync_issued(void);
void vk_sync_stall_report(void);

#ifdef _WIN32
#define WD_ENVIRON _environ
#else
extern char **environ;
#define WD_ENVIRON environ
#endif

static void wd_dump(uint64_t frames, int secs, int bt) {
    rt_log("wd: no present for %d s (frame %llu): fences done %llu, newest submitted %llu", secs, (unsigned long long)frames,
           (unsigned long long)vk_sync_fence_done(), (unsigned long long)vk_sync_issued());
    vk_sync_stall_report();
    freeze_watch_threads(bt);
}

static void wd_main(void *arg) {
    (void)arg;
    const char *s = getenv("CB_WATCHDOG_S");
    int limit = s && atoi(s) > 0 ? atoi(s) : 10;
    const char *m = getenv("CB_WATCHDOG");
    int bt = m && !strcmp(m, "2");
    const char *x = getenv("CB_WATCHDOG_EXIT");
    int quit = x && !strcmp(x, "1");
    freeze_watch_thread_init(bt);
    uint64_t last = 0;
    int idle = 0, dumped = 0;
    for (;;) {
        plat_sleep_lax_ns(1000000000ull);
        uint64_t f = gfx_stats().frames;
        if (f != last || f == 0) {
            last = f;
            idle = dumped = 0;
            continue;
        }
        if (++idle >= limit && !dumped) {
            dumped = 1;
            const char *w = getenv("CB_WATCHDOG_IDLE");
            if (vk_sync_issued() == vk_sync_fence_done() && !(w && !strcmp(w, "1"))) {
                rt_log("wd: no present for %d s (frame %llu) and the GPU has nothing pending (window minimized or hidden?): no dump",
                       idle, (unsigned long long)f);
                continue;
            }
            wd_dump(f, idle, bt);
            if (quit) _exit(99);
        }
    }
}

// A value that looks like a path (/home/u, C:\Users\u, a UNC share) is left out of the log: it would name the user.
static int wd_pathlike(const char *v) { return v[0] == '/' || v[0] == '\\' || (v[0] && v[1] == ':'); }

void freeze_watch_start(void) {
    for (char **e = WD_ENVIRON; e && *e; e++) {
        if (strncmp(*e, "MP4_", 4) && strncmp(*e, "CB_", 3)) continue;
        const char *eq = strchr(*e, '=');
        if (eq && !wd_pathlike(eq + 1)) rt_log("env: %s", *e);
    }
    const char *m = getenv("CB_WATCHDOG");
    if (m && !strcmp(m, "0")) return;
    PlatThread *t = plat_thread_new(wd_main, NULL, "wd");
    if (t) plat_thread_detach(t);
}
