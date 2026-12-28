// Diagnostic extension for the port's CA bridge. No test command buffers:
// draw/commit counters are the work of the host process.
typedef unsigned long Size;
typedef unsigned long long Time;
extern int dprintf(int, const char *, ...) __attribute__((format(printf,2,3)));
extern const char *getenv(const char *), *getprogname(void);
extern int strcmp(const char *,const char *);
extern void *dlopen(const char *,int), *dlsym(void *,const char *);
extern int dlclose(void *);
extern const char *dlerror(void);
extern Time dispatch_time(Time,long long);
extern void *dispatch_get_global_queue(long,unsigned long);
extern void dispatch_after_f(Time,void *,void *,void (*)(void *));
#define METAL "/System/Library/Frameworks/Metal.framework/Metal"
#define BUNDLE "/System/Library/Extensions/SweetMetal2.bundle/HotMetal2"
#define NOLOAD 0x12 /* Darwin RTLD_NOW | RTLD_NOLOAD */
#define LOG(fmt,...) dprintf(2,"PIPA CA: " fmt "\n", ##__VA_ARGS__)
typedef Size (*Metrics)(char *,Size);

#ifdef PIPA_CA_TIMING
// Keep only numerical totals. Do not log warning text or per-command traces.
static int is_counter(const char *row, Size n) {
    static const char *const keys[] = {
        "S c", "G commit-to-complete ", "T pipeline ", "J scheduled wait ",
        "J surface cache ", "J texpool ", "V cache "
    };
    for (Size k=0; k<sizeof(keys)/sizeof(keys[0]); ++k) {
        Size i=0;
        while (i<n && keys[k][i] && row[i]==keys[k][i]) ++i;
        if (!keys[k][i]) return 1;
    }
    return 0;
}
#endif

static void dump_telemetry(void *bundle, unsigned seconds) {
    Metrics telem = bundle ? (Metrics)dlsym(bundle, "native_bridge_metal_telemetry") : 0;
    if (!telem) return;
    char buf[8192];
    Size n = telem(buf, sizeof(buf));
    if (n >= sizeof(buf)) n = sizeof(buf) - 1;
    buf[n] = 0;
    LOG("=== TELEMETRY t=%u ===", seconds);
    Size i = 0;
    while (i < n) {
        Size start = i;
        while (i < n && buf[i] != '\n') i++;
        if (i > start) {
#ifdef PIPA_CA_TIMING
            if (is_counter(buf+start, i-start))
                dprintf(2, "PIPA MTL: %.*s\n", (int)(i-start), buf+start);
#else
            dprintf(2, "PIPA MTL: %.*s\n", (int)(i - start), buf + start);
#endif
        }
        if (i < n && buf[i] == '\n') i++;
    }
}

static void observe(unsigned seconds) {
#ifdef PIPA_CA_TIMING
    if (seconds % 10 == 0) {
        void *bundle=dlopen(BUNDLE,NOLOAD);
        dump_telemetry(bundle, seconds);
        if (bundle) dlclose(bundle);
        return;
    }
#endif
    void *metal=dlopen(METAL,NOLOAD);
    void *bundle=dlopen(BUNDLE,NOLOAD);
    char status[384]={0};
    Metrics metrics=bundle?(Metrics)dlsym(bundle,"native_bridge_metal_status"):0;
    if (metrics) metrics(status,sizeof(status));
    LOG("t=%u metal=%d plugin=%d metrics=%d %.300s",seconds,!!metal,!!bundle,!!metrics,status);
#ifndef PIPA_CA_TIMING
    if (bundle && (seconds==70 || seconds==100 || seconds==140)) dump_telemetry(bundle, seconds);
#endif
    if (bundle) dlclose(bundle);
    if (metal) dlclose(metal);
}

// Ask Metal only after observing the normal startup. Keep the device for
// this diagnostic run. Never create a queue or submit work from the probe.
static void request_device(void) {
    LOG("begin default device request");
    void *metal=dlopen(METAL,2);
    void *(*factory)(void)=metal?(void *(*)(void))dlsym(metal,"MTLCreateSystemDefaultDevice"):0;
    if (!factory) {
        const char *error=dlerror();
        LOG("factory unavailable %.200s",error?error:"unknown");
        return;
    }
    void *device=factory();
    const char *(*name)(void *)=(const char *(*)(void *))dlsym((void *)-2,"object_getClassName");
    LOG("factory result %s",device?(name?name(device):"present"):"nil");
}

static void tick(void *context) {
    unsigned seconds=(unsigned)(Size)context;
    observe(seconds);
    if (seconds==25) request_device();
}

__attribute__((constructor)) static void start(void) {
    const char *name=getprogname();
    if (!name || strcmp(name,"backboardd")) return;
    const char *noaccel=getenv("CA_NO_ACCEL"), *ogl=getenv("CA_ENABLE_OGL");
    LOG("start CA_NO_ACCEL=%.16s CA_ENABLE_OGL=%.16s",noaccel?noaccel:"unset",ogl?ogl:"unset");
    void *q=dispatch_get_global_queue(0,0);
    if (!q) return;
#ifdef PIPA_CA_TIMING
    // The marker uses seconds since injection. The kernel stats use a different origin.
    for (Size t=10; t<=300; t+=10)
        dispatch_after_f(dispatch_time(0,t*1000000000LL),q,(void *)t,tick);
    const unsigned times[]={3,12,25,55};
#else
    const unsigned times[]={3,12,25,30,40,55,70,100,140};
#endif
    for (Size i=0;i<sizeof(times)/sizeof(times[0]);i++)
        dispatch_after_f(dispatch_time(0,times[i]*1000000000LL),q,(void *)(Size)times[i],tick);
}
