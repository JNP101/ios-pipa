#!/usr/bin/env python3
"""Check Air Batch interpolation, charge flags and Wi-Fi event handling on the host."""
from pathlib import Path
import os
import runpy
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
sections = runpy.run_path(str(root / 'tools/validate-repo.py'))['file_sections']
temp = tempfile.TemporaryDirectory()
D = Path(temp.name)
for folder in ['orig', 'new']:
 (D/folder).mkdir()
for patch in sorted((root/'xnu/patches').glob('*.patch')):
 number = int(patch.name[:4])
 if number > 177:
  break
 for rel, _, section in sections(patch.read_text(errors='surrogateescape')):
  if rel.endswith(('/SweetFramebuffer.cpp', '/SweetBattery.cpp')):
   for folder in (['new'] if number == 177 else ['orig','new']):
    subprocess.run(['patch','-p1','-s','-f'], cwd=D/folder, input=section.encode(), check=True)

a='''#include <stdint.h>
#include <stdio.h>
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
'''
for folder in ['orig','new']:
 s=next((D/folder).rglob('SweetFramebuffer.cpp')).read_text()
 start=s.index('static inline uint32_t\nsweet_mix(')
 a+=s[start:s.index('/*\n * (xnu 0155)',start)].replace('sweet_mix',folder+'_mix')
s=(root/'wifi/lx/src/lx_80211.c').read_text()
a+='''
struct ieee80211_vif {int id;} vif,other;
struct lx_radio {struct ieee80211_vif *vif; int scan,joined,joining,last_error; uint64_t last_rx,first_loss;} r={&vif,0,1},*the_radio=&r;
int down,reported,locked;
uint64_t now;
void lx_os_lock(void){assert(!locked++);}
void lx_os_unlock(void){assert(!--locked);}
uint64_t lx_os_nanoseconds(void){return now;}
void lx_os_net_link(int up){assert(!locked&&!up);down++;}
void lx_os_station_lost(int err){assert(!locked&&err==ECONNRESET);reported++;}
'''
a+=s[s.index('void\nlinuxkpi_ieee80211_connection_loss'):s.index("/* (the driver's recovery")]
a+='''
void loss(int t){now=t*1000000000ull;linuxkpi_ieee80211_connection_loss(&vif);}
''' 
battery=next((D/'new').rglob('SweetBattery.cpp')).read_text()
a+='bool charge(bool external, bool status, unsigned state, uint16_t current){ unsigned percent=90;'
a+=battery[battery.index('bool charging = external'):battery.index('IOLog("SWEET BATTERY: net')].replace('readWord(0x41a2, &current) && ', '')
a+='(void)full; return charging;}'
a+='''
int main(void){
 assert(charge(1,1,2,0xff00));
 assert(!charge(1,1,2,6));
 assert(!charge(1,1,2,0));
 assert(!charge(0,1,2,0xff00));
 assert(!charge(1,0,2,0xff00));
 assert(!charge(1,1,7,0xff00));
 assert(charge(1,1,2,0x8000));
 puts("Battery flags passed");
 uint64_t seed=17;
 for(unsigned i=0;i<(1u<<24);i++){
  seed=seed*6364136223846793005ull+1;
  uint64_t x=(seed&~255ull)|((i>>8)&255),y=((seed>>17)^(seed<<24))&~255ull;
  y|=i>>16;
  unsigned w=i&255;
  assert(orig_mix(x,y,w)==new_mix(x,y,w));
  assert(orig_mix2(x,y,w)==new_mix2(x,y,w));
 }
 puts("16777216 packed pixel pairs passed");
 loss(9);assert(!r.first_loss);
 r.scan=1; loss(11);assert(!r.first_loss);
 r.scan=0; r.joining=1;loss(12);assert(!r.first_loss);
 r.joining=0; linuxkpi_ieee80211_connection_loss(&other);assert(!r.first_loss);
 loss(14);loss(15);assert(r.joined);
 r.last_rx=now;loss(16);assert(!r.first_loss);
 loss(26);loss(57);assert(r.joined);loss(59);loss(63);
 assert(!r.joined&&down==1&&reported==1&&!locked);
 puts("WiFi tests passed");
}
'''
(D/'test.c').write_text(a)

subprocess.run([os.environ.get('CC','cc'),'-O2',D/'test.c','-o',D/'test'], check=True)
subprocess.run([D/'test'], check=True)
temp.cleanup()
