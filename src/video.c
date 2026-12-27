/* SPDX-License-Identifier: MIT
 * Silent, one-frame Smacker stand-in for mission comparisons. No decoding.
 * Let the games finish their own movie loops. Return no changed rectangles
 * so video never overwrites the game's graphics or touches a display mode.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "native32.h"

typedef struct {
    DWORD type, width, height, count, milliseconds;
    BYTE unused[0x68 - 0x14];
    DWORD new_palette;
    BYTE rgb[256][3];
    DWORD pad;
    WORD colors, reserved;
    DWORD frame;
    DWORD rest[6];
} Movie;

typedef struct {
    DWORD flags, scale, reserved[2];
    DWORD width, height, pitch;
    BYTE unused[0x2c - 0x1c];
    DWORD colors, spare[3];
    RGBQUAD palette[256];
    DWORD remap, padding[2];
    BYTE *pixels;
} MovieBuffer;

C_ASSERT(offsetof(Movie, frame) == 0x374);
C_ASSERT(offsetof(MovieBuffer, pixels) == 0x448);

/* A movie can be a small embedded widget. The guest uses its actual dimensions
 * to size a backing surface. Borrow the open archive handle, preserving its
 * exact position and ownership. Only inspect the fixed-size header. */
static Movie *WINAPI movie_open(HANDLE file, DWORD flags, DWORD extra) {
    Movie *m = (Movie *)calloc(1, sizeof(*m));
    LARGE_INTEGER zero = {0}, saved;
    DWORD h[6], bytes;
    if (!m) return NULL;
    m->width = 320;
    m->height = 200;
    if ((flags & 0x1000) && GetFileType(file) == FILE_TYPE_DISK &&
        SetFilePointerEx(file, zero, &saved, FILE_CURRENT)) {
        BOOL ok = ReadFile(file, h, sizeof(h), &bytes, NULL);
        if (!SetFilePointerEx(file, saved, NULL, FILE_BEGIN)) {
            free(m);
            return NULL;
        }
        if (ok && bytes == sizeof(h) &&
            (!memcmp(h, "SMK2", 4) || !memcmp(h, "SMK4", 4)) &&
            h[1] && h[1] <= 640 && h[2] && h[2] <= 480) {
            m->type = h[0];
            m->width = h[1];
            m->height = h[2];
            if ((h[5] & 6) && m->height <= 240) m->height *= 2;
        }
    }
    m->count = 1;
    m->milliseconds = 1;
    m->colors = 256;
    fprintf(stderr, "[video] skip %lux%lu flags=%08lX\n",
            m->width, m->height, flags);
    return m;
}

static MovieBuffer *WINAPI buffer_open(HWND window, DWORD flags, DWORD w,
                                       DWORD h, DWORD screen_w, DWORD screen_h) {
    MovieBuffer *b;
    if (screen_w > w && screen_w <= 640) w = screen_w;
    if (screen_h > h && screen_h <= 480) h = screen_h;
    if (!w || !h || w > 640 || h > 480) return NULL;
    DWORD stride = (w + 3u) & ~3u;
    b = (MovieBuffer *)calloc(1, sizeof(*b) + stride * h);
    if (!b) return NULL;
    b->scale = 1;
    b->width = w;
    b->height = h;
    b->pitch = stride;
    b->colors = 256;
    b->pixels = (BYTE *)(b + 1);
    return b;
}

static DWORD WINAPI buffer_palette(MovieBuffer *b, const BYTE *rgb, DWORD count) {
    if (!b || !rgb) return 0;
    b->colors = count > 256 ? 256 : count;
    for (DWORD i = 0; i < b->colors; i++) {
        b->palette[i].rgbRed   = rgb[3*i];
        b->palette[i].rgbGreen = rgb[3*i + 1];
        b->palette[i].rgbBlue  = rgb[3*i + 2];
    }
    return b->colors;
}

static void WINAPI close_object(void *obj) { free(obj); }
static DWORD WINAPI ready(DWORD a) { return 0; }
static DWORD WINAPI no_rect(DWORD a, DWORD b) { return 0; }
static DWORD WINAPI no_change(DWORD a, DWORD b, DWORD c, DWORD d) { return 0; }
static DWORD WINAPI no_copy(DWORD a, DWORD b, DWORD c, DWORD d,
                            DWORD e, DWORD f, DWORD g) { return 0; }
static DWORD WINAPI no_blit(DWORD a, DWORD b, DWORD c, DWORD d,
                            DWORD e, DWORD f, DWORD g, DWORD h) { return 0; }

/* The suffix counts stack bytes. All imports here use the x86 stdcall ABI. */
void video_init(void) {
    native32_redirect("_SmackOpen@12", movie_open);
    native32_redirect("_SmackClose@4", close_object);
    native32_redirect("_SmackSoundUseDirectSound@4", ready);
    native32_redirect("_SmackVolumePan@16", no_change);
    native32_redirect("_SmackSoundOnOff@8", no_rect);
    native32_redirect("_SmackWait@4", ready);
    native32_redirect("_SmackDoFrame@4", ready);
    native32_redirect("_SmackGoto@8", no_rect);
    native32_redirect("_SmackNextFrame@4", ready);
    native32_redirect("_SmackColorRemap@16", no_change);
    native32_redirect("_SmackToBuffer@28", no_copy);
    native32_redirect("_SmackToBufferRect@8", no_rect);
    native32_redirect("_SmackBufferOpen@24", buffer_open);
    native32_redirect("_SmackBufferClose@4", close_object);
    native32_redirect("_SmackBufferNewPalette@12", buffer_palette);
    native32_redirect("_SmackBufferBlit@32", no_blit);
}
