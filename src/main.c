/* SPDX-License-Identifier: MIT
 * Windows x86 comparison host. Use --retail for original x86.
 * The startup observation ends at the entrance to WinMain, before its body.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "native32.h"
#include "recomp_trace.h"

#ifndef RECOMP_TRACE
#error The startup boundary requires the PCRecomp function entry tracer
#endif

static void video_unavailable(void);
#include "profile.h"

#define VA(p) ((uint32_t)(uintptr_t)(p))

recomp_func_t recomp_lookup_manual(uint32_t va) {
    (void)va;
    return NULL;
}

static void stop(int result) {
    recomp_trace_flush();
    fflush(NULL);
    ExitProcess(result);
}

static void video_unavailable(void) {
    fputs("Unexpected Smacker call before WinMain\n", stderr);
    stop(11);
}

static int check_dispatch(void) {
    if (recomp_dispatch_count != NUM_ENTRIES) return 0;
    uint32_t prev = 0;
    for (uint32_t i = 0; i < recomp_dispatch_count; ++i) {
        const recomp_dispatch_entry_t *e = &recomp_dispatch_table[i];
        if (e->address <= prev || !e->func || recomp_lookup(e->address) != e->func) return 0;
        prev = e->address;
    }
    return recomp_lookup(GAME_ENTRY) && recomp_lookup(GAME_WINMAIN);
}

/* A small synthetic object and a 4 x 4 table. The profiles differ in field
 * offsets. Do not give the guest any pointer from the original installation. */
static int probe(void) {
    uint32_t object[64], stack[1024], rows[4];
    unsigned char cells[4][4][12] = {0};
    for (unsigned r = 0; r < 4; ++r) {
        rows[r] = VA(cells[r]);
        for (unsigned c = 0; c < 4; ++c)
            cells[r][c][GAME_FLAG] = (unsigned char)(r * 7 + c * 3 + 1);
    }
    printf("[");
    for (unsigned n = 0; n < 3; ++n) {
        recomp_func_t fn = recomp_lookup(probes[n]);
        if (!fn) return 4;
        for (unsigned i = 0; i < 16; ++i) {
            memset(object, 0, sizeof object);
            memset(stack, 0, sizeof stack);
            object[2] = 0xa5a55a5au ^ (i >> 1);
            object[18] = 0x5a5aa5a5u ^ i;
            uint32_t *sp = stack + 512;
            sp[0] = RECOMP_RETADDR;
            if (n == 2) {
                object[GAME_ROWS / 4] = VA(rows);
                sp[1] = i / 4;
                sp[2] = i % 4;
            } else sp[1] = i;
            g_eax = g_edx = g_ebx = g_esi = g_edi = g_ebp = 0;
            g_flag_k = g_flag_a = g_flag_b = g_flag_cf = 0;
            g_esp = VA(sp);
            g_ecx = VA(object);
            fn();
            printf("%s[%u,%u,%u,%u,%u,%u,%u]", n || i ? "," : "", n, i,
                   g_eax, object[2], object[18], object[GAME_DIRTY / 4], g_esp - VA(sp));
        }
    }
    puts("]");
    recomp_trace_flush();
    return 0;
}

/* Keep this read handle open without write sharing while the runtime maps
 * the image. The host only accepts the exact revision used at build time. */
static HANDLE verified_input(void) {
    HANDLE f = CreateFileA(GAME_FILE, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    if (f == INVALID_HANDLE_VALUE) return f;
    DWORD size = GetFileSize(f, NULL), got = 0;
    unsigned char hash[32];
    char hex[65];
    unsigned char *data = size < 4 * 1024 * 1024 ? malloc(size) : NULL;
    BCRYPT_ALG_HANDLE alg = NULL;
    int ok = data && ReadFile(f, data, size, &got, NULL) && got == size &&
        BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, NULL, 0) == 0 &&
        BCryptHash(alg, NULL, 0, data, size, hash, sizeof hash) == 0;
    if (alg) BCryptCloseAlgorithmProvider(alg, 0);
    free(data);
    if (ok) {
        for (int i = 0; i < 32; ++i) sprintf(hex + i*2, "%02x", hash[i]);
        if (strcmp(hex, GAME_SHA) == 0) return f;
    }
    CloseHandle(f);
    return INVALID_HANDLE_VALUE;
}

static unsigned hits;
static void on_entry(uint32_t va) {
    ++hits;
    if ((hits == 1 && va != GAME_ENTRY) || hits > 1000000) stop(7);
    if (va == GAME_WINMAIN) {
        printf("{\"game\":\"%s\",\"entry\":%u,\"winmain\":%u,\"calls\":%u,"
               "\"dispatch\":%u,\"video_traps\":%u}\n", GAME_ID, GAME_ENTRY,
               GAME_WINMAIN, hits, recomp_dispatch_count, (unsigned)_countof(video_imports));
        stop(0);
    }
}

static int startup(void) {
    HANDLE file = verified_input();
    if (file == INVALID_HANDLE_VALUE) {
        fprintf(stderr, "Expected matching %s under the work directory\n", GAME_FILE);
        return 5;
    }
    uint32_t span = native32_map(GAME_FILE, IMAGE_BASE);
    CloseHandle(file);
    if (!span) return 6;
    native32_set_command_line(GAME_FILE);
    if (native32_bind(IMAGE_BASE, video_imports, _countof(video_imports)) != 0) return 8;
    recomp_trace_extra = on_entry;
    native32_call_guest(GAME_ENTRY, 0, NULL);
    fputs("Startup returned before WinMain\n", stderr);
    return 9;
}

#include "mission.h"

int main(int argc, char **argv) {
    if (argc>=2 && (!strcmp(argv[1],"--play") || !strcmp(argv[1],"--retail")))
        return play(argc,argv);
    if ((argc != 2 && argc != 4) || (argc == 4 && strcmp(argv[2], "--trace")) ||
        (strcmp(argv[1], "--probe") && strcmp(argv[1], "--startup"))) {
        fputs("baseline.exe --probe|--startup [--trace FILE]\n"
              "baseline.exe --play|--retail [--mission FILE | --script FILE | --replay FILE [--seed N]]\n",stderr);
        return 2;
    }
    /* Reserve the original PE range at process start, before Windows can
     * use it for a locale table. This affects the host's own process only. */
    if (!strcmp(argv[1], "--startup") && !native32_hold_image(GAME_FILE, IMAGE_BASE)) {
        fputs("Cannot reserve the guest image range\n", stderr);
        return 6;
    }
    if (!SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32)) return 10;
    native32_init();
    if (!check_dispatch()) return 3;
    if (argc == 4) {
        char *args[] = {argv[0], "--calltrace", argv[3]};
        if (recomp_trace_arg(3, args, 1) != 2) return 12;
    }
    return !strcmp(argv[1], "--probe") ? probe() : startup();
}
