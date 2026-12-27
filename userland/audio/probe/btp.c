// Air audio diagnostic. A single process, no recording, no user content.
// Wait for the system's stereo Bluetooth route, then play a quiet WAV once.
#include <stdint.h>
#define RATE 48000
#define FRAMES (RATE * 2)
static uint8_t wave[44 + FRAMES * 2];
static void le(unsigned pos, unsigned value, unsigned n) {
    for (unsigned i=0; i<n; ++i) wave[pos+i]=(uint8_t)(value >> (8*i));
}
static void make_wave(void) {
    __builtin_memcpy(wave,"RIFF",4);
    le(4,sizeof(wave)-8,4);
    __builtin_memcpy(wave+8,"WAVEfmt ",8);
    le(16,16,4); le(20,1,2); le(22,1,2);
    le(24,RATE,4); le(28,2*RATE,4); le(32,2,2); le(34,16,2);
    __builtin_memcpy(wave+36,"data",4);
    le(40,2*FRAMES,4);
    // Two short 500 Hz pulses, peak below -24 dBFS, ramped at both ends.
    for (int i=0;i<FRAMES;i++) {
        int t=i%RATE;
        if (t<7200 || t>=31200) continue;
        int phase=t%96, gain=t-7200;
        if (gain>31200-t) gain=31200-t;
        if (gain>960) gain=960;
        int triangle=phase<48 ? phase-24 : 72-phase;
        le(44+2*i,(uint16_t)(triangle*80*gain/960),2);
    }
}
#ifdef HOST_WAVE
#include <stdio.h>
int main(void) { make_wave(); return fwrite(wave,1,sizeof(wave),stdout)!=sizeof(wave); }
#else
extern void *dlopen(const char *, int), *dlsym(void *, const char *);
extern int dprintf(int,const char *,...) __attribute__((format(printf,2,3)));
extern unsigned sleep(unsigned);
#define LOG(fmt,...) dprintf(1,"PIPA AUDIO: " fmt "\n", ##__VA_ARGS__)
typedef void *Obj;
typedef unsigned long Size;
static Obj (*cls)(const char *), (*sel)(const char *);
static Obj msg;
#define CALL(type,...) ((type (*)(Obj,Obj,##__VA_ARGS__))msg)
#define GET(obj,method) CALL(Obj)((obj),sel(method))
static Obj symbol(void *lib,const char *name) {
    Obj *p=dlsym(lib,name);
    return p ? *p : 0;
}
static int stereo(Obj session, Obj port) {
    Obj list=GET(GET(session,"currentRoute"),"outputs");
    Size count=CALL(Size)(list,sel("count"));
    for (Size i=0;i<count;i++) {
        Obj out=CALL(Obj,Size)(list,sel("objectAtIndex:"),i);
        Obj type=GET(out,"portType");
        if (CALL(_Bool,Obj)(type,sel("isEqualToString:"),port)) return 1;
    }
    return 0;
}
int main(void) {
    void *rt=dlopen("/usr/lib/libobjc.A.dylib",2);
    void *av=dlopen("/System/Library/Frameworks/AVFAudio.framework/AVFAudio",2);
    if (!rt || !av) { LOG("framework unavailable"); return 1; }
    cls=dlsym(rt,"objc_getClass"); sel=dlsym(rt,"sel_registerName"); msg=dlsym(rt,"objc_msgSend");
    Obj (*push)(void)=dlsym(rt,"objc_autoreleasePoolPush");
    void (*pop)(Obj)=dlsym(rt,"objc_autoreleasePoolPop");
    Obj category=symbol(av,"AVAudioSessionCategoryPlayback");
    Obj port=symbol(av,"AVAudioSessionPortBluetoothA2DP");
    if (!msg || !cls || !sel || !push || !pop || !category || !port) {
        LOG("required symbols missing"); return 2;
    }
    Obj pool=push();
    Obj session=GET(cls("AVAudioSession"),"sharedInstance");
    Obj error=0;
    // Mix with existing playback. Do not force a route or change volume.
    if (!CALL(_Bool,Obj,Size,Obj *)(session,sel("setCategory:withOptions:error:"),category,1,&error)) {
        LOG("category error %ld",CALL(long)(error,sel("code"))); pop(pool); return 3;
    }
    int result=4;
    for (unsigned i=0; i<60; ++i) {
        Obj step=push();
        int connected=stereo(session,port);
        pop(step);
        if (i%10==0 || connected) LOG("elapsed %u stereo %d", i*3,connected);
        if (!connected) { sleep(3); continue; }
        make_wave();
        Obj data=CALL(Obj,void *,Size)(cls("NSData"),sel("dataWithBytes:length:"),wave,sizeof(wave));
        Obj player=CALL(Obj,Obj,Obj *)(GET(cls("AVAudioPlayer"),"alloc"),sel("initWithData:error:"),data,&error);
        if (!player) {
            LOG("player error %ld",CALL(long)(error,sel("code"))); result=5; break;
        }
        _Bool ready=CALL(_Bool)(player,sel("prepareToPlay"));
        _Bool played=ready && stereo(session,port) && CALL(_Bool)(player,sel("play"));
        LOG("prepared %d started %d",ready,played);
        if (played) {
            sleep(1);
            LOG("playing %d stereo %d",CALL(_Bool)(player,sel("isPlaying")),stereo(session,port));
            sleep(2);
        }
        CALL(void)(player,sel("stop"));
        CALL(void)(player,sel("release"));
        result=played ? 0 : 6;
        break;
    }
    LOG("finished %d",result);
    pop(pool);
    return result;
}
#endif
