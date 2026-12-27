/* SPDX-License-Identifier: MIT
 * Virtual time for private comparisons. Called on the guest's own thread
 * when a message pump has drained real messages. No live input or sleep. */
#include <mmsystem.h>

static int replaying;
static DWORD virtual_ms;
static DWORD step_ms;
static DWORD next_input;
static unsigned long frame;
static DWORD seed_offset;
static FILE *plan;
static int in_step;
static unsigned sim_timers;
static unsigned ui_timers;
static unsigned audio_ticks;

static BOOL chaos;

DWORD game_clock(void) {
    return replaying ? 60000 + virtual_ms : GetTickCount();
}

static DWORD WINAPI clock_now(void) { return game_clock(); }
static void WINAPI utc_now(SYSTEMTIME *out) {
    /* 2000-01-01 UTC. Keep the original CRT srand(time(NULL)) path. */
    ULARGE_INTEGER t;
    FILETIME ft;
    t.QuadPart = 125911584000000000ULL + (ULONGLONG)seed_offset*10000000ULL
                 + (ULONGLONG)virtual_ms*10000;
    ft.dwLowDateTime = t.LowPart;
    ft.dwHighDateTime = t.HighPart;
    FileTimeToSystemTime(&ft,out);
}
static DWORD WINAPI utc_zone(TIME_ZONE_INFORMATION *zone) {
    ZeroMemory(zone,sizeof *zone);
    return TIME_ZONE_ID_UNKNOWN;
}
static void WINAPI no_delay(DWORD ms) { (void)ms; }
static UINT WINAPI double_click_interval(void) { return 500; }

/* The disc revisions use window messages for game and UI timers, and
 * periodic multimedia callbacks for silent buffer maintenance. */
struct alarm {
    HWND hwnd;
    UINT id, interval;
    DWORD due;
    LPTIMECALLBACK cb;
    DWORD_PTR arg;
};
static struct alarm timers[48];
static UINT mm_serial;

static struct alarm *timer_by_id(HWND h,UINT id) {
    for (unsigned i=0; i<_countof(timers); ++i)
        if (timers[i].id==id && timers[i].hwnd==h) return &timers[i];
    return NULL;
}
static UINT arm(HWND h,UINT id,UINT interval,LPTIMECALLBACK cb,DWORD_PTR arg) {
    struct alarm *a = timer_by_id(h,id);
    if (!a) a = timer_by_id(NULL,0);
    if (!a || !interval || !id) stop(31);
    a->hwnd=h; a->id=id; a->interval=interval;
    a->due=virtual_ms+interval; a->cb=cb; a->arg=arg;
    return id;
}
static UINT_PTR WINAPI set_alarm(HWND h,UINT_PTR id,UINT period,TIMERPROC cb) {
    if (!h || cb) stop(32);
    return arm(h,id,max(USER_TIMER_MINIMUM,period),NULL,0);
}
static BOOL WINAPI cancel_alarm(HWND h,UINT_PTR id) {
    struct alarm *a=timer_by_id(h,id);
    if (!a) return FALSE;
    ZeroMemory(a,sizeof *a);
    return TRUE;
}
static MMRESULT WINAPI mm_arm(UINT period,UINT resolution,LPTIMECALLBACK cb,DWORD_PTR arg,UINT flags) {
    if (flags!=TIME_PERIODIC || !cb) stop(33);
    return arm(NULL,++mm_serial,period,cb,arg);
}
static MMRESULT WINAPI mm_cancel(UINT id) {
    return cancel_alarm(NULL,id) ? TIMERR_NOERROR : TIMERR_NOCANDO;
}
static void fire_alarms(void) {
    for (int i=0; i<_countof(timers); ++i) {
        struct alarm *a=timers+i;
        if (!a->id || a->due>virtual_ms) continue;
        do { a->due+=a->interval; } while (a->due<=virtual_ms);
        if (a->cb) {
            ++audio_ticks;
            a->cb(a->id,0,a->arg,0,0);
        } else {
            if (a->id==5) ++ui_timers;
            if (a->id==6) ++sim_timers;
            if (!PostMessageA(a->hwnd,WM_TIMER,a->id,0)) stop(34);
        }
    }
}

#include "observe.h"

static int next_action(void);
static void finish_replay(void) {
    BCryptCloseAlgorithmProvider(screen_hash,0);
    if (fclose(timeline)) replay_error(47,"timeline close failed");
    fprintf(stderr,"[replay] ms=%lu polls=%lu ui=%u sim=%u audio=%u samples=%u records=%u seed=%lu\n",
            virtual_ms,frame,ui_timers,sim_timers,audio_ticks,samples,records,seed_offset);
}
static BOOL WINAPI replay_peek(MSG *msg,HWND h,UINT lo,UINT hi,UINT mode) {
    BOOL got=PeekMessageA(msg,h,lo,hi,mode);
    if (!got && !h && !lo && !hi && (mode & PM_REMOVE) && window && !in_step) {
        in_step=1;
        if (frame) virtual_ms+=step_ms;
        if (virtual_ms>120000) stop(35);
        ++frame;
        observe(NULL);
        while (virtual_ms>=next_input) next_input=virtual_ms+next_action();
        fire_alarms();
        in_step=0;
        got=PeekMessageA(msg,h,lo,hi,mode);
    }
    if (got) msg->time=game_clock();
    return got;
}
static void replay_hooks(void) {
    chaos = !strcmp(GAME_ID,"chaos-island");
    step_ms=chaos ? 66 : 5;
    char path[MAX_PATH];
    int len=snprintf(path,sizeof path,"%stimeline.jsonl",captures);
    if (len<0 || len>=sizeof path || !(timeline=fopen(path,"wx")))
        replay_error(47,"cannot create timeline");
    if (BCryptOpenAlgorithmProvider(&screen_hash,BCRYPT_SHA256_ALGORITHM,NULL,0))
        replay_error(48,"cannot initialize primary surface hashing");
    native32_redirect("GetTickCount",clock_now);
    native32_redirect("timeGetTime",clock_now);
    native32_redirect("GetLocalTime",utc_now);
    native32_redirect("GetSystemTime",utc_now);
    native32_redirect("GetTimeZoneInformation",utc_zone);
    native32_redirect("GetDoubleClickTime",double_click_interval);
    native32_redirect("Sleep",no_delay);
    native32_redirect("SetTimer",set_alarm);
    native32_redirect("KillTimer",cancel_alarm);
    native32_redirect("timeSetEvent",mm_arm);
    native32_redirect("timeKillEvent",mm_cancel);
    native32_redirect("PeekMessageA",replay_peek);
}
