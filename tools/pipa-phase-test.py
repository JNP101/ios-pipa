#!/usr/bin/env python3
"""Host tests for the Air Phase display scheduler and BT channel tracking."""
from pathlib import Path
import runpy
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
sections = runpy.run_path(str(root / 'tools/validate-repo.py'))['file_sections']
tmp = tempfile.TemporaryDirectory()
d = Path(tmp.name)
for patch in sorted((root/'xnu/patches').glob('*.patch')):
    if int(patch.name[:4]) > 179:
        break
    for rel, _, section in sections(patch.read_text(errors='surrogateescape')):
        if rel.endswith(('/SweetFramebuffer.cpp', '/sweet_bt.c')):
            subprocess.run(['patch', '-p1', '-s', '-f'], cwd=d,
                           input=section.encode(), check=True)

s=(d/'bsd/dev/sweet_bt.c').read_text()
code=s[s.index('struct pipa_avdtp {'):s.index('static void bt_control_worker(void *unused')]
(d/'test.c').write_text('''
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
static unsigned bt_le16(const uint8_t *p) {return p[0]+256*p[1];}
''' + code + '''
int main(void) {
 struct pipa_avdtp a={0};
 uint8_t req[17]={2,1,32,12,0,8,0,1,0,2,1,4,0,25,0,64,0};
 uint8_t res[21]={2,1,32,16,0,12,0,1,0,3,1,8,0,90,0,64,0,0,0,0,0};
 uint8_t media[21]={2,1,32,16,0,12,0,91,0,128};
 for(int n=0;n<17;n++) pipa_audio_acl(&a,req,n,true);
 assert(!a.identifier);
 pipa_audio_acl(&a,req,17,true);
 pipa_audio_acl(&a,res,21,true);
 assert(!a.signal);
 pipa_audio_acl(&a,res,21,false);
 assert(a.signal==90);
 req[10]=2; req[15]=91;
 pipa_audio_acl(&a,req,17,false);
 res[10]=2;res[15]=91;res[17]=1;
 pipa_audio_acl(&a,res,21,true);
 assert(!a.media);
 res[17]=0;
 pipa_audio_acl(&a,res,21,true);
 assert(a.media==91);
 media[2]=16;
 pipa_audio_acl(&a,media,21,true);
 media[2]=32;
 pipa_audio_acl(&a,media,21,false);
 assert(!a.packets);
 pipa_audio_acl(&a,media,21,true);
 assert(a.packets==1);
 for(unsigned i=0;i<65536;i++) {
  uint8_t p[21]={2,1,32,16,0,12,0,1,0,3,1,8,0,90,0,64,0,0,0,0,0};
  p[11]=i;p[12]=i>>8;
  for(unsigned n=0;n<22;++n) pipa_audio_acl(&a,p,n,true);
 }
 puts("ACL bounds and state checks passed");
}''')
s=(d/'iokit/Kernel/arm/SweetFramebuffer.cpp').read_text()
code=s[s.index('void\nAppleCLCD::alignAir(void)'):s.index('/* false: not shown, a surface')]
(d/'phase.cpp').write_text('''
#include <stdint.h>
#include <stdio.h>
#include <assert.h>
uint64_t tick=0,overshoot=0;
uint32_t regs[1024],*fPipaIntf=regs;
unsigned fSyncs=0,fLate=0,fPhaseMiss=0,fPhaseHits=0;
uint64_t fPhaseAnchor=0,fPhasePeriod=8333333,fPhaseOffset=7200000;
uint32_t fPhaseLeft=0,fPhaseRight=0;
unsigned fScaleLock,THREAD_UNINT,NSEC_PER_MSEC=1000000;
uint64_t mach_absolute_time(){return tick;}
void clock_interval_to_deadline(int i,unsigned unit,uint64_t *end){*end=tick+i*unit;}
bool run=true;
void advance(uint64_t dt){tick+=dt;if(run)regs[0xac/4]=regs[0x8ac/4]=tick/fPhasePeriod;}
void IODelay(int t){advance(t*1000);}
void IOLockLock(unsigned){}
void IOLockUnlock(unsigned){}
void IOLockSleepDeadline(unsigned,uint64_t*,uint64_t deadline,unsigned){advance(deadline-tick+overshoot);}
struct AppleCLCD {void alignAir();};
''' + code + '''
int main(){
 AppleCLCD fb;
 for(int i=0;i<5000;i++){
  advance(15000000+(i*87193ULL)%27000000);
  auto start=tick;unsigned hits=fPhaseHits;
  fb.alignAir();
  assert(tick-start<=10100000);
  if(fPhaseHits>hits)assert(tick%fPhasePeriod>=7200000 && tick%fPhasePeriod<=7300000);
 }
 printf("simulated hits %u reanchors %u misses %u\\n",fPhaseHits,fSyncs,fPhaseMiss);
 assert(fPhaseHits>3000);
 overshoot=3000000;
 for(int i=0;i<3;i++){advance(1000000);fb.alignAir();}
 assert(fPhaseMiss>0);
 run=false;advance(400000000);fPhaseAnchor=0;
 auto start=tick;fb.alignAir();assert(fLate>0 && tick-start<=10100000);
 puts("deadline, timeout and recovery tests passed");
}''')

for compiler, filename in [('cc', 'test.c'), ('c++', 'phase.cpp')]:
    subprocess.run([compiler, '-O2', '-Wall', '-Werror', filename, '-o', 'run'], cwd=d, check=True)
    subprocess.run(['./run'], cwd=d, check=True, timeout=10)
tmp.cleanup()
