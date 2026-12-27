// Secondary Vulkan compute queue for pipa. Reuse the recorded dispatch
// and both buffers. Any error stops this worker, leaving CPU presentation.
#define VK_NO_PROTOTYPES
#include <vulkan/vulkan_core.h>
#include "air_spv.h"
#ifdef __APPLE__
#include "ca_status.c"
extern int usleep(unsigned);
extern int memcmp(const void *, const void *, size_t);
#define VKLIB "/System/Library/Extensions/SweetMetal2.bundle/libvulkan_freedreno.dylib"
#else
#include <stdio.h>
#include <stdlib.h>
#include <dlfcn.h>
#define LOG(fmt, ...) fprintf(stderr, fmt "\n", ##__VA_ARGS__)
#define VKLIB "libvulkan.so.1"
#endif
#define IN_BYTES (1540u * 2464 * 4)
#define OUT_BYTES (1800u * 2880 * 4)
#define REQUIRE(cond)                                                                                        \
    do {                                                                                                     \
        if (!(cond)) {                                                                                       \
            LOG("scale unavailable: %s at %d", #cond, __LINE__);                                             \
            return 0;                                                                                        \
        }                                                                                                    \
    } while (0)
#define OK(call)                                                                                             \
    do {                                                                                                     \
        VkResult rc = (call);                                                                                \
        if (rc != VK_SUCCESS) {                                                                              \
            LOG("scale Vulkan error %d line %d", rc, __LINE__);                                              \
            return 0;                                                                                        \
        }                                                                                                    \
    } while (0)
static VkInstance inst;
static VkDevice dev;
static VkQueue queue;
static VkCommandBuffer cb;
static VkFence fence;
static VkPhysicalDeviceMemoryProperties props;
static VkBuffer buffers[2];
static VkDeviceMemory mem[2];
static void *pixels[2];
static PFN_vkGetInstanceProcAddr get;
static PFN_vkGetDeviceProcAddr fn;
#define IF(N)                                                                                                \
    PFN_##N N = (PFN_##N)get(inst, #N);                                                                      \
    REQUIRE(N)
#define DF(N)                                                                                                \
    PFN_##N N = (PFN_##N)fn(dev, #N);                                                                        \
    REQUIRE(N)
static int make_buffer(unsigned i, unsigned bytes) {
    DF(vkCreateBuffer);
    DF(vkGetBufferMemoryRequirements);
    DF(vkAllocateMemory);
    DF(vkBindBufferMemory);
    DF(vkMapMemory);
    VkBufferCreateInfo info = {.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO,
                               .size = bytes,
                               .usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT};
    OK(vkCreateBuffer(dev, &info, NULL, &buffers[i]));
    VkMemoryRequirements mr;
    vkGetBufferMemoryRequirements(dev, buffers[i], &mr);
    unsigned bits = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    unsigned type = 0;
    while (type < props.memoryTypeCount &&
           (!(mr.memoryTypeBits & (1u << type)) || (props.memoryTypes[type].propertyFlags & bits) != bits))
        type++;
    REQUIRE(type < props.memoryTypeCount);
    VkMemoryAllocateInfo ai = {
        .sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, .allocationSize = mr.size, .memoryTypeIndex = type};
    OK(vkAllocateMemory(dev, &ai, NULL, &mem[i]));
    OK(vkBindBufferMemory(dev, buffers[i], mem[i], 0));
    OK(vkMapMemory(dev, mem[i], 0, VK_WHOLE_SIZE, 0, &pixels[i]));
    return 1;
}

static int setup(void) {
    void *lib = dlopen(VKLIB, 2);
    if (!lib) {
        LOG("scale loader %s", dlerror());
        return 0;
    }
    get = (PFN_vkGetInstanceProcAddr)dlsym(lib, "vkGetInstanceProcAddr");
    REQUIRE(get);
    IF(vkCreateInstance);
    VkApplicationInfo app = {.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO,
                             .pApplicationName = "PipaAir",
                             .apiVersion = VK_API_VERSION_1_1};
    VkInstanceCreateInfo ici = {.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo = &app};
    OK(vkCreateInstance(&ici, NULL, &inst));
    IF(vkEnumeratePhysicalDevices);
    IF(vkGetPhysicalDeviceMemoryProperties);
    IF(vkGetPhysicalDeviceQueueFamilyProperties);
    IF(vkGetPhysicalDeviceProperties);
    IF(vkCreateDevice);
    uint32_t n = 1;
    VkPhysicalDevice gpu;
    VkResult rc = vkEnumeratePhysicalDevices(inst, &n, &gpu);
    REQUIRE(n && (rc == VK_SUCCESS || rc == VK_INCOMPLETE));
    VkPhysicalDeviceProperties prop;
    vkGetPhysicalDeviceProperties(gpu, &prop);
    LOG("scale device %s", prop.deviceName);
    REQUIRE(prop.limits.maxStorageBufferRange >= OUT_BYTES);
    vkGetPhysicalDeviceMemoryProperties(gpu, &props);
    n = 1;
    VkQueueFamilyProperties family;
    vkGetPhysicalDeviceQueueFamilyProperties(gpu, &n, &family);
    REQUIRE(n && (family.queueFlags & VK_QUEUE_COMPUTE_BIT));
    float priority = 0.5f;
    VkDeviceQueueCreateInfo qi = {
        .sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO, .queueCount = 1, .pQueuePriorities = &priority};
    VkDeviceCreateInfo di = {
        .sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, .queueCreateInfoCount = 1, .pQueueCreateInfos = &qi};
    OK(vkCreateDevice(gpu, &di, NULL, &dev));
    fn = (PFN_vkGetDeviceProcAddr)get(inst, "vkGetDeviceProcAddr");
    REQUIRE(fn);
    DF(vkGetDeviceQueue);
    vkGetDeviceQueue(dev, 0, 0, &queue);
    REQUIRE(queue && make_buffer(0, IN_BYTES) && make_buffer(1, OUT_BYTES));
    DF(vkCreateShaderModule);
    DF(vkCreateDescriptorSetLayout);
    DF(vkCreatePipelineLayout);
    DF(vkCreateComputePipelines);
    DF(vkCreateDescriptorPool);
    DF(vkAllocateDescriptorSets);
    DF(vkUpdateDescriptorSets);
    DF(vkCreateCommandPool);
    DF(vkAllocateCommandBuffers);
    DF(vkBeginCommandBuffer);
    DF(vkCmdBindPipeline);
    DF(vkCmdBindDescriptorSets);
    DF(vkCmdDispatch);
    DF(vkEndCommandBuffer);
    DF(vkCreateFence);
    DF(vkCmdPipelineBarrier);
    VkShaderModuleCreateInfo sm = {
        .sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, .codeSize = sizeof(air_spv), .pCode = air_spv};
    VkShaderModule mod;
    OK(vkCreateShaderModule(dev, &sm, NULL, &mod));
    VkDescriptorSetLayoutBinding bindings[2];
    for (unsigned i = 0; i < 2; i++)
        bindings[i] = (VkDescriptorSetLayoutBinding){i, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1,
                                                     VK_SHADER_STAGE_COMPUTE_BIT, NULL};
    VkDescriptorSetLayoutCreateInfo li = {.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO,
                                          .bindingCount = 2,
                                          .pBindings = bindings};
    VkDescriptorSetLayout layout;
    OK(vkCreateDescriptorSetLayout(dev, &li, NULL, &layout));
    VkPipelineLayoutCreateInfo pi = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO, .setLayoutCount = 1, .pSetLayouts = &layout};
    VkPipelineLayout pl;
    OK(vkCreatePipelineLayout(dev, &pi, NULL, &pl));
    VkComputePipelineCreateInfo ci = {.sType = VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO,
                                      .layout = pl,
                                      .stage = {.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
                                                .stage = VK_SHADER_STAGE_COMPUTE_BIT,
                                                .module = mod,
                                                .pName = "main"}};
    VkPipeline pipeline;
    OK(vkCreateComputePipelines(dev, VK_NULL_HANDLE, 1, &ci, NULL, &pipeline));
    VkDescriptorPoolSize poolsize = {VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 2};
    VkDescriptorPoolCreateInfo dp = {.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
                                     .maxSets = 1,
                                     .poolSizeCount = 1,
                                     .pPoolSizes = &poolsize};
    VkDescriptorPool pool;
    OK(vkCreateDescriptorPool(dev, &dp, NULL, &pool));
    VkDescriptorSetAllocateInfo ds = {.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
                                      .descriptorPool = pool,
                                      .descriptorSetCount = 1,
                                      .pSetLayouts = &layout};
    VkDescriptorSet set;
    OK(vkAllocateDescriptorSets(dev, &ds, &set));
    VkDescriptorBufferInfo bi[2];
    VkWriteDescriptorSet wr[2];
    for (unsigned i = 0; i < 2; i++) {
        bi[i] = (VkDescriptorBufferInfo){buffers[i], 0, VK_WHOLE_SIZE};
        wr[i] = (VkWriteDescriptorSet){.sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET,
                                       .dstSet = set,
                                       .dstBinding = i,
                                       .descriptorCount = 1,
                                       .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
                                       .pBufferInfo = &bi[i]};
    }
    vkUpdateDescriptorSets(dev, 2, wr, 0, NULL);
    VkCommandPoolCreateInfo cp = {.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
    VkCommandPool commands;
    OK(vkCreateCommandPool(dev, &cp, NULL, &commands));
    VkCommandBufferAllocateInfo ca = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
                                      .commandPool = commands,
                                      .commandBufferCount = 1};
    OK(vkAllocateCommandBuffers(dev, &ca, &cb));
    VkCommandBufferBeginInfo begin = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
    OK(vkBeginCommandBuffer(cb, &begin));
    VkMemoryBarrier mb = {.sType = VK_STRUCTURE_TYPE_MEMORY_BARRIER,
                          .srcAccessMask = VK_ACCESS_HOST_WRITE_BIT,
                          .dstAccessMask = VK_ACCESS_SHADER_READ_BIT};
    vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_HOST_BIT, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, 0, 1, &mb, 0,
                         NULL, 0, NULL);
    vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pipeline);
    vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pl, 0, 1, &set, 0, NULL);
    vkCmdDispatch(cb, (1800 + 15) / 16, 2880 / 8, 1);
    mb.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT;
    mb.dstAccessMask = VK_ACCESS_HOST_READ_BIT;
    vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, VK_PIPELINE_STAGE_HOST_BIT, 0, 1, &mb, 0,
                         NULL, 0, NULL);
    OK(vkEndCommandBuffer(cb));
    VkFenceCreateInfo fi = {.sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};
    OK(vkCreateFence(dev, &fi, NULL, &fence));
    return 1;
}
static int run(void) {
    DF(vkResetFences);
    DF(vkQueueSubmit);
    DF(vkWaitForFences);
    OK(vkResetFences(dev, 1, &fence));
    VkSubmitInfo submit = {
        .sType = VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &cb};
    OK(vkQueueSubmit(queue, 1, &submit, fence));
    OK(vkWaitForFences(dev, 1, &fence, VK_TRUE, 500000000ULL));
    return 1;
}
// Reference is evaluated byte by byte to test packed arithmetic, including
// carries, edges, padded workgroups and repeated reuse of the same buffers.
static uint32_t ref(const uint32_t *p, unsigned x, unsigned y) {
    unsigned a = x * 77 / 90, b = y * 77 / 90, dx = a < 1539, dy = b < 2463 ? 1540 : 0;
    unsigned u = x * 77 % 90 * 256 / 90, v = y * 77 % 90 * 256 / 90;
    p += b * 1540 + a;
    uint32_t out = 0;
    for (unsigned k = 0; k < 32; k += 8) {
        unsigned l = (((p[0] >> k) & 255) * (256 - v) + ((p[dy] >> k) & 255) * v) >> 8;
        unsigned r = (((p[dx] >> k) & 255) * (256 - v) + ((p[dy + dx] >> k) & 255) * v) >> 8;
        out |= ((l * (256 - u) + r * u) >> 8) << k;
    }
    return out;
}
static int test(unsigned stride, unsigned seed) {
    uint32_t *src = pixels[0], *dst = pixels[1];
    for (unsigned i = 0; i < IN_BYTES / 4; i++)
        src[i] = (i * 2654435761u) ^ (seed + i / 1540);
    REQUIRE(run());
    for (unsigned y = 0;; y = (y + stride > 2879 ? 2879 : y + stride)) {
        for (unsigned x = 0;; x = (x + stride > 1799 ? 1799 : x + stride)) {
            if (dst[y * 1800 + x] != ref(src, x, y)) {
                LOG("scale mismatch at %u,%u", x, y);
                return 0;
            }
            if (x == 1799)
                break;
        }
        if (y == 2879)
            break;
    }
    return 1;
}
#ifndef __APPLE__
int main(void) {
    if (!setup() || !test(1, 0xabcdef01u) || !test(1, 0x98765432u))
        return 1;
    LOG("PASS: 10368000 BGRA pixels, including edges");
    return 0;
}
#else
typedef int (*Method)(unsigned, unsigned, const uint64_t *, unsigned, const void *, size_t, uint64_t *,
                      unsigned *, void *, size_t *);
static void worker(void *unused) {
    (void)unused;
    void *io = dlopen("/System/Library/Frameworks/IOKit.framework/IOKit", 2);
    if (!io) {
        LOG("scale IOKit unavailable");
        return;
    }
    void *(*match)(const char *) = dlsym(io, "IOServiceMatching");
    unsigned (*find)(unsigned, void *) = dlsym(io, "IOServiceGetMatchingService");
    int (*openService)(unsigned, unsigned, unsigned, unsigned *) = dlsym(io, "IOServiceOpen");
    int (*release)(unsigned) = dlsym(io, "IOObjectRelease");
    int (*closeService)(unsigned) = dlsym(io, "IOServiceClose");
    unsigned *task = dlsym((void *)-2, "mach_task_self_");
    Method call = dlsym(io, "IOConnectCallMethod");
    if (!task || !match || !find || !openService || !call || !release || !closeService) {
        LOG("scale IOKit symbols missing");
        return;
    }
    unsigned service = find(0, match("AppleCLCD")), conn = 0;
    if (!service) {
        LOG("scale display not found");
        return;
    }
    int err = openService(service, *task, 0, &conn);
    release(service);
    if (err || !conn) {
        LOG("scale display open %#x", err);
        return;
    }
    if (!setup() || !test(79, 0xab12cd34u)) {
        LOG("scale disabled after self-test");
        closeService(conn);
        return;
    }
    LOG("scale bilinear self-test passed");
    unsigned misses = 0, frames = 0;
    for (;;) {
        size_t len = IN_BYTES;
        unsigned count = 1;
        uint64_t ticket = 0;
        err = call(conn, 201, NULL, 0, NULL, 0, &ticket, &count, pixels[0], &len);
        if ((unsigned)err == 0xe00002d8u) { // kIOReturnNotReady, no frame pending
            usleep(1000);
            continue;
        }
        if (err || len != IN_BYTES || count != 1) {
            LOG("scale fetch %#x bytes=%lu count=%u", err, len, count);
            break;
        }
        if (!run())
            break;
        err = call(conn, 202, &ticket, 1, pixels[1], OUT_BYTES, NULL, NULL, NULL, NULL);
        if (err) {
            if (++misses == 1)
                LOG("scale return %#x", err);
            if (misses >= 6)
                break;
        } else {
            misses = 0;
            if (!(frames++ % 120))
                LOG("scale accepted %u", frames);
        }
    }
    LOG("scale stopped after %u frames", frames);
    closeService(conn);
}
__attribute__((constructor)) static void scale_start(void) {
    const char *name = getprogname();
    if (!name || strcmp(name, "backboardd"))
        return;
    void *q = dispatch_get_global_queue(0, 0);
    if (q)
        dispatch_after_f(dispatch_time(0, 12000000000LL), q, NULL, worker);
}
#endif
