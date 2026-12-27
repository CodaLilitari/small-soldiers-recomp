/* SPDX-License-Identifier: MIT
 * Windowed, indexed and RGB565 DirectDraw for the DreamWorks RTS hosts.
 * No system palette changes, display mode switch or hardware surfaces.
 */
#define WIN32_LEAN_AND_MEAN
#define CINTERFACE
#include <windows.h>
#include <bcrypt.h>
#include <ddraw.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

DWORD game_clock(void);

typedef IDirectDraw2 DD;
typedef IDirectDrawSurface DS;
typedef IDirectDrawPalette DP;
typedef IDirectDrawClipper DC;
typedef struct {
    BITMAPINFOHEADER header;
    union { RGBQUAD colors[256]; DWORD masks[3]; };
} Info;
enum { RED565 = 0xf800, GREEN565 = 0x07e0, BLUE565 = 0x001f };
typedef struct { DP face; LONG refs; DWORD caps; PALETTEENTRY colors[256]; } Palette;
typedef struct { DC face; LONG refs; HWND wnd; RECT bounds; BOOL bounded; } Clipper;
typedef struct { HDC dc; HBITMAP dib; HGDIOBJ before; BYTE *bits; } Bitmap;
typedef struct Surface {
    DS face;
    LONG refs;
    int width, height, pitch, bytes;
    unsigned writers;
    DWORD caps;
    Bitmap bmp;
    struct Surface *back;
    Palette *palette;
    Clipper *clipper;
    DDCOLORKEY src_key, dst_key;
} Surface;

static DD device;
static IDirectDraw legacy;
static IDirectDrawVtbl legacy_methods;
static IDirectDraw2Vtbl methods;
static IDirectDrawSurfaceVtbl surface_methods;
static IDirectDrawPaletteVtbl palette_methods;
static IDirectDrawClipperVtbl clip_methods;
static Surface *primary;
static int width = 640, height = 480, mode_bytes = 1;
static LONG devices;
static CRITICAL_SECTION display;
#define enter() EnterCriticalSection(&display)
#define leave() LeaveCriticalSection(&display)
#define METHOD static HRESULT WINAPI
#define UNUSED_METHOD(name,args) METHOD name args { \
    fprintf(stderr, "[draw] unsupported " #name "\n"); return DDERR_UNSUPPORTED; }
#define BAD DDERR_INVALIDPARAMS

static Palette *active_palette(Surface *s) {
    return s->palette ? s->palette : (primary ? primary->palette : NULL);
}

static int row_size(int w, int bytes) { return (w*bytes + 3) & ~3; }
static void describe(Info *out, Surface *s, Palette *pal) {
    memset(out, 0, sizeof *out);
    out->header.biSize = sizeof(BITMAPINFOHEADER);
    out->header.biWidth = s->width;
    out->header.biHeight = -s->height;
    out->header.biPlanes = 1;
    out->header.biBitCount = (WORD)(s->bytes * 8);
    out->header.biSizeImage = s->pitch * s->height;
    if (s->bytes == 2) {
        out->header.biCompression = BI_BITFIELDS;
        out->masks[0] = RED565;
        out->masks[1] = GREEN565;
        out->masks[2] = BLUE565;
        return;
    }
    out->header.biClrUsed = 256;
    for (int i = 0; i < 256; ++i) {
        RGBQUAD *q = &out->colors[i];
        q->rgbRed = pal ? pal->colors[i].peRed : (BYTE)i;
        q->rgbGreen = pal ? pal->colors[i].peGreen : (BYTE)i;
        q->rgbBlue = pal ? pal->colors[i].peBlue : (BYTE)i;
    }
}

static size_t bitmap_header(BITMAPFILEHEADER *file,const Info *desc) {
    size_t n = sizeof desc->header + (desc->header.biBitCount == 16 ? sizeof desc->masks : sizeof desc->colors);
    memset(file,0,sizeof *file);
    file->bfType = 0x4d42;
    file->bfOffBits = sizeof *file + n;
    file->bfSize = file->bfOffBits + desc->header.biSizeImage;
    return n;
}

/* The replay thread hashes the exact bytes draw_snapshot would write.
 * Include palette or RGB masks. Skip redundant hashing on unchanged polls. */
int draw_fingerprint(BCRYPT_ALG_HANDLE alg,char hex[65]) {
    static BYTE prior[sizeof(BITMAPFILEHEADER)+sizeof(Info)+640*480*2];
    static DWORD prior_size;
    static char last[65];
    BITMAPFILEHEADER file;
    Info desc;
    enter();
    if (!primary || primary->writers) { leave(); return 0; }
    describe(&desc,primary,primary->palette);
    size_t n = bitmap_header(&file,&desc);
    if (file.bfSize > sizeof prior) { leave(); return 0; }
    int changed = prior_size != file.bfSize || memcmp(prior,&file,sizeof file)
        || memcmp(prior+sizeof file,&desc,n)
        || memcmp(prior+file.bfOffBits,primary->bmp.bits,desc.header.biSizeImage);
    if (changed) {
        memcpy(prior,&file,sizeof file);
        memcpy(prior+sizeof file,&desc,n);
        memcpy(prior+file.bfOffBits,primary->bmp.bits,desc.header.biSizeImage);
    }
    leave();
    if (changed) {
        BYTE hash[32];
        if (BCryptHash(alg,NULL,0,prior,file.bfSize,hash,sizeof hash)) return 0;
        for (int i=0;i<32;++i) sprintf(last+2*i,"%02x",hash[i]);
        prior_size = file.bfSize;
    }
    memcpy(hex,last,sizeof last);
    return 1;
}

int draw_snapshot(const char *path) {
    Info desc;
    BYTE *copy = NULL;
    for (int tries=0; tries<500; ++tries) {
        enter();
        if (primary && !primary->writers) break;
        leave();
        if (tries==499) return 0;
        Sleep(1);
    }
    if (primary) {
        describe(&desc, primary, primary->palette);
        copy = malloc(desc.header.biSizeImage);
        if (copy) memcpy(copy, primary->bmp.bits, desc.header.biSizeImage);
    }
    leave();
    if (!copy) { fprintf(stderr, "[draw] snapshot unavailable\n"); return 0; }
    FILE *f = fopen(path, "wbx");
    BITMAPFILEHEADER file;
    size_t info_size = bitmap_header(&file,&desc);
    int ok = f && fwrite(&file, sizeof file, 1, f) && fwrite(&desc, info_size, 1, f) &&
        fwrite(copy, desc.header.biSizeImage, 1, f);
    if (f && fclose(f)) ok = 0;
    free(copy);
    if (!ok) fprintf(stderr, "[draw] snapshot write failed (check name and directory)\n");
    return ok;
}

void draw_present(HWND wnd) {
    RECT client;
    if (!wnd || !GetClientRect(wnd, &client) || IsIconic(wnd)) return;
    HDC dc = GetDC(wnd);
    if (!dc) return;
    enter();
    if (primary && !primary->writers) {
        Info desc;
        describe(&desc, primary, primary->palette);
        SetStretchBltMode(dc, COLORONCOLOR);
        StretchDIBits(dc, 0, 0, client.right, client.bottom, 0, 0, primary->width, primary->height,
                      primary->bmp.bits, (BITMAPINFO *)&desc, DIB_RGB_COLORS, SRCCOPY);
    }
    leave();
    ReleaseDC(wnd, dc);
}

#define SIMPLE_COM(tag,iface,impl,guid) \
    static ULONG WINAPI tag##_ref(iface *p) { return InterlockedIncrement(&((impl*)p)->refs); } \
    static ULONG WINAPI tag##_drop(iface *p) { \
        ULONG n = InterlockedDecrement(&((impl*)p)->refs); if (!n) free(p); return n; } \
    METHOD tag##_query(iface *p, REFIID id, void **out) { \
        if (!out) return E_POINTER; *out = NULL; \
        if (id->Data1 && id->Data1 != guid) return E_NOINTERFACE; \
        tag##_ref(p); *out = p; return DD_OK; }

SIMPLE_COM(pal,DP,Palette,0x6c14db84)
SIMPLE_COM(clip,DC,Clipper,0x6c14db85)

METHOD pal_caps(DP *p, DWORD *out) { *out = ((Palette*)p)->caps; return DD_OK; }
METHOD pal_get(DP *p, DWORD flags, DWORD start, DWORD count, PALETTEENTRY *out) {
    if (start > 256 || count > 256-start || !out) return BAD;
    memcpy(out, ((Palette*)p)->colors + start, count*sizeof *out);
    return DD_OK;
}
METHOD pal_set(DP *p, DWORD flags, DWORD start, DWORD count, PALETTEENTRY *entries) {
    if (start > 256 || count > 256-start || !entries) return BAD;
    enter();
    memcpy(((Palette*)p)->colors + start, entries, count*sizeof *entries);
    leave();
    return DD_OK;
}
METHOD pal_init(DP *p, IDirectDraw *dd, DWORD flags, PALETTEENTRY *entries) { return DDERR_ALREADYINITIALIZED; }
static IDirectDrawPaletteVtbl palette_methods = {
    pal_query, pal_ref, pal_drop, pal_caps, pal_get, pal_init, pal_set
};

METHOD clip_get(DC *c, RECT *r, RGNDATA *out, DWORD *size) {
    if (!size) return BAD;
    DWORD need = sizeof(RGNDATAHEADER) + sizeof(RECT);
    DWORD capacity = *size; *size = need;
    if (!out) return DD_OK;
    if (capacity < need) return DDERR_REGIONTOOSMALL;
    Clipper *obj = (Clipper*)c;
    RECT box = {0,0,width,height};
    if (obj->bounded) box = obj->bounds;
    if (r) IntersectRect(&box, &box, r);
    out->rdh.dwSize = sizeof out->rdh; out->rdh.iType = RDH_RECTANGLES;
    out->rdh.nCount = 1; out->rdh.nRgnSize = sizeof box; out->rdh.rcBound = box;
    memcpy(out->Buffer, &box, sizeof box);
    return DD_OK;
}
METHOD clip_hwnd(DC *c, HWND *w) { *w = ((Clipper*)c)->wnd; return DD_OK; }
METHOD clip_init(DC *c, IDirectDraw *dd, DWORD f) { return DDERR_ALREADYINITIALIZED; }
METHOD clip_changed(DC *c, BOOL *out) { *out = FALSE; return DD_OK; }
METHOD clip_list(DC *c, RGNDATA *data, DWORD flags) {
    Clipper *obj = (Clipper*)c;
    obj->bounded = data != NULL;
    if (data) obj->bounds = data->rdh.rcBound;
    return DD_OK;
}
METHOD clip_window(DC *c, DWORD flags, HWND w) { ((Clipper*)c)->wnd = w; return DD_OK; }
static IDirectDrawClipperVtbl clip_methods = {
    clip_query, clip_ref, clip_drop, clip_get, clip_hwnd, clip_init, clip_changed, clip_list, clip_window
};

static ULONG WINAPI surf_ref(DS *ds) { return InterlockedIncrement(&((Surface*)ds)->refs); }
static ULONG WINAPI surf_drop(DS *ds) {
    Surface *s = (Surface*)ds;
    ULONG n = InterlockedDecrement(&s->refs);
    if (n) return n;
    enter();
    if (s == primary) primary = NULL;
    if (s->back) surf_drop(&s->back->face);
    if (s->palette) pal_drop(&s->palette->face);
    if (s->clipper) clip_drop(&s->clipper->face);
    if (s->bmp.before) SelectObject(s->bmp.dc, s->bmp.before);
    if (s->bmp.dc) DeleteDC(s->bmp.dc);
    if (s->bmp.dib) DeleteObject(s->bmp.dib);
    free(s);
    leave();
    return 0;
}
METHOD surf_query(DS *ds, REFIID id, void **out) {
    if (!out) return E_POINTER;
    *out = NULL;
    if (id->Data1 && id->Data1 != 0x6c14db81) return E_NOINTERFACE;
    *out = ds; surf_ref(ds); return DD_OK;
}

static Surface *allocate_surface(int w, int h, int bytes, DWORD caps) {
    if (w < 1 || h < 1 || w > 8192 || h > 8192) return NULL;
    Surface *s = calloc(1, sizeof *s);
    if (!s) return NULL;
    s->face.lpVtbl = &surface_methods;
    s->refs = 1; s->width = w; s->height = h; s->bytes = bytes; s->pitch = row_size(w,bytes);
    s->caps = caps;
    Info info;
    describe(&info, s, NULL);
    s->bmp.dc = CreateCompatibleDC(NULL);
    s->bmp.dib = CreateDIBSection(s->bmp.dc, (BITMAPINFO*)&info, DIB_RGB_COLORS,
                                  (void**)&s->bmp.bits, NULL, 0);
    if (!s->bmp.dc || !s->bmp.dib) { surf_drop(&s->face); return NULL; }
    s->bmp.before = SelectObject(s->bmp.dc, s->bmp.dib);
    return s;
}

static void pixel_format(DDPIXELFORMAT *pf, int bytes) {
    memset(pf, 0, sizeof *pf);
    pf->dwSize = sizeof *pf;
    pf->dwFlags = DDPF_RGB;
    pf->dwRGBBitCount = bytes*8;
    if (bytes == 1) pf->dwFlags |= DDPF_PALETTEINDEXED8;
    else {
        pf->dwRBitMask = RED565;
        pf->dwGBitMask = GREEN565;
        pf->dwBBitMask = BLUE565;
    }
}
static void fill_desc(Surface *s, DDSURFACEDESC *d) {
    memset(d, 0, sizeof *d);
    d->dwSize = sizeof *d;
    d->dwFlags = DDSD_WIDTH|DDSD_HEIGHT|DDSD_PITCH|DDSD_PIXELFORMAT;
    d->dwWidth = s ? s->width : width;
    d->dwHeight = s ? s->height : height;
    d->lPitch = s ? s->pitch : row_size(width,mode_bytes);
    pixel_format(&d->ddpfPixelFormat, s ? s->bytes : mode_bytes);
    if (s) {
        d->dwFlags |= DDSD_CAPS | DDSD_LPSURFACE;
        d->ddsCaps.dwCaps = s->caps;
        d->lpSurface = s->bmp.bits;
        if (s->back) { d->dwFlags |= DDSD_BACKBUFFERCOUNT; d->dwBackBufferCount = 1; }
    }
}
METHOD surf_desc(DS *ds, DDSURFACEDESC *out) { fill_desc((Surface*)ds,out); return DD_OK; }
METHOD surf_format(DS *ds, DDPIXELFORMAT *out) { pixel_format(out, ((Surface*)ds)->bytes); return DD_OK; }
METHOD surf_caps(DS *ds, DDSCAPS *out) { out->dwCaps = ((Surface*)ds)->caps; return DD_OK; }
METHOD surf_lock(DS *ds, RECT *r, DDSURFACEDESC *out, DWORD flags, HANDLE h) {
    Surface *s = (Surface*)ds;
    if (!out) return BAD;
    fill_desc(s,out);
    if (r) {
        if (r->left < 0 || r->top < 0 || r->right > s->width || r->bottom > s->height ||
            r->left >= r->right || r->top >= r->bottom) return DDERR_INVALIDRECT;
        out->lpSurface = s->bmp.bits + r->top*s->pitch + r->left*s->bytes;
    }
    enter(); ++s->writers; leave();
    return DD_OK;
}
METHOD surf_unlock(DS *ds, void *data) {
    Surface *s = (Surface*)ds;
    enter(); if (s->writers) --s->writers; leave();
    return DD_OK;
}
METHOD surf_getdc(DS *ds, HDC *out) {
    Surface *s = (Surface*)ds;
    if (s->bytes == 1) {
        Info info;
        describe(&info, s, active_palette(s));
        SetDIBColorTable(s->bmp.dc, 0, 256, info.colors);
    }
    enter(); ++s->writers; leave();
    *out = s->bmp.dc;
    return DD_OK;
}
METHOD surf_releasedc(DS *ds, HDC dc) { GdiFlush(); return surf_unlock(ds,NULL); }
METHOD surf_palette(DS *ds, DP *pal) {
    Surface *s = (Surface*)ds;
    enter();
    if (pal) pal_ref(pal);
    if (s->palette) pal_drop(&s->palette->face);
    s->palette = (Palette*)pal;
    leave(); return DD_OK;
}
METHOD surf_getpal(DS *ds, DP **out) {
    Palette *p = active_palette((Surface*)ds);
    *out = (DP*)p;
    if (!p) return DDERR_NOPALETTEATTACHED;
    pal_ref(*out); return DD_OK;
}
METHOD surf_clipper(DS *ds, DC *c) {
    Surface *s = (Surface*)ds;
    if (c) clip_ref(c);
    if (s->clipper) clip_drop(&s->clipper->face);
    s->clipper = (Clipper*)c;
    return DD_OK;
}
METHOD surf_getclip(DS *ds, DC **out) {
    *out = (DC*)((Surface*)ds)->clipper;
    if (!*out) return DDERR_NOCLIPPERATTACHED;
    clip_ref(*out); return DD_OK;
}
METHOD surf_setkey(DS *ds, DWORD f, DDCOLORKEY *key) {
    Surface *s = (Surface*)ds;
    DDCOLORKEY clear = {0,0};
    if (f & DDCKEY_DESTBLT) s->dst_key = key ? *key : clear;
    else s->src_key = key ? *key : clear;
    return DD_OK;
}
METHOD surf_getkey(DS *ds, DWORD f, DDCOLORKEY *out) {
    Surface *s = (Surface*)ds;
    *out = (f & DDCKEY_DESTBLT) ? s->dst_key : s->src_key;
    return DD_OK;
}
METHOD surf_attached(DS *ds, DDSCAPS *caps, DS **out) {
    Surface *s = (Surface*)ds;
    *out = (DS*)s->back;
    if (!*out) return DDERR_NOTFOUND;
    surf_ref(*out); return DD_OK;
}
METHOD surf_flip(DS *ds, DS *target, DWORD flags) {
    Surface *s = (Surface*)ds, *next = target ? (Surface*)target : s->back;
    if (!next || next->width != s->width || next->height != s->height ||
        next->bytes != s->bytes) return DDERR_NOTFLIPPABLE;
    enter();
    Bitmap tmp = s->bmp; s->bmp = next->bmp; next->bmp = tmp;
    leave();
    return DD_OK;
}

static int keyed(DWORD color, DDCOLORKEY key) {
    return color >= key.dwColorSpaceLowValue && color <= key.dwColorSpaceHighValue;
}
METHOD surf_blt(DS *ds, RECT *dr, DS *other, RECT *sr, DWORD flags, DDBLTFX *fx) {
    Surface *dst = (Surface*)ds, *src = (Surface*)other;
    RECT bounds = {0,0,dst->width,dst->height};
    RECT rect = dr ? *dr : bounds, clipped;
    if (dst->clipper && dst->clipper->bounded) IntersectRect(&bounds,&bounds,&dst->clipper->bounds);
    if (!IntersectRect(&clipped,&bounds,&rect)) return DD_OK;
    int run = clipped.right - clipped.left;
    if ((flags & DDBLT_COLORFILL) || !src) {
        int color = fx && (flags & DDBLT_COLORFILL) ? fx->dwFillColor : 0;
        enter();
        for (int y=clipped.top; y<clipped.bottom; ++y) {
            BYTE *row = dst->bmp.bits + y*dst->pitch;
            if (dst->bytes == 1) memset(row + clipped.left, color, run);
            else for (int x=clipped.left; x<clipped.right; ++x) ((WORD*)row)[x] = (WORD)color;
        }
        leave();
        return DD_OK;
    }
    RECT source = {0,0,src->width,src->height};
    if (sr) source = *sr;
    int sw = source.right-source.left, sh = source.bottom-source.top;
    int dw = rect.right-rect.left, dh = rect.bottom-rect.top;
    if (sw <= 0 || sh <= 0 || dw <= 0 || dh <= 0) return DDERR_INVALIDRECT;
    DWORD src_mask = flags & (DDBLT_KEYSRC | DDBLT_KEYSRCOVERRIDE);
    DWORD dst_mask = flags & (DDBLT_KEYDEST | DDBLT_KEYDESTOVERRIDE);
    DDCOLORKEY sk = fx && (flags&DDBLT_KEYSRCOVERRIDE) ? fx->ddckSrcColorkey : src->src_key;
    DDCOLORKEY dk = fx && (flags&DDBLT_KEYDESTOVERRIDE) ? fx->ddckDestColorkey : dst->dst_key;
    int start = source.left + clipped.left - rect.left;
    BOOL plain = !src_mask && !dst_mask && sw == dw && start >= 0 && start+run <= src->width &&
                 src->bytes == dst->bytes;
    if (src->bytes > dst->bytes) {
        fprintf(stderr, "[draw] unsupported RGB565 to indexed blit\n");
        return DDERR_UNSUPPORTED;
    }
    enter();
    WORD colors[256];
    if (src->bytes < dst->bytes) {
        Info info;
        describe(&info, src, active_palette(src));
        for (int i=0; i<256; ++i) {
            RGBQUAD c = info.colors[i];
            colors[i] = (WORD)(((c.rgbRed >> 3) << 11) | ((c.rgbGreen >> 2) << 5) | (c.rgbBlue >> 3));
        }
    }
    BYTE *bits = src->bmp.bits, *saved = NULL;
    if (src == dst) {
        size_t bytes = src->height*src->pitch;
        saved = malloc(bytes);
        if (!saved) { leave(); return E_OUTOFMEMORY; }
        memcpy(saved,bits,bytes); bits = saved;
    }
    for (int y=clipped.top; y<clipped.bottom; ++y) {
        int sy = source.top + (int)((int64_t)(y-rect.top)*sh/dh);
        if ((unsigned)sy >= (unsigned)src->height) continue;
        BYTE *a = bits + sy*src->pitch, *b = dst->bmp.bits + y*dst->pitch;
        if (plain) memcpy(b+clipped.left*dst->bytes, a+start*src->bytes, run*dst->bytes);
        else for (int x=clipped.left; x<clipped.right; ++x) {
            int sx = source.left + (int)((int64_t)(x-rect.left)*sw/dw);
            if ((unsigned)sx >= (unsigned)src->width) continue;
            WORD color = src->bytes == 1 ? a[sx] : ((WORD*)a)[sx];
            if (src_mask && keyed(color,sk)) continue;
            if (dst_mask && !keyed(dst->bytes == 1 ? b[x] : ((WORD*)b)[x],dk)) continue;
            if (dst->bytes == 1) b[x] = (BYTE)color;
            else ((WORD*)b)[x] = src->bytes == 1 ? colors[color] : color;
        }
    }
    free(saved);
    leave();
    return DD_OK;
}
METHOD surf_fast(DS *ds, DWORD x, DWORD y, DS *other, RECT *sr, DWORD flags) {
    Surface *src = (Surface*)other;
    if (!src) return BAD;
    RECT r = {(LONG)x,(LONG)y,(LONG)x + (sr ? sr->right-sr->left : src->width),
                              (LONG)y + (sr ? sr->bottom-sr->top : src->height)};
    return surf_blt(ds,&r,other,sr,
        ((flags&DDBLTFAST_SRCCOLORKEY) ? DDBLT_KEYSRC : 0) |
        ((flags&DDBLTFAST_DESTCOLORKEY) ? DDBLT_KEYDEST : 0),NULL);
}
METHOD surf_trivial(DS *s) { return DD_OK; }
METHOD surf_status(DS *s, DWORD flags) { return DD_OK; }
METHOD surf_add(DS *ds,DS *other) {
    Surface *s = (Surface*)ds, *t = (Surface*)other;
    if (!t || t == s || t->back || s->back || t->width != s->width ||
        t->height != s->height || t->bytes != s->bytes) return DDERR_CANNOTATTACHSURFACE;
    surf_ref(other);
    s->back = t;
    return DD_OK;
}
UNUSED_METHOD(surf_dirty,(DS *s,RECT *r))
UNUSED_METHOD(surf_batch,(DS *s,DDBLTBATCH *b,DWORD n,DWORD f))
METHOD surf_delete(DS *ds,DWORD flags,DS *other) {
    Surface *s = (Surface*)ds;
    if (!other || (DS*)s->back != other) return DDERR_SURFACENOTATTACHED;
    s->back = NULL;
    surf_drop(other);
    return DD_OK;
}
UNUSED_METHOD(surf_enum,(DS *s,void *v,LPDDENUMSURFACESCALLBACK cb))
UNUSED_METHOD(surf_enumover,(DS *s,DWORD f,void *v,LPDDENUMSURFACESCALLBACK cb))
UNUSED_METHOD(surf_getpos,(DS *s,LONG *x,LONG *y))
UNUSED_METHOD(surf_initialize,(DS *s,IDirectDraw *d,DDSURFACEDESC *desc))
UNUSED_METHOD(surf_setpos,(DS *s,LONG x,LONG y))
UNUSED_METHOD(surf_update,(DS *s,RECT *r,DS *t,RECT *b,DWORD f,DDOVERLAYFX *fx))
UNUSED_METHOD(surf_disp,(DS *s,DWORD f))
UNUSED_METHOD(surf_zorder,(DS *s,DWORD f,DS *t))
static IDirectDrawSurfaceVtbl surface_methods = {
    surf_query, surf_ref, surf_drop, surf_add, surf_dirty, surf_blt, surf_batch, surf_fast, surf_delete,
    surf_enum, surf_enumover, surf_flip, surf_attached, surf_status, surf_caps, surf_getclip, surf_getkey,
    surf_getdc, surf_status, surf_getpos, surf_getpal, surf_format, surf_desc, surf_initialize,
    surf_trivial, surf_lock, surf_releasedc, surf_trivial, surf_clipper, surf_setkey, surf_setpos,
    surf_palette, surf_unlock, surf_update, surf_disp, surf_zorder
};

static ULONG WINAPI dd_ref(DD *d) { return InterlockedIncrement(&devices); }
static ULONG WINAPI dd_drop(DD *d) { return InterlockedDecrement(&devices); }
METHOD dd_query(DD *d, REFIID id, void **out) {
    if (!out) return E_POINTER;
    *out = NULL;
    if (id->Data1 == 0xb3a6f3e0) *out = &device;
    else if (!id->Data1 || id->Data1 == 0x6c14db80) *out = &legacy;
    else { fprintf(stderr, "[draw] unknown interface %08lx\n",id->Data1); return E_NOINTERFACE; }
    dd_ref(d); return DD_OK;
}
METHOD dd_palette(DD *d,DWORD flags,PALETTEENTRY *entries,DP **out,IUnknown *outer) {
    Palette *pal = calloc(1,sizeof *pal);
    if (!pal) return E_OUTOFMEMORY;
    pal->face.lpVtbl = &palette_methods; pal->refs = 1; pal->caps = flags;
    if (entries) memcpy(pal->colors, entries, sizeof pal->colors);
    *out = &pal->face; return DD_OK;
}
METHOD dd_clipper(DD *d,DWORD flags,DC **out,IUnknown *outer) {
    Clipper *clip = calloc(1,sizeof *clip);
    if (!clip) return E_OUTOFMEMORY;
    clip->face.lpVtbl = &clip_methods; clip->refs = 1;
    *out = &clip->face; return DD_OK;
}
METHOD dd_surface(DD *d,DDSURFACEDESC *desc,DS **out,IUnknown *outer) {
    if (!desc || !out) return BAD;
    *out = NULL;
    DWORD caps = desc->ddsCaps.dwCaps;
    BOOL screen = (caps & DDSCAPS_PRIMARYSURFACE) != 0;
    int w = screen ? width : (int)desc->dwWidth, h = screen ? height : (int)desc->dwHeight;
    int bytes = mode_bytes;
    if (!screen && (desc->dwFlags & DDSD_PIXELFORMAT)) {
        DWORD depth = desc->ddpfPixelFormat.dwRGBBitCount;
        if (depth == 8 || depth == 16) bytes = depth/8;
        else if (depth) return DDERR_INVALIDPIXELFORMAT;
    }
    Surface *s = allocate_surface(w,h,bytes,caps);
    if (!s) { fprintf(stderr,"[draw] surface failed %dx%d\n",w,h); return E_OUTOFMEMORY; }
    if (screen) {
        if ((caps & DDSCAPS_FLIP) || ((desc->dwFlags & DDSD_BACKBUFFERCOUNT) && desc->dwBackBufferCount)) {
            s->caps |= DDSCAPS_FRONTBUFFER;
            s->back = allocate_surface(w,h,bytes,DDSCAPS_BACKBUFFER|DDSCAPS_FLIP|DDSCAPS_COMPLEX);
            if (!s->back) { surf_drop(&s->face); return E_OUTOFMEMORY; }
        }
        enter(); primary = s; leave();
        fprintf(stderr,"[draw] primary %dx%dx%d, %u back buffer\n",w,h,8*bytes,s->back != NULL);
    }
    *out = &s->face; return DD_OK;
}
METHOD dd_getmode(DD *d,DDSURFACEDESC *out) { fill_desc(NULL,out); return DD_OK; }
METHOD dd_mode(DD *d,DWORD w,DWORD h,DWORD depth,DWORD refresh,DWORD flags) {
    fprintf(stderr,"[draw] virtual mode %lux%lux%lu\n",w,h,depth);
    if ((depth != 8 && depth != 16) || !w || !h || w>8192 || h>8192) return DDERR_UNSUPPORTEDMODE;
    width=w; height=h; mode_bytes=depth/8; return DD_OK;
}
METHOD dd_mode1(IDirectDraw *d,DWORD w,DWORD h,DWORD b) { return dd_mode(&device,w,h,b,0,0); }
METHOD dd_enum(DD *d,DWORD flags,DDSURFACEDESC *filter,void *ctx,LPDDENUMMODESCALLBACK cb) {
    if (!cb) return BAD;
    for (int bytes=1; bytes<=2; ++bytes) {
        DDSURFACEDESC m;
        fill_desc(NULL,&m);
        m.lPitch = row_size(width,bytes);
        pixel_format(&m.ddpfPixelFormat,bytes);
        if (filter && (((filter->dwFlags & DDSD_WIDTH) && filter->dwWidth != m.dwWidth) ||
                       ((filter->dwFlags & DDSD_HEIGHT) && filter->dwHeight != m.dwHeight) ||
                       ((filter->dwFlags & DDSD_PIXELFORMAT) &&
                        filter->ddpfPixelFormat.dwRGBBitCount != m.ddpfPixelFormat.dwRGBBitCount))) continue;
        if (cb(&m,ctx) == DDENUMRET_CANCEL) break;
    }
    return DD_OK;
}
METHOD dd_memory(DD *d,DDSCAPS *caps,DWORD *total,DWORD *avail) {
    if (total) *total = 32<<20;
    if (avail) *avail = 30<<20;
    return DD_OK;
}
METHOD dd_caps(DD *d,DDCAPS *hw,DDCAPS *sw) {
    DDCAPS model = {0};
    model.dwCaps = DDCAPS_BLT|DDCAPS_BLTCOLORFILL|DDCAPS_COLORKEY|DDCAPS_PALETTE|DDCAPS_BLTSTRETCH;
    model.dwCKeyCaps = DDCKEYCAPS_SRCBLT|DDCKEYCAPS_DESTBLT;
    model.dwPalCaps = DDPCAPS_8BIT|DDPCAPS_ALLOW256;
    model.dwVidMemTotal = 32<<20; model.dwVidMemFree = 30<<20;
    if (hw) { model.dwSize = min(hw->dwSize,sizeof model); memcpy(hw,&model,model.dwSize); }
    if (sw) { model.dwSize = min(sw->dwSize,sizeof model); memcpy(sw,&model,model.dwSize); }
    return DD_OK;
}
METHOD dd_trivial(DD *d) { return DD_OK; }
METHOD dd_coop(DD *d,HWND w,DWORD flags) { return DD_OK; }
METHOD dd_fourcc(DD *d,DWORD *n,DWORD *codes) { *n = 0; return DD_OK; }
METHOD dd_getgdi(DD *d,DS **out) {
    *out = (DS*)primary; if (!*out) return DDERR_NOTFOUND; surf_ref(*out); return DD_OK;
}
METHOD dd_frequency(DD *d,DWORD *v) { *v = 60; return DD_OK; }
METHOD dd_scan(DD *d,DWORD *line) { *line = 0; return DD_OK; }
METHOD dd_blank(DD *d,BOOL *yes) { *yes = (game_clock()%16) < 3; return DD_OK; }
METHOD dd_wait(DD *d,DWORD flags,HANDLE event) { Sleep(1); return DD_OK; }
METHOD dd_init(DD *d,GUID *g) { return DDERR_ALREADYINITIALIZED; }
UNUSED_METHOD(dd_duplicate,(DD *d,DS *s,DS **out))
UNUSED_METHOD(dd_surfaces,(DD *d,DWORD f,DDSURFACEDESC *desc,void *ctx,LPDDENUMSURFACESCALLBACK cb))
static IDirectDraw2Vtbl methods = {
    dd_query, dd_ref, dd_drop, dd_trivial, dd_clipper, dd_palette, dd_surface, dd_duplicate,
    dd_enum, dd_surfaces, dd_trivial, dd_caps, dd_getmode, dd_fourcc, dd_getgdi, dd_frequency,
    dd_scan, dd_blank, dd_init, dd_trivial, dd_coop, dd_mode, dd_wait, dd_memory
};

void draw_init(void) {
    InitializeCriticalSection(&display);
    device.lpVtbl = &methods;
    /* Versions 1 and 2 differ only in the SetDisplayMode signature and a
     * trailing GetAvailableVidMem slot. Both faces own the same state. */
    memcpy(&legacy_methods,&methods,sizeof legacy_methods);
    legacy_methods.SetDisplayMode = dd_mode1;
    legacy.lpVtbl = &legacy_methods;
}
HRESULT WINAPI game_DirectDrawCreate(GUID *id, void **out, IUnknown *outer) {
    if (!out) return E_POINTER;
    fprintf(stderr,"[draw] virtual DirectDraw device\n");
    *out = &legacy;
    dd_ref(&device); return DD_OK;
}
