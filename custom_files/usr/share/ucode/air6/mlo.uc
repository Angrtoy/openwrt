'use strict';
const SECTION='air6_mlo', OWNER='air6-mlo-v1', IFNAME='air6-mld';
const LEGACY_MLD='mld_ap0', LEGACY_IFNAME='ap-mld0';
const WIDTHS={'2g':[20,40],'5g':[20,40,80,160],'6g':[20,40,80,160,320]};

export function parse_iw(info, dump, station_links) {
 let links=[], link=null, peers=[], peer=null, stats=null;
 const addr=match(info,/\n\s*addr ([0-9a-f:]+)/i);
 const is_mld=index(info,'MLD with links:')>=0;
 for (let line in split(info,'\n')) {
  let m=match(line,/- link ID\s+([0-9]+) link addr ([0-9a-f:]+)/i);
  if(m) { link={id:+m[1],address:m[2]}; push(links,link); continue; }
  if(!link) continue;
  m=match(line,/channel ([0-9]+) \(([0-9]+) MHz\), width: ([0-9]+) MHz/);
  if(m) { link.channel=+m[1];link.frequency=+m[2];link.width=+m[3]; }
  m=match(line,/txpower ([0-9.]+) dBm/); if(m) link.txpower=+m[1];
 }
 for (let line in split(dump,'\n')) {
  let m=match(line,/^Station ([0-9a-f:]+) \(on /i);
  if(m) {peer={address:m[1],links:[]};stats=peer;push(peers,peer);continue;}
  if(!peer) continue;
  m=match(line,/^\s*Link ([0-9]+):/);
  if(m) {stats={id:+m[1]};push(peer.links,stats);continue;}
  m=match(line,/^\s*address: ([0-9a-f:]+)/i);if(m) stats.address=m[1];
  m=match(line,/^\s*signal:\s*(-?[0-9]+)/);if(m) stats.signal=+m[1];
  m=match(line,/^\s*(rx|tx) bytes:\s*([0-9]+)/);if(m) stats[m[1]+'_bytes']=+m[2];
  m=match(line,/^\s*(rx|tx) bitrate:\s*(.*)/);if(m) stats[m[1]+'_bitrate']=m[2];
  m=match(line,/^\s*authorized:\s*(yes|no)/);if(m) peer.authorized=m[1]=='yes';
  m=match(line,/^\s*associated:\s*(yes|no)/);if(m) peer.associated=m[1]=='yes';
 }
 for (let p in peers) {
  if(!length(p.links) && length(station_links?.[p.address])>1) {
   p.links=station_links[p.address];p.link_source='kernel_debugfs';
  }
  p.mlo=length(p.links)>0;p.mld_address=p.mlo?p.address:null;
 }
 return {mld_observed:is_mld,address:addr?addr[1]:null,links:links,peers:peers};
}

function separators(v) { for(let i=0;i<length(v);i++){const b=ord(v,i);if(b==0 || b==10 || b==13)return true;}return false;}

export function create(c, env) {
 function own() {return c.get('wireless',SECTION,'air6_owner')==OWNER;}
 function radios() {
  const board=env.board() || {}, out=[];
  c.foreach('wireless','wifi-device',function(r) {
   let phyname=null, data=null;
   for(let name,p in board.wlan || {}) {
    if(r.phy==name || (r.path && p.path && substr(r.path,-length(p.path))==p.path)) {phyname=name;data=p;break;}
   }
   const radio_index=+(r.radio ?? -1), band=r.band, caps=data?.info?.bands?.[uc(band || '')];
   const native=filter(data?.info?.radios || [],(v)=>v.index==radio_index)[0];
   const eligible=r.type=='mac80211' && radio_index>=0 && native && native.bands?.[uc(band || '')] && caps?.eht;
   const modes=filter(caps?.modes || [],(m)=>match(m,/^EHT(20|40|80|160|320)$/) && index(WIDTHS[band] || [],+substr(m,3))>=0);
   push(out,{id:r['.name'],band:band,phy:phyname,radio:radio_index,htmode:r.htmode,disabled:r.disabled=='1',eligible:!!eligible && length(modes)>0,modes:modes,reason:eligible?'':'Requires EHT and native radio index on a shared wiphy'});
  });
  return out;
 }
 function snapshots() {
  const s=json(c.get('air6_mlo','config','snapshots') || '{}');
  if(type(s)!='object') die('invalid MLO rollback metadata');
  return s;
 }
 function iface_snapshots() {
  const s=json(c.get('air6_mlo','config','iface_snapshots') || '{}');
  return type(s)=='object' ? s : {};
 }
 function restore(name,s,warnings) {
  if(c.get('wireless',name)!='wifi-device') return;
  for(let opt,rec in s) {
   if(!(opt in ['htmode','disabled']) || type(rec)!='object') continue;
   if(c.get('wireless',name,opt)==rec.applied) {
    if(rec.before==null)c.delete('wireless',name,opt);else c.set('wireless',name,opt,rec.before);
   } else push(warnings,name+'.'+opt+' changed outside this page; preserved');
  }
 }
 function restore_ifaces(saved_if, warnings) {
  for(let name,rec in saved_if) {
   if(c.get('wireless',name)!='wifi-iface' || type(rec)!='object') continue;
   if(c.get('wireless',name,'disabled')==rec.applied) {
    if(rec.before==null)c.delete('wireless',name,'disabled');else c.set('wireless',name,'disabled',rec.before);
   } else push(warnings,name+'.disabled changed outside this page; preserved');
  }
 }
 function status() {
  const r=radios(), cfg=own()?c.get_all('wireless',SECTION):{}, hs=env.hostapd_status() || {};
  const raw=env.read_iw(IFNAME), live=parse_iw(raw.info || '',raw.stations || '',raw.station_links);
  const excl_opt=c.get('air6_mlo','config','exclusive');
  return {ok:true,configured:own(),enabled:own() && cfg.disabled!='1',ssid:cfg.ssid || '',encryption:cfg.encryption || 'sae',has_key:!!cfg.key,hidden:cfg.hidden=='1',exclusive:excl_opt!='0',devices:cfg.device || [],radios:r,ifname:IFNAME,hostapd:hs.interfaces?.[IFNAME] || null,observed:live};
 }
 function configure(a) {
  const existing=c.get('wireless',SECTION);
  if(existing && !own()) return {ok:false,error:'wireless.air6_mlo already belongs to another configuration'};
  let conflict=false;c.foreach('wireless','wifi-iface',(v)=>{if(v['.name']!=SECTION && v.ifname==IFNAME)conflict=true;});
  if(conflict)return {ok:false,error:'Interface air6-mld is already owned by another WiFi configuration'};
  const ssid=a.ssid, security=a.encryption, selected=a.devices;
  const exclusive=(a.exclusive==null) ? true : !!a.exclusive;
  if(type(ssid)!='string' || length(ssid)<1 || length(ssid)>32 || separators(ssid))return {ok:false,error:'SSID must be 1..32 bytes without control separators'};
  if(!(security in ['sae','owe']))return {ok:false,error:'MLO requires WPA3-SAE or OWE with mandatory PMF'};
  let key=a.key;
  if(security=='sae' && (!key || key==''))key=own()?c.get('wireless',SECTION,'key'):null;
  if(security=='sae' && (type(key)!='string' || length(key)<8 || length(key)>63 || separators(key)))return {ok:false,error:'SAE passphrase must be 8..63 bytes'};
  if(type(selected)!='array' || length(selected)<2 || length(selected)>3)return {ok:false,error:'Select two or three native radios'};
  const available=radios(), targets=[], seen={};let phy=null;
  for(let name in selected) {
   const r=filter(available,(v)=>v.id==name)[0];
   if(!r?.eligible || seen[name])return {ok:false,error:'Radio is unavailable or duplicated: '+name};
   if(phy && phy!=r.phy)return {ok:false,error:'All MLO links must share one native wiphy'};
   if(seen['index'+r.radio])return {ok:false,error:'Duplicate native radio index'};
   seen[name]=true;seen['index'+r.radio]=true;phy=r.phy;
   const mode=a.modes?.[name];
   if(index(r.modes,mode)<0)return {ok:false,error:'Unsupported EHT width for '+name};
   push(targets,{name:name,htmode:mode});
  }
  let saved=snapshots(), saved_if=iface_snapshots(), warnings=[];
  for(let name,s in saved)if(index(selected,name)<0){restore(name,s,warnings);delete saved[name];}
  for(let t in targets) {
   saved[t.name] ??= {};
   for(let opt,val in {htmode:t.htmode,disabled:'0'}) {
    const now=c.get('wireless',t.name,opt), old=saved[t.name][opt];
    saved[t.name][opt]={before:old && now==old.applied?old.before:now,applied:val};
    c.set('wireless',t.name,opt,val);
   }
  }
  /* Always remove legacy duplicate QWRT_MLO (mld_ap0 / ap-mld0) so only one unified MLD exists */
  if(c.get('wireless',LEGACY_MLD)=='wifi-iface' && (c.get('wireless',LEGACY_MLD,'ifname')==LEGACY_IFNAME || c.get('wireless',LEGACY_MLD,'mlo')=='1')) {
   c.delete('wireless',LEGACY_MLD);
   delete saved_if[LEGACY_MLD];
  }
  /* Exclusive mode: auto-disable other APs when MLO is enabled, and restore them if turned off */
  if(exclusive) {
   const other_aps=[];
   c.foreach('wireless','wifi-iface',(v)=>{
    if(v['.name']!=SECTION && v.mode=='ap') push(other_aps,v['.name']);
   });
   for(let name in other_aps) {
    const now=c.get('wireless',name,'disabled'), old=saved_if[name];
    if(now!='1' || old) {
     saved_if[name]={before:old && now==old.applied?old.before:now,applied:'1'};
     c.set('wireless',name,'disabled','1');
    }
   }
  } else {
   restore_ifaces(saved_if,warnings);
   saved_if={};
  }
  c.set('air6_mlo','config','config');c.set('air6_mlo','config','enabled','1');
  c.set('air6_mlo','config','exclusive',exclusive?'1':'0');
  c.set('air6_mlo','config','snapshots',sprintf('%J',saved));
  c.set('air6_mlo','config','iface_snapshots',sprintf('%J',saved_if));
  if(!c.commit('air6_mlo'))return {ok:false,error:'Unable to persist rollback metadata'};
  c.set('wireless',SECTION,'wifi-iface');
  for(let opt,val in {air6_owner:OWNER,mlo:'1',mode:'ap',ifname:IFNAME,network:'lan',ssid:ssid,encryption:security,ieee80211w:'2',sae_pwe:'2',ocv:'0',rnr:'1',ieee80211k:'1',bss_transition:'1',disassoc_low_ack:'0',skip_inactivity_poll:'1',wpa_group_rekey:'86400',wpa_master_rekey:'86400',multicast_to_unicast:'0',hidden:a.hidden?'1':'0',disabled:'0'})c.set('wireless',SECTION,opt,val);
  c.set('wireless',SECTION,'device',selected);
  if(security=='sae')c.set('wireless',SECTION,'key',key);else c.delete('wireless',SECTION,'key');
  c.reorder('wireless',SECTION,0);
  if(!c.commit('wireless'))return {ok:false,error:'Unable to commit wireless configuration'};
  env.reload();return {ok:true,reloading:true,warnings:warnings};
 }
 function disable() {
  if(c.get('wireless',SECTION) && !own())return {ok:false,error:'Managed section ownership changed; left untouched'};
  const saved=snapshots(),saved_if=iface_snapshots(),warnings=[];
  for(let name,s in saved)restore(name,s,warnings);
  restore_ifaces(saved_if,warnings);
  if(own())c.delete('wireless',SECTION);
  if(!c.commit('wireless'))return {ok:false,error:'Unable to commit wireless restoration'};
  c.set('air6_mlo','config','enabled','0');c.set('air6_mlo','config','snapshots','{}');c.set('air6_mlo','config','iface_snapshots','{}');c.commit('air6_mlo');
  env.reload();return {ok:true,reloading:true,warnings:warnings};
 }
 return {status:status,configure:configure,disable:disable};
}
