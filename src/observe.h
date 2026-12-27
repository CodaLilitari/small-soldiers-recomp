/* SPDX-License-Identifier: MIT
 * Read-only probes for the two version-locked first missions. Only called
 * between updates, on the guest thread. Never serialize a native pointer.
 */
#include <stdarg.h>
#include "watch_profile.h"

int draw_fingerprint(BCRYPT_ALG_HANDLE,char hex[65]);
static BCRYPT_ALG_HANDLE screen_hash;
static FILE *timeline;
static char current_state[65536], last_state[65536];
static size_t used;
static unsigned samples, records;
static int observing;

static void replay_error(int code,const char *what) {
    fprintf(stderr,"[replay] %s at %lu ms\n",what,virtual_ms);
    stop(code);
}

static void append(const char *format,...) {
    va_list args;
    va_start(args,format);
    size_t space=sizeof current_state-used;
    int n=vsnprintf(current_state+used,space,format,args);
    va_end(args);
    if (n<0 || (size_t)n>=space) replay_error(41,"oversized state");
    used+=n;
}

/* All pointers originate from the verified image or its own typed lists.
 * Reject missing objects, unreadable ranges and unexpected layout changes. */
typedef const BYTE *Object;
static Object object(DWORD p,size_t size) {
    MEMORY_BASIC_INFORMATION m;
    if (!p || !VirtualQuery((const void*)p,&m,sizeof m) || m.State!=MEM_COMMIT ||
        (m.Protect & (PAGE_NOACCESS|PAGE_GUARD)) || size>m.RegionSize-(p-(DWORD)m.BaseAddress))
        replay_error(42,"invalid state reference");
    return (Object)p;
}
static DWORD field(Object p,size_t offset) {
    DWORD result;
    memcpy(&result,p+offset,sizeof result);
    return result;
}
static unsigned short small_field(Object p,size_t offset) {
    unsigned short result;
    memcpy(&result,p+offset,sizeof result);
    return result;
}
static void checked_type(Object p,DWORD expected) {
    if (field(p,0)!=expected) replay_error(43,"unrecognized mission layout");
}

static void route(DWORD node) {
    /* The first two integers are map coordinates. +8 links to the next
     * waypoint. The cursor advances as a unit consumes its path. */
    append("[");
    for (int i=0;node;++i) {
        if (i==128) replay_error(44,"unexpected route length");
        Object p=object(node,12);
        append("%s[%ld,%ld]",i ? "," : "",(LONG)field(p,0),(LONG)field(p,4));
        node=field(p,8);
    }
    append("]");
}

static void units(Object level,DWORD width,DWORD height) {
    DWORD who=field(level,0x10);
    Object rows=object(field(level,chaos ? 0x2c : 0x34),4*width);
    int count=0;
    append(",\"units\":[");
    for (int i=0;who;++i) {
        if (i==256) replay_error(45,"unexpected actor list length");
        DWORD here=who;
        Object link=object(here,0x18);
        who=field(link,chaos ? 0x0c : 0x14);
        Object vt=object(field(link,0),0x58);
        /* Ignore non-unit objects such as pickups and projectiles. */
        if (field(vt,chaos ? 0x54 : 0x50)!=UNIT_METHOD) continue;
        Object u=object(here,0x8c);
        DWORD id=field(u,chaos ? 0x28 : 4);
        size_t xy=chaos ? 0x14 : 0x24;
        size_t goal=chaos ? 0x78 : 0x74;
        DWORD x=field(u,xy),y=field(u,xy+4);
        int occupied=0;
        if (x<width && y<height) {
            Object col=object(field(rows,4*x),12*height);
            occupied=field(col,12*y+8)==here;
        }
        append("%s{\"id\":%lu,\"type\":%u,\"tile\":[%ld,%ld],\"offset\":[%ld,%ld],"
               "\"on_grid\":%d,\"selected\":%lu,\"hp\":%ld,\"max_hp\":%lu,\"goal\":[%ld,%ld],\"path\":",
               count++ ? "," : "",id,(unsigned)u[chaos ? 0x88 : 0x84],(LONG)x,(LONG)y,
               (LONG)field(u,xy+8),(LONG)field(u,xy+12),occupied,field(u,chaos ? 0x30 : 0x3c)&1,
               (LONG)field(u,chaos ? 0x48 : 0x20),
               chaos ? (DWORD)small_field(u,0x44) : field(u,0x1c),
               (LONG)field(u,goal),(LONG)field(u,goal+4));
        route(field(u,chaos ? 0x84 : 0x80));
        append("}");
    }
    append("]");
}

static void mission_state(void) {
    Object level=object(field(object(WORLD_SLOT,4),0),chaos ? 0x1f0 : 0x274);
    checked_type(level,WORLD_VT);
    Object screen=object(field(object(WORLD_SLOT-4,4),0),4);
    checked_type(screen,LEVEL_VT);
    Object goals=object(field(level,0x20),chaos ? 0x4c : 0x18);
    checked_type(goals,MISSION_VT);
    DWORD width=field(level,chaos ? 0x24 : 0x2c);
    DWORD height=field(level,chaos ? 0x28 : 0x30);
    if (width!=28 || height!=28) replay_error(46,"expected first mission map");
    Object selection=object(field(level,8),0x14);
    append(",\"map\":[%lu,%lu],\"selection_count\":%lu",width,height,field(selection,0x10));
    if (chaos) {
        unsigned eggs=0;
        for (int j=0;j<8;j++) eggs+=level[0x1e8+j];
        append(",\"mission\":{\"supplies\":%lu,\"eggs\":%u,\"base_camp\":%u,"
               "\"tents\":%lu,\"team\":%lu,\"status\":%u}",
               field(level,0x1e0),eggs,level[0x1d5],field(goals,0x48),field(goals,0x10),goals[0x0c]);
    } else {
        append(",\"mission\":{\"team\":%lu,\"limit\":%lu,\"status\":%u}",
               field(level,0x25c),field(level,0x264),goals[0x14]);
    }
    units(level,width,height);
}

/* Keep each checkpoint and every transition. Omit identical intermediate
 * polls. Timing remains part of the comparison, including RNG-only changes. */
static void observe(const char *key) {
    if (key && !strcmp(key,"scene")) observing=1;
    if (!key && !observing) return;
    ++samples;
    used=0;
    append("\"rng\":%lu",field(object(RANDOM_SLOT,4),0));
    char screen[65];
    if (!draw_fingerprint(screen_hash,screen)) replay_error(48,"primary surface unavailable");
    append(",\"bmp_sha256\":\"%s\"",screen);
    if (observing) mission_state();
    if (!key && !strcmp(last_state,current_state)) return;
    memcpy(last_state,current_state,used+1);
    ++records;
    if (fprintf(timeline,"{\"ms\":%lu,\"poll\":%lu,\"tag\":\"%s\",%s}\n",
                virtual_ms,frame,key ? key : "",current_state)<0)
        replay_error(47,"timeline write failed");
    if (key && fflush(timeline)) replay_error(47,"timeline flush failed");
}
