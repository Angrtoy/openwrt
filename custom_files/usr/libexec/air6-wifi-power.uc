#!/usr/bin/ucode
'use strict';
import { cursor } from 'uci';
import { connect } from 'ubus';
import { popen, readfile, writefile, rename } from 'fs';

const c=cursor(); c.load('air6_wifi_power'); c.load('wireless');
function run(cmd) {
 const f=popen(cmd+' 2>/dev/null','r');
 if (!f) return '';
 const s=f.read('all') || ''; f.close(); return s;
}
function valid_name(s) { return type(s)=='string' && match(s,/^[A-Za-z0-9_.-]+$/); }
function output(o) { print(sprintf('%J',o)+'\n'); }
function reported_power(iface, frequency) {
 let matching=false;
 for (let line in split(run('iw dev '+iface+' info'),'\n')) {
  const ch=match(line,/channel [0-9]+ \(([0-9]+) MHz\)/);
  if (ch) matching=+ch[1]==frequency;
  const pw=match(line,/txpower ([0-9.]+) dBm/);
  if (pw && matching) return +pw[1];
 }
 return null;
}

function save_level(level, updates) {
 const previous={};
 let changed=false;
 for (let r in updates) {
  const value=sprintf('%d',r.requested_dbm), old=c.get('wireless',r.radio,'txpower');
  if (old!=value) {
   previous[r.radio]={old,staged:value};
   if (!c.set('wireless',r.radio,'txpower',value)) return 'Could not stage wireless power settings';
   changed=true;
  }
  if (!c.set('air6_wifi_power',r.radio,'radio') ||
      !c.set('air6_wifi_power',r.radio,'base_txpower',r.band=='2g'?'20':'24') ||
      !c.set('air6_wifi_power',r.radio,'applied_txpower',value)) return 'Could not stage power settings';
 }
 if (!c.set('air6_wifi_power','config','config') ||
     !c.set('air6_wifi_power','config','level',sprintf('%d',level))) return 'Could not stage the power level';
 if (changed && !c.commit('wireless')) return 'Could not save wireless power settings';
 if (c.commit('air6_wifi_power')) return null;

 // Wireless and the level use distinct UCI packages. Restore only the options we changed.
 if (changed) {
  const restore=cursor(); restore.load('wireless');
  let restored=true;
  for (let radio, entry in previous) {
   if (restore.get('wireless',radio,'txpower')!=entry.staged) continue;
   if (!(entry.old==null ? restore.delete('wireless',radio,'txpower') : restore.set('wireless',radio,'txpower',entry.old)))
    restored=false;
  }
  if (!restored || !restore.commit('wireless'))
   return 'Could not save the power level or restore wireless power settings';
 }
 return 'Could not save the power level';
}

let current=+(c.get('air6_wifi_power','config','level') ?? 3);
if (!(current>=0 && current<=3 && int(current)==current)) current=3;
const mode=ARGV[0] || 'apply';

if (mode=='status') {
 const text=run('iw dev'),channels=[],caps={};let ch=null,phy=null;
 for(let line in split(text,'\n')) {
  const p=match(line,/^phy#([0-9]+)$/);
  if(p){phy='phy'+p[1];ch=null;}
  if(match(line,/^[[:space:]]*Interface[[:space:]]/)) ch=null;
  const m=match(line,/channel [0-9]+ \(([0-9]+) MHz\)/);
  if(m){ch={frequency:+m[1],phy};push(channels,ch);}
  const pw=match(line,/txpower (-?[0-9.]+) dBm/);if(pw && ch)ch.power=+pw[1];
 }
 let radios=[];
 c.foreach('wireless','wifi-device',(r)=>{
  const disabled=r.disabled=='1';
  const live=disabled ? null : filter(channels,(x)=>
   (!match(r.phy || '',/^phy[0-9]+$/) || x.phy==r.phy) &&
   (r.band=='2g' ? x.frequency<3000 : r.band=='5g' ? x.frequency>=4900 && x.frequency<5925 : r.band=='6g' && x.frequency>=5925))[0];
  let cap=null;
  if(live?.phy) {
   caps[live.phy] ??= run('iw phy '+live.phy+' info');
   for(let line in split(caps[live.phy],'\n')){
    const m=match(line,/\* ([0-9.]+) MHz \[[0-9]+\] \((-?[0-9.]+) dBm\)/);
    if(m && +m[1]==live.frequency){cap=+m[2];break;}
   }
  }
  push(radios,{radio:r['.name'],band:r.band,phy:live?.phy,frequency_mhz:live?.frequency,
   reported_dbm:live?.power,ceiling_dbm:cap,online:!!live,disabled});
 });
 for (let r in radios)
  r.shared_phy=!!r.phy && length(filter(radios,(x)=>x.phy==r.phy))>1;
 output({ok:true,level:current,radios:radios,pending:!length(filter(radios,(r)=>r.online))});exit(0);
}

let level=mode=='cycle' ? (current+1)%4 : (mode=='set' ? +(ARGV[1] ?? -1) : current);
if (!(mode in ['apply','cycle','set']) || !(level>=0 && level<=3 && int(level)==level)) {
 output({ok:false,error:'expected apply, cycle, status or set 0..3'}); exit(1);
}

const bus=connect(), state=bus ? bus.call('network.wireless','status',{}) : null;
if (!state) { output({ok:false,error:'wireless status unavailable'}); exit(1); }

let radios=[], failures=[], active=0, updates=[], groups={}, down=[];
for (let radio,info in state) {
 if (!valid_name(radio) || c.get('wireless',radio)!='wifi-device') continue;
 let iface=null, phy=null, frequency=null, cap=null;
 for (let entry in info.interfaces || []) {
  if (!valid_name(entry.ifname)) continue;
  const n=trim(readfile('/sys/class/net/'+entry.ifname+'/phy80211/name') || '');
  if (!match(n,/^phy[0-9]+$/)) continue;
  const band=c.get('wireless',radio,'band');
  for(let line in split(run('iw dev '+entry.ifname+' info'),'\n')) {
   const m=match(line,/channel [0-9]+ \(([0-9]+) MHz\)/);
   if(m && (!band || (band=='2g' && +m[1]<3000) || (band=='5g' && +m[1]>=4900 && +m[1]<5925) || (band=='6g' && +m[1]>=5925))) {iface=entry.ifname;phy=n;frequency=+m[1];break;}
  }
  if(iface)break;
 }
 if (!iface) {push(down,radio);continue;}
 active++;
 for (let line in split(run('iw phy '+phy+' info'),'\n')) {
  const m=match(line,/\* ([0-9.]+) MHz \[[0-9]+\] \(([0-9.]+) dBm\)/);
  if (m && +m[1]==frequency) { cap=int(+m[2]); break; }
 }
 if (cap==null || cap<0) {
  const reason='current channel power limit unavailable';
  push(failures,radio+': '+reason);
  push(radios,{radio,phy,frequency_mhz:frequency,reported_dbm:reported_power(iface,frequency),online:true,applied:false,persisted:false,reason});
  continue;
 }
 const band=c.get('wireless',radio,'band');
 const hw_max = (band=='2g') ? 20 : 25;
 const ceiling = (cap < hw_max) ? cap : hw_max;
 groups[phy] ??= [];
 push(groups[phy],{radio:radio,band:band,iface:iface,phy:phy,frequency:frequency,ceiling:ceiling,live:true});
}

// Never let a disabled radio (e.g. disabled 6GHz radio2 with stale 16dBm) clamp active 2.4G/5G MLO power!
for(let radio in down) {
 push(radios,{radio:radio,band:c.get('wireless',radio,'band'),online:false,
  disabled:c.get('wireless',radio,'disabled')=='1',applied:false,persisted:false,reason:''});
}

for(let phy,group in groups) {
 let max_ceiling=0;
 for(let r in group){ if(r.ceiling>max_ceiling) max_ceiling=r.ceiling; }
 let rc=0, target=max_ceiling;
 if (level==3) {
  // Full power: let MT7990 WA/WM firmware & regulatory DB apply optimal per-band power (20dBm 2.4G + 23~25dBm 5G MLO)
  rc=system('iw phy '+phy+' set txpower auto');
 } else {
  target=max_ceiling-(3-level)*3;
  if(target<6) target=6;
  rc=system('iw phy '+phy+' set txpower limit '+sprintf('%d',target*100));
 }
 if (rc!=0) push(failures,phy+': driver rejected power request');
 for(let r in group) {
  const want_uci = (level==3) ? ((r.band=='2g') ? '20' : '24') : sprintf('%d', (r.ceiling < target ? r.ceiling : target));
  const row={radio:r.radio,band:r.band,phy,frequency_mhz:r.frequency,ceiling_dbm:r.ceiling,
   requested_dbm:+want_uci,reported_dbm:reported_power(r.iface,r.frequency),shared_phy:length(group)>1,
   online:true,applied:rc==0,persisted:false,reason:rc==0?'':'driver rejected power request'};
  push(radios,row);
  if (rc==0) push(updates,row);
 }
}
if (length(failures)==0) {
 const error=save_level(level,updates);
 if (error) push(failures,error);
 else for (let r in updates) r.persisted=true;
}
const ok=length(failures)==0;
const result={ok,level:ok?level:current,requested_level:level,pending:ok && active==0,
 partially_applied:!ok && length(updates)>0,radios,error:join('; ',failures)};
writefile('/var/run/air6-wifi-power.json',sprintf('%J',result));
if (mode!='apply' && result.ok) {
 c.load('air6_led'); const poll=+(c.get('air6_led','config','poll_interval') || 2);
 const until=int(+(split(readfile('/proc/uptime') || '0',' ')[0]))+(poll+2>5?poll+2:5);
 writefile('/var/run/.air6-wifi-power-level',sprintf('%d %d\n',level,until));
 rename('/var/run/.air6-wifi-power-level','/var/run/air6-wifi-power-level');
}
output(result); exit(result.ok?0:1);
