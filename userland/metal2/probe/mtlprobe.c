// One-shot iOS 16 arm64 diagnostic. Runs in its own process, never in the compositor.
// Use only libSystem at launch so missing framework symbols can be logged.
extern void *dlopen(const char *, int), *dlsym(void *, const char *);
extern char *dlerror(void);
extern int dprintf(int, const char *, ...) __attribute__((format(printf,2,3)));
extern int open(const char *, int, ...), close(int), unlink(const char *), mkdir(const char *, unsigned short);
extern long write(int, const void *, unsigned long), read(int, void *, unsigned long);
#define LOG(...) dprintf(1, __VA_ARGS__)
#define BUNDLE "/System/Library/Extensions/SweetMetal2.bundle/HotMetal2"
#define FW(name) "/System/Library/Frameworks/" name ".framework/" name
#define CLIENTS "/var/local/mtl2-clients"
#define REPORT "/var/local/mtl2.log"
#define CREATE_EXCLUSIVE 0xa02 /* Darwin O_RDWR | O_CREAT | O_EXCL */
#define LOAD(handle, name, type) __typeof__((type)0) name = (type)dlsym(handle,#name); \
    if (!name) { LOG("missing %s %s\n", #name,dlerror()); return 2; }

typedef void *Id;
typedef Id (*Lookup)(const char *);
typedef Id (*Msg)(Id,Id);

static void *load(const char *path) {
    void *h = dlopen(path, 2); // RTLD_NOW
    if (!h) LOG("dlopen failed %s %s\n",path,dlerror());
    else LOG("loaded %s\n",path);
    return h;
}

static int probe(void) {
    void *metal=load(FW("Metal"));
    void *objc=load("/usr/lib/libobjc.A.dylib");
    void *io=load(FW("IOKit"));
    if (!io) io=load("/System/Library/Frameworks/IOKit.framework/Versions/A/IOKit");
    if (!metal || !objc || !io) return 1;
    LOAD(objc,objc_lookUpClass,Lookup)
    LOAD(objc,sel_registerName,Lookup)
    LOAD(objc,objc_msgSend,Msg)
    LOAD(objc,object_getClassName,const char *(*)(Id))
    LOAD(io,IOServiceMatching,Lookup)
    LOAD(io,IOServiceGetMatchingService,unsigned (*)(unsigned,Id))
    LOAD(metal,MTLCreateSystemDefaultDevice,Id (*)(void))
    Id dict=IOServiceMatching("IOAcceleratorES");
    unsigned port=dict ? IOServiceGetMatchingService(0,dict) : 0;
    LOG("IOAcceleratorES present=%d, calling Metal default factory\n",port!=0);
    Id device=MTLCreateSystemDefaultDevice();
    Id cls=objc_lookUpClass("SweetMTL2Device");
    LOG("factory device=%s plugin class=%d\n",device?object_getClassName(device):"nil",cls!=0);
    if (!device) {
        void *bundle=load(BUNDLE);
        if (!bundle) return 3;
        cls=objc_lookUpClass("SweetMTL2Device");
        LOG("direct load SweetMTL2Device=%d HotMTL2Device=%d\n",cls!=0,objc_lookUpClass("HotMTL2Device")!=0);
        if (!cls || !port) return 4;
        Id obj=objc_msgSend(cls,sel_registerName("alloc"));
        LOG("initializing plugin with accelerator port\n");
        typedef Id (*Init)(Id,Id,unsigned);
        Init init=(Init)dlsym(objc,"objc_msgSend");
        device=init(obj,sel_registerName("initWithAcceleratorPort:"),port);
        LOG("direct device=%s\n",device?object_getClassName(device):"nil");
        if (!device) {
            const char *(*err)(void)=dlsym(bundle,"nmb_last_error");
            const char *last=err?err():0;
            LOG("bridge error=%s\n",last?last:"none");
            return 5;
        }
    }
    Id queue=objc_msgSend(device,sel_registerName("newCommandQueue"));
    Id cmd=queue?objc_msgSend(queue,sel_registerName("commandBuffer")):0;
    LOG("queue=%d commandBuffer=%d\n",queue!=0,cmd!=0);
    if (!cmd) return 6;
    typedef void (*Action)(Id,Id);
    Action act=(Action)dlsym(objc,"objc_msgSend");
    act(cmd,sel_registerName("commit"));
    act(cmd,sel_registerName("waitUntilCompleted"));
    typedef unsigned long (*Status)(Id,Id);
    Status status=(Status)dlsym(objc,"objc_msgSend");
    unsigned long value=status(cmd,sel_registerName("status"));
    LOG("empty Metal command status=%lu (4 = completed)\n",value);
    return value==4?0:7;
}

int main(void) {
    mkdir("/var/local",0755);
    int fd=open(CLIENTS,CREATE_EXCLUSIVE,0600);
    if (fd>=0) {
        if (write(fd,"mtlprobe\n",9)!=9) {close(fd); unlink(CLIENTS); return 8;}
        close(fd);
    }
    int report=open(REPORT,CREATE_EXCLUSIVE,0600);
    LOG("start mtlprobe own allowlist=%d own log=%d\n",fd>=0,report>=0);
    int result=probe();
    if (fd>=0) unlink(CLIENTS);
    if (report>=0) {
        char buf[257];
        for (int i=0;i<16;i++) {
            long n=read(report,buf,sizeof(buf)-1);
            if (n<=0) break;
            buf[n]=0;
            LOG("%s",buf);
        }
        close(report);
        unlink(REPORT);
    }
    LOG("mtlprobe result=%d\n",result);
    return result;
}
