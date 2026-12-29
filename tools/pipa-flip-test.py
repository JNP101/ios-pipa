#!/usr/bin/env python3
"""Run the Air Flip decision path with fake display hardware, plus log regressions."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import os
import runpy
import subprocess
import sys
import tempfile

tools = Path(__file__).resolve().parent
cpp = 'iokit/Kernel/arm/SweetFramebuffer.cpp'
with tempfile.TemporaryDirectory() as tmp:
    subprocess.run([sys.executable, tools / 'xnu-series-file.py', tmp, cpp], check=True)
    s = (Path(tmp) / Path(cpp).name).read_text()

# Extract the original decisions, including loop control, from the kernel code.
intervals = s[s.index('struct AirIntervals {'):s.index('};', s.index('struct AirIntervals {'))+2]
start = s.index('bool fullCover = fFlipCount')
step = s[start:s.index('\n\t}\n}\n\n/* (xnu 0159) with fLock held', start)]
mock = r"""
#include <cstdint>
#include <cassert>
#include <cstring>
#include <cstdio>
constexpr int SWEET_FB_LAYERS=4, SWEET_FB_SWAP_REC_SIZE=16;
enum {SWEET_SCAN_FREE, SWEET_SCAN_CPU, SWEET_SCAN_READY, BRIDGE};
static void absolutetime_to_nanoseconds(uint64_t t, uint64_t *out) { *out=t; }
""" + intervals + r"""
struct Surface { uint32_t id; };
struct Panel {
    int fFlipCount=3,fFlipPending=-1,fFlipFront=0;
    int fFlipOwner[3]={}, fFlipPA[3]={10,11,12}, fFlipVA[3]={10,11,12};
    int fFlipStride=7232,fFrontStride=7200,fRowBytes=7200,fPixels=10,fDraw=0,fDrawRow=0;
    uint32_t fFlipMark[3]={},fFlipSeq[3]={};
    Surface spare{77}, *fFlipSurf[3]={&spare,&spare,&spare};
    uint8_t fPending[16]{}, rec[16]{}, *fAirSnap=fPending;
    uint32_t fV2BusyRetries=0,recV2Fence=3,producer=1,fPendingV2Fence=3,fScalePending=1;
    int fStatBusy=0,fStatV2Waits=0,fStatFlipWaits=0,fStatFlips=0,fStatGPU=0,fStatShown=0;
    int fGpuBlitState=1,fNoTarget=0,fNoSubmit=0,fNoLatch=0;
    bool fDirty=false,fPresentWanted=false,fPowerOff=false,fLightWanted=false;
    bool fScanReady=true,fAdaptive=false,fSmooth=true,fRefinePending=false,fLock=false;
    bool complete=true,accept=true,busy=false,replace=false;
    int paints=0, settleAfter=-1;
    uint64_t now=1,fStatCopy=0,fStatCopyMost=0,fStatsAbs=1;
    AirIntervals fRequests{};
    bool coversDisplay(void*) {return complete;}
    uint32_t get32(void*,int) {return 1;}
    bool sweet_gpu_v2_fence_ready(int) {return true;}
    bool sweet_touch_boost_active() {return false;}
    bool sweet_gpu_surface_ready(int,void*,int) {return !busy;}
    void IODelay(int us) {assert(!fLock); now+=1000*us;}
    void IOLockLock(bool &l) {assert(!l); l=true;}
    void IOLockUnlock(bool &l) {assert(l); l=false;}
    void apollo_backlight_fade(bool,bool) {}
    uint64_t mach_absolute_time() {return now;}
    void settleFlip() {
        assert(fLock);
        if (fFlipPending>=0 && settleAfter>=0 && settleAfter--==0) {
            fFlipFront=fFlipPending;
            fFlipPending=-1;
        }
    }
    bool sweet_flip(int addr,int stride) {
        assert(fLock && fFlipPending<0 && addr!=fFlipPA[fFlipFront] && stride==7232);
        return accept;
    }
    bool present(void*,bool,int,int,int target,bool *used) {
        assert(!fLock);
        if (complete && fFlipCount==3 && fAirSnap)
            assert(target>=0 && target!=fFlipFront && target!=fFlipPending && fFlipOwner[target]==SWEET_SCAN_CPU);
        if (replace) {fDirty=true; fPending[0]=97; fPendingV2Fence=42;}
        ++paints;
        *used=true;
        return !busy;
    }
    void attempt() {
        fLock=false;
        fDirty=fPresentWanted=false;
        do {
""" + step + r"""
        } while (false);
        assert(fLock);
        for (int owner:fFlipOwner) assert(owner!=SWEET_SCAN_CPU);
    }
};
int main() {
    AirIntervals a{};
    uint64_t t=1;
    a.record(t);
    for (uint64_t ns: {11999999ULL,12000000ULL,20999999ULL,21000000ULL,
                       29999999ULL,30000000ULL,44999999ULL,45000000ULL}) a.record(t+=ns);
    assert(a.bins[0]==1 && a.bins[1]==2 && a.bins[2]==2 && a.bins[3]==2 && a.bins[4]==1);
    a.last=0; a.record(t+9000000000ULL); assert(a.bins[4]==1);
    Panel ok;
    ok.attempt();
    assert(ok.fStatShown==1 && ok.fStatGPU==1 && ok.fFlipPending==1);
    ok.settleAfter=2; ok.now+=16000000; ok.attempt();
    assert(ok.fStatShown==2 && ok.fStatFlipWaits==1 && ok.fRequests.bins[1]==1);
    Panel full;
    full.fFlipPending=1; full.fFlipOwner[2]=BRIDGE; full.attempt();
    assert(full.fNoTarget==1 && !full.paints && full.fDirty && !full.fStatShown && !full.fPresentWanted);
    full.settleAfter=0; full.attempt(); assert(full.fFlipPending==0 && full.paints==1);
    Panel stuck;
    stuck.fFlipPending=1; stuck.replace=true; stuck.attempt();
    assert(stuck.fNoLatch==1 && !stuck.fStatShown && stuck.fDirty && !stuck.fPresentWanted);
    assert(stuck.fPending[0]==97 && stuck.fPendingV2Fence==42 && stuck.fFlipPending==1);
    Panel denied;
    denied.accept=false; denied.attempt();
    assert(denied.fNoSubmit==1 && !denied.fStatShown && denied.fDirty && !denied.fRequests.last);
    Panel busy;
    busy.busy=true; busy.attempt(); assert(busy.fStatBusy==1 && busy.fPresentWanted && busy.fDirty);
    Panel ready;
    ready.fFlipOwner[2]=SWEET_SCAN_READY; ready.fFlipMark[2]=1; ready.attempt();
    assert(ready.fStatGPU==1 && ready.fFlipPending==2 && !ready.paints);
    Panel legacy;
    legacy.fAirSnap=nullptr; legacy.fFlipCount=0; legacy.attempt();
    assert(legacy.paints==1 && legacy.fStatShown==1 && !legacy.fStatFlips);
    puts("Air interval and buffer ownership checks passed");
}
"""
with tempfile.TemporaryDirectory() as tmp:
    binary = Path(tmp) / "check"
    subprocess.run([os.environ.get('CXX', 'clang++'), '-x', 'c++', '-std=c++17',
                    '-include', 'initializer_list', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', '-O1', '-', '-o', binary],
                   input=mock.encode(), check=True)
    subprocess.run([binary], check=True, timeout=10)

reports = runpy.run_path(str(tools / 'pipa-report.py'))
report = reports['air_report']
data = """SWEET FB: 10.0 s: iOS gave 400 frames (40.0 a second), 399 reached the panel (39.9 a second), 0 waited for the GPU; the copy 6.0 ms on average, 18.6 at most
SWEET FB: Air gaps ms 12/21/30/45 in 1/2/3/4/5 out 5/4/3/2/1 noTarget 1 latchTimeout 2 rejected 3
SWEET FB: Air gpu2d 61 render 3000 blit 1000 us races 0 v2waits 0
SWEET FB: 399 page flips, 398 of them frames the GPU scaled (1 frames waited for the last flip to be taken)
PIPA MTL: J texpool hit=5 miss=5 live=2/22MB
"""
out = StringIO()
with redirect_stdout(out):
    report(data*2 + 'SWEET FB: Air gpu2d 121 render 16000 blit 1200 us races 0 v2waits 0\n')
    report('')
for expected in ['fps=39.90', 'rejected=6', 'requests=798 GPU_scaled=796', 'over_16.67ms=1',
                 'p95_combined_ms=17.20', 'Texture pool hit=5 miss=5 hit_rate=50.0% live=2 size_MiB=22', '30..<45=8']:
    assert expected in out.getvalue(), expected
out_ev = StringIO()
with redirect_stdout(out_ev):
    report(data.replace('miss=5 live=2/22MB', 'miss=5 ev=12 live=2/22MB'))
assert 'Texture pool hit=5 miss=5 evictions=12 hit_rate=50.0% live=2 size_MiB=22' in out_ev.getvalue()
print("Air report checks passed")


def snapshot(t, n):
    return f"""PIPA CA: === TELEMETRY t={t} ===
PIPA MTL: S c{n}/0 d{n} p8 x2 R{2*n} D{10*n}
PIPA MTL: T pipeline n=7 total={n}ms max=1ms
PIPA MTL: G commit-to-complete n={n} total={17*n}ms max=19ms mean=17000us
PIPA MTL: J scheduled wait n={n} total=1ms max=0ms
PIPA MTL: J texpool hit={n} miss=1 live=1/1MB
PIPA MTL: V cache hit9 miss2 wr2
"""


log = snapshot(10, 10) + snapshot(20, 20) + snapshot(30, 20) + snapshot(40, 5)
out = StringIO()
with redirect_stdout(out):
    reports['metal_timing'](log + log + snapshot(50, 9).split('V cache')[0])
assert out.getvalue().count("avg_callback_ms=17.00") == 2
assert out.getvalue().count("new_pipelines=0 creation_ms=10") == 2
assert len(out.getvalue().splitlines()) == 2
print("Metal interval, idle, reset and truncation checks passed")

# A missing line must not borrow the next window's data. Marker time is
# relative to the CA probe and can be absent or cross an interval boundary.
first = data.split('SWEET FB: Air gaps')[0]
stream = first.replace('400 frames', '100 frames') + snapshot(70, 20) + first
stream += snapshot(80, 25) + snapshot(90, 30) + data + first
out = StringIO()
with redirect_stdout(out):
    reports['pacing_timing'](stream)
rows = [s for s in out.getvalue().splitlines() if s.startswith('FB window=')]
assert len(rows) == 3
assert 'Motion windows containing Metal markers=2/3' in out.getvalue()
assert 'window=2 input_fps=40.0 request_fps=? probe_markers_s=70' in rows[0]
assert 'request_fps=39.9 gaps_30..<45ms_in/out=4/2 gaps_>=45ms_in/out=5/1' in rows[1]
assert rows[1].endswith('probe_markers_s=80,90')
assert rows[2].endswith('request_fps=? probe_markers_s=-')
print("Framebuffer rates, missing counters and probe coverage checks passed")
out = StringIO()
with redirect_stdout(out):
    reports['pacing_timing']("PIPA CA: Air GMEM min=4 applied=1 preset=0\n"
                             "PIPA CA: Air GMEM check t=3 match=1\n"
                             "PIPA CA: Air GMEM check t=55 match=0\n")
    reports['metal_timing'](snapshot(10, 5).replace(' D50\n', ' D50 F3 M3705k\n') +
                            snapshot(20, 10).replace(' D100\n', ' D100 F7 M3705k\n') +
                            snapshot(30, 15))
lines = out.getvalue().splitlines()
assert lines[:3] == ['GMEM requested_min_draws=4 applied=1 preset=0',
                     'GMEM environment t=3s match=1', 'GMEM environment t=55s match=0']
assert 'draws_per_pass=5.00 large_passes=4' in lines[3]
assert lines[4].endswith('draws_per_pass=5.00')
print("GMEM setting and optional render workload checks passed")

quiet = first.replace('400 frames', '1 frames')
busy = "SWEET TOP: 10 s: 230 threads; SpringBoard/#999 89% other/thread 1%\n"
out = StringIO()
with redirect_stdout(out):
    reports['pacing_timing'](snapshot(300, 6) + quiet + busy + quiet + busy.replace('89%', '79%') +
                             quiet + busy + busy + data + busy)
assert 'No probe markers during motion' in out.getvalue()
assert 'adjacent_top_reports=1 leading_thread_pct_of_one_core=89..89' in out.getvalue()
assert '#999' not in out.getvalue()
print('Late motion and quiet-window SpringBoard load checks passed')
