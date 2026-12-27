/* SPDX-License-Identifier: MIT
 * Silent DirectSound 1 for comparison runs. No host device or mixer.
 * A duplicate shares PCM storage, but has its own cursor and controls.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <mmsystem.h>
#include <dsound.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

DWORD game_clock(void);

typedef IDirectSound Device;
typedef IDirectSoundBuffer Buffer;
typedef struct { Device api; LONG refs; DWORD speakers; } SilentDevice;
typedef struct { LONG refs; BYTE bytes[1]; } Samples;
typedef struct {
    Buffer api;
    LONG refs;
    Samples *data;
    WAVEFORMATEX fmt;
    DWORD size, caps, hz, status, start, tick;
    LONG volume, pan;
} SilentBuffer;

/* Avoid a link dependency on dxguid.lib. */
static const GUID device_id = {0x279afa83,0x4981,0x11ce,{0xa5,0x21,0,0x20,0xaf,0x0b,0xe5,0x60}};
static const GUID buffer_id = {0x279afa85,0x4981,0x11ce,{0xa5,0x21,0,0x20,0xaf,0x0b,0xe5,0x60}};
static const GUID unknown_id = {0,0,0,{0xc0,0,0,0,0,0,0,0x46}};

static HRESULT query(void *obj, LONG *refs, REFIID iid, REFIID self, void **out) {
    if (!out) return E_POINTER;
    *out = NULL;
    if (!iid || (!IsEqualGUID(iid,self) && !IsEqualGUID(iid,&unknown_id))) return E_NOINTERFACE;
    InterlockedIncrement(refs);
    *out = obj;
    return S_OK;
}
static ULONG WINAPI buf_add(Buffer *p) { return InterlockedIncrement(&((SilentBuffer*)p)->refs); }
static ULONG WINAPI buf_release(Buffer *p) {
    SilentBuffer *b = (SilentBuffer*)p;
    LONG n = InterlockedDecrement(&b->refs);
    if (!n) {
        if (!InterlockedDecrement(&b->data->refs)) free(b->data);
        free(b);
    }
    return n;
}
static HRESULT WINAPI buf_query(Buffer *p, REFIID iid, void **out) {
    return query(p, &((SilentBuffer*)p)->refs, iid, &buffer_id, out);
}
static HRESULT WINAPI buf_caps(Buffer *p, DSBCAPS *c) {
    SilentBuffer *b = (SilentBuffer*)p;
    if (!c || c->dwSize < sizeof(*c)) return DSERR_INVALIDPARAM;
    memset(c,0,sizeof(*c));
    c->dwSize = sizeof(*c);
    c->dwFlags = b->caps;
    c->dwBufferBytes = b->size;
    return DS_OK;
}

/* Keep a fixed epoch across polls so sub-frame progress is never lost. */
static DWORD cursor(SilentBuffer *b, DWORD now) {
    ULONGLONG at;
    if (!(b->status & DSBSTATUS_PLAYING)) return b->start;
    at = b->start + (ULONGLONG)(now - b->tick) * b->hz / 1000 * b->fmt.nBlockAlign;
    if (at >= b->size && !(b->status & DSBSTATUS_LOOPING)) {
        b->status = b->start = 0;
        return 0;
    }
    return (DWORD)(at % b->size);
}
static void rebase(SilentBuffer *b) {
    DWORD now = game_clock();
    b->start = cursor(b,now);
    b->tick = now;
}
static HRESULT WINAPI buf_position(Buffer *p, DWORD *play, DWORD *write) {
    SilentBuffer *b = (SilentBuffer*)p;
    DWORD at = cursor(b,game_clock());
    DWORD lead = b->status ? (b->hz / 100) * b->fmt.nBlockAlign : 0;
    if (play) *play = at;
    if (write) *write = (at+lead) % b->size;
    return DS_OK;
}
static HRESULT WINAPI buf_format(Buffer *p, WAVEFORMATEX *fmt, DWORD size, DWORD *written) {
    if (written) *written = sizeof(*fmt);
    if (!fmt) return written ? DS_OK : DSERR_INVALIDPARAM;
    if (size < sizeof(*fmt)) return DSERR_INVALIDPARAM;
    *fmt = ((SilentBuffer*)p)->fmt;
    return DS_OK;
}
static HRESULT WINAPI buf_volume(Buffer *p,LONG *v) {
    if (!v) return DSERR_INVALIDPARAM;
    *v = ((SilentBuffer*)p)->volume;
    return DS_OK;
}
static HRESULT WINAPI buf_pan(Buffer *p,LONG *v) {
    if (!v) return DSERR_INVALIDPARAM;
    *v = ((SilentBuffer*)p)->pan;
    return DS_OK;
}
static HRESULT WINAPI buf_frequency(Buffer *p,DWORD *v) {
    if (!v) return DSERR_INVALIDPARAM;
    *v = ((SilentBuffer*)p)->hz;
    return DS_OK;
}
static HRESULT WINAPI buf_status(Buffer *p,DWORD *v) {
    if (!v) return DSERR_INVALIDPARAM;
    cursor((SilentBuffer*)p,game_clock());
    *v = ((SilentBuffer*)p)->status;
    return DS_OK;
}
static HRESULT WINAPI buf_init(Buffer *p,Device *d,LPCDSBUFFERDESC desc) {
    return DSERR_ALREADYINITIALIZED;
}
static HRESULT WINAPI buf_lock(Buffer *p,DWORD at,DWORD count,void **a,DWORD *na,
                               void **z,DWORD *nz,DWORD flags) {
    SilentBuffer *b = (SilentBuffer*)p;
    if (flags & DSBLOCK_FROMWRITECURSOR) buf_position(p,NULL,&at);
    if (flags & DSBLOCK_ENTIREBUFFER) count = b->size;
    if (!a || !na || at >= b->size || count > b->size) return DSERR_INVALIDPARAM;
    *a = b->data->bytes + at;
    *na = min(count,b->size-at);
    if (z) *z = count > *na ? b->data->bytes : NULL;
    if (nz) *nz = count - *na;
    return DS_OK;
}
static HRESULT WINAPI buf_play(Buffer *p,DWORD reserved,DWORD priority,DWORD flags) {
    SilentBuffer *b = (SilentBuffer*)p;
    rebase(b);
    b->status = DSBSTATUS_PLAYING | ((flags & DSBPLAY_LOOPING) ? DSBSTATUS_LOOPING : 0);
    return DS_OK;
}
static HRESULT WINAPI buf_seek(Buffer *p,DWORD at) {
    SilentBuffer *b = (SilentBuffer*)p;
    if (at >= b->size) return DSERR_INVALIDPARAM;
    b->start = at;
    b->tick = game_clock();
    return DS_OK;
}
static HRESULT WINAPI buf_set_format(Buffer *p,LPCWAVEFORMATEX fmt) {
    SilentBuffer *b = (SilentBuffer*)p;
    if (!fmt || !fmt->nBlockAlign || !fmt->nSamplesPerSec) return DSERR_BADFORMAT;
    rebase(b);
    /* A PCM WAVE chunk may contain only the 16-byte prefix. */
    memcpy(&b->fmt,fmt,FIELD_OFFSET(WAVEFORMATEX,cbSize));
    b->fmt.cbSize = 0;
    b->hz = fmt->nSamplesPerSec;
    return DS_OK;
}
static HRESULT WINAPI buf_set_volume(Buffer *p,LONG v) { ((SilentBuffer*)p)->volume = v; return DS_OK; }
static HRESULT WINAPI buf_set_pan(Buffer *p,LONG v) { ((SilentBuffer*)p)->pan = v; return DS_OK; }
static HRESULT WINAPI buf_set_frequency(Buffer *p,DWORD v) {
    SilentBuffer *b = (SilentBuffer*)p;
    rebase(b);
    b->hz = v ? v : b->fmt.nSamplesPerSec;
    return DS_OK;
}
static HRESULT WINAPI buf_stop(Buffer *p) {
    SilentBuffer *b = (SilentBuffer*)p;
    rebase(b);
    b->status = 0;
    return DS_OK;
}
static HRESULT WINAPI buf_unlock(Buffer *p,void *a,DWORD na,void *z,DWORD nz) { return DS_OK; }
static HRESULT WINAPI buf_restore(Buffer *p) { return DS_OK; }
static IDirectSoundBufferVtbl buffer_methods = {
    buf_query, buf_add, buf_release, buf_caps, buf_position, buf_format, buf_volume, buf_pan,
    buf_frequency, buf_status, buf_init, buf_lock, buf_play, buf_seek, buf_set_format,
    buf_set_volume, buf_set_pan, buf_set_frequency, buf_stop, buf_unlock, buf_restore
};

static HRESULT WINAPI dev_query(Device *p, REFIID iid, void **out) {
    return query(p,&((SilentDevice*)p)->refs,iid,&device_id,out);
}
static ULONG WINAPI dev_add(Device *p) { return InterlockedIncrement(&((SilentDevice*)p)->refs); }
static ULONG WINAPI dev_release(Device *p) {
    LONG n = InterlockedDecrement(&((SilentDevice*)p)->refs);
    if (!n) free(p);
    return n;
}
static HRESULT WINAPI dev_create(Device *p,LPCDSBUFFERDESC desc,Buffer **out,IUnknown *outer) {
    static const WAVEFORMATEX primary = {WAVE_FORMAT_PCM,2,22050,88200,4,16,0};
    SilentBuffer *b;
    DWORD size;
    HRESULT hr;
    if (!out) return DSERR_INVALIDPARAM;
    *out = NULL;
    if (!desc || desc->dwSize < sizeof(DSBUFFERDESC1)) return DSERR_INVALIDPARAM;
    if (outer) return CLASS_E_NOAGGREGATION;
    size = desc->dwFlags & DSBCAPS_PRIMARYBUFFER ? 65536 : desc->dwBufferBytes;
    if (!size || size > DSBSIZE_MAX) return DSERR_INVALIDPARAM;
    b = calloc(1,sizeof(*b));
    if (!b) return E_OUTOFMEMORY;
    b->api.lpVtbl = &buffer_methods;
    b->size = size;
    b->caps = (desc->dwFlags & ~DSBCAPS_LOCHARDWARE) | DSBCAPS_LOCSOFTWARE;
    hr = buf_set_format(&b->api,desc->lpwfxFormat ? desc->lpwfxFormat : &primary);
    if (FAILED(hr)) { free(b); return hr; }
    b->data = malloc(sizeof(Samples)+size);
    if (!b->data) { free(b); return E_OUTOFMEMORY; }
    b->refs = b->data->refs = 1;
    memset(b->data->bytes,b->fmt.wBitsPerSample == 8 ? 128 : 0,size);
    *out = &b->api;
    return DS_OK;
}
static HRESULT WINAPI dev_caps(Device *p,DSCAPS *c) {
    if (!c || c->dwSize < sizeof(*c)) return DSERR_INVALIDPARAM;
    memset(c,0,sizeof(*c));
    c->dwSize = sizeof(*c);
    c->dwFlags = DSCAPS_PRIMARYMONO | DSCAPS_PRIMARYSTEREO | DSCAPS_PRIMARY8BIT |
        DSCAPS_PRIMARY16BIT | DSCAPS_SECONDARYMONO | DSCAPS_SECONDARYSTEREO |
        DSCAPS_SECONDARY8BIT | DSCAPS_SECONDARY16BIT | DSCAPS_CONTINUOUSRATE;
    c->dwMinSecondarySampleRate = DSBFREQUENCY_MIN;
    c->dwMaxSecondarySampleRate = DSBFREQUENCY_MAX;
    c->dwPrimaryBuffers = 1;
    return DS_OK;
}
static HRESULT WINAPI dev_duplicate(Device *p,Buffer *src,Buffer **out) {
    SilentBuffer *b;
    if (!out) return DSERR_INVALIDPARAM;
    *out = NULL;
    if (!src || src->lpVtbl != &buffer_methods) return DSERR_INVALIDPARAM;
    b = malloc(sizeof(*b));
    if (!b) return E_OUTOFMEMORY;
    *b = *(SilentBuffer*)src;
    b->refs = 1;
    b->status = b->start = 0;
    InterlockedIncrement(&b->data->refs);
    *out = &b->api;
    return DS_OK;
}
static HRESULT WINAPI dev_level(Device *p,HWND hwnd,DWORD level) { return DS_OK; }
static HRESULT WINAPI dev_compact(Device *p) { return DS_OK; }
static HRESULT WINAPI dev_speakers(Device *p,DWORD *v) {
    if (!v) return DSERR_INVALIDPARAM;
    *v = ((SilentDevice*)p)->speakers;
    return DS_OK;
}
static HRESULT WINAPI dev_set_speakers(Device *p,DWORD v) { ((SilentDevice*)p)->speakers = v; return DS_OK; }
static HRESULT WINAPI dev_init(Device *p,LPCGUID id) { return DSERR_ALREADYINITIALIZED; }
static IDirectSoundVtbl device_methods = {
    dev_query, dev_add, dev_release, dev_create, dev_caps, dev_duplicate,
    dev_level, dev_compact, dev_speakers, dev_set_speakers, dev_init
};
HRESULT WINAPI game_DirectSoundCreate(GUID *id,void **out,IUnknown *outer) {
    SilentDevice *d;
    if (!out) return DSERR_INVALIDPARAM;
    *out = NULL;
    if (outer) return CLASS_E_NOAGGREGATION;
    d = calloc(1,sizeof(*d));
    if (!d) return E_OUTOFMEMORY;
    d->api.lpVtbl = &device_methods;
    d->refs = 1;
    d->speakers = DSSPEAKER_STEREO;
    *out = &d->api;
    fprintf(stderr,"[sound] silent DirectSound device\n");
    return DS_OK;
}
