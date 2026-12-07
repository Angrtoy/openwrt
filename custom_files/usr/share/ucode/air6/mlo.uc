'use strict';
const SECTION='air6_mlo', OWNER='air6-mlo-v1', IFNAME='air6-mld';
const LEGACY_MLD='mld_ap0', LEGACY_IFNAME='ap-mld0';
const COMPARE_IFNAME='air6-5g', COMPARE_KEY='air6_5g_compare';
const RADIO_RESTORE='air6_radio_restore', AP_RESTORE='air6_ap_restore';
const WIDTHS={'2g':[20,40],'5g':[20,40,80,160],'6g':[20,40,80,160,320]};

export function parse_iw(info, dump, station_links) {
 let links=[], link=null, single=null, peers=[], peer=null, stats=null;
 const addr=match(info,/\n\s*addr ([0-9a-f:]+)/i);
 const is_mld=index(info,'MLD with links:')>=0;
 for (let line in split(info,'\n')) {
  let m=match(line,/- link ID\s+([0-9]+) link addr ([0-9a-f:]+)/i);
  if(m) { link={id:+m[1],address:m[2]}; push(links,link); continue; }
  m=match(line,/channel ([0-9]+) \(([0-9]+) MHz\), width: ([0-9]+) MHz/);
  if(m && !is_mld) single={channel:+m[1],frequency:+m[2],width:+m[3]};
  if(m && link) { link.channel=+m[1];link.frequency=+m[2];link.width=+m[3]; }
  const current=link || single;
  m=match(line,/txpower ([0-9.]+) dBm/); if(m && current) current.txpower=+m[1];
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
 return {mld_observed:is_mld,address:addr?addr[1]:null,links:links,single:single,peers:peers};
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
  const raw=own() ? c.get('wireless',SECTION,RADIO_RESTORE) ?? c.get('air6_mlo','config','snapshots') : null;
  const s=json(raw || '{}');
  if(type(s)!='object') die('invalid MLO rollback metadata');
  return s;
 }
 function iface_snapshots() {
  const raw=own() ? c.get('wireless',SECTION,AP_RESTORE) ?? c.get('air6_mlo','config','iface_snapshots') : null;
  const s=json(raw || '{}');
  return type(s)=='object' ? s : {};
 }
 function radio_names(value) {
  if(type(value)=='array') return value;
  return type(value)=='string'?filter(split(trim(value),' '),(name)=>!!name):[];
 }
 function radio_used_by_other_ap(name) {
  let used=false;
  c.foreach('wireless','wifi-iface',(v)=>{
   if(v['.name']!=SECTION && v.disabled!='1' && index(radio_names(v.device),name)>=0) used=true;
  });
  return used;
 }
 function other_ap_matching(check) {
  let found=false;
  c.foreach('wireless','wifi-iface',(v)=>{
   if(v['.name']!=SECTION && v.mode=='ap' && v.disabled!='1' && check(v)) found=true;
  });
  return found;
 }
 function duplicate_ap_ssid(ssid,members) {
  return other_ap_matching((v)=>v.ssid==ssid &&
   length(filter(radio_names(v.device),(name)=>index(members,name)>=0)));
 }
 function exclusive_mode() {
  return (c.get('wireless',SECTION,'air6_exclusive') ?? c.get('air6_mlo','config','exclusive'))!='0';
 }
 function restore(name,s,warnings) {
  if(c.get('wireless',name)!='wifi-device') return;
  for(let opt,rec in s) {
   if(!(opt in ['htmode','disabled']) || type(rec)!='object') continue;
   if(c.get('wireless',name,opt)==rec.applied) {
    if(opt=='disabled' && rec.before=='1' && radio_used_by_other_ap(name)) continue;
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
 function disable_iface(name, saved_if) {
  const now=c.get('wireless',name,'disabled'), old=saved_if[name];
  if(now!='1' || old) {
   saved_if[name]={before:old && now==old.applied?old.before:now,applied:'1'};
   c.set('wireless',name,'disabled','1');
  }
 }
 function observe(ifname) {
  const raw=env.read_iw(ifname) || {};
  return parse_iw(raw.info || '',raw.stations || '',raw.station_links);
 }
 function compare_snapshot() {
  const value=c.get('wireless',SECTION,COMPARE_KEY);
  if(value==null) return null;
  const s=json(value);
  if(type(s)!='object' || s.version!=1 || type(s.radio)!='string' || !match(s.radio,/^[a-zA-Z0-9_]+$/) ||
     s.before?.mlo!='1' || s.before?.ifname!=IFNAME || length(radio_names(s.before?.device))<2 ||
     index(radio_names(s.before.device),s.radio)<0)
   die('Invalid 5 GHz comparison snapshot');
  return s;
 }
 function ifname_taken(ifname) {
  let used=false;
  c.foreach('wireless','wifi-iface',(iface)=>{
   if(iface['.name']!=SECTION && iface.ifname==ifname) used=true;
  });
  return used;
 }
 function stage_comparison(fields, snapshot) {
  for(let name,value in fields) {
   const ok=value==null?(c.get('wireless',SECTION,name)==null || c.delete('wireless',SECTION,name)):
      c.set('wireless',SECTION,name,value);
   if(!ok) return {ok:false,error:'Unable to stage wireless comparison settings'};
  }
  const saved=snapshot==null?c.delete('wireless',SECTION,COMPARE_KEY):c.set('wireless',SECTION,COMPARE_KEY,sprintf('%J',snapshot));
  if(!saved || !c.commit('wireless')) return {ok:false,error:'Unable to save wireless comparison settings'};
  return {ok:true,requires_wifi_reload:true};
 }
 function compare_5g() {
  if(!own()) return {ok:false,error:'Enable the managed dual-band MLO AP first'};
  if(compare_snapshot()) return {ok:true,unchanged:true};
  const cfg=c.get_all('wireless',SECTION), members=radio_names(cfg.device);
  if(cfg.mlo!='1' || cfg.ifname!=IFNAME || cfg.disabled=='1' || cfg.mode!='ap' || length(members)!=2)
   return {ok:false,error:'The comparison requires the enabled managed 2.4 + 5 GHz MLO AP'};
  const member_radios=filter(radios(),(r)=>index(members,r.id)>=0 && r.eligible && !r.disabled);
  const targets=filter(member_radios,(r)=>r.band=='5g');
  if(length(targets)!=1 || length(filter(member_radios,(r)=>r.band=='2g'))!=1)
   return {ok:false,error:'Expected one 2.4 GHz and one 5 GHz MLO radio'};
  const radio=targets[0], channel=c.get('wireless',radio.id,'channel');
  const live=observe(IFNAME), live5=filter(live.links,(link)=>link.frequency>=4900 && link.frequency<5925)[0];
  if(!live5 || !match(channel || '',/^[0-9]+$/) || live5.channel!=+channel || live5.width!=+substr(radio.htmode || '',3))
   return {ok:false,error:'The current 5 GHz link must match its saved fixed channel and channel width'};
  if(ifname_taken(COMPARE_IFNAME) || env.ifname_exists(COMPARE_IFNAME))
   return {ok:false,error:'The comparison interface name is already in use'};
  if(other_ap_matching((v)=>v.ssid==cfg.ssid))
   return {ok:false,error:'Another enabled AP uses this SSID; comparison would be ambiguous'};
  return stage_comparison({device:radio.id,mlo:null,ifname:COMPARE_IFNAME},
   {version:1,radio:radio.id,before:{device:cfg.device,mlo:cfg.mlo,ifname:cfg.ifname},frequency:live5.frequency,width:live5.width});
 }
 function comparison_matches(s) {
  const cfg=c.get_all('wireless',SECTION);
  return cfg.device==s.radio && cfg.mlo==null && cfg.ifname==COMPARE_IFNAME && cfg.mode=='ap' && cfg.disabled!='1';
 }
 function restore_mlo() {
  if(!own()) return {ok:false,error:'Managed section ownership changed; left untouched'};
  const s=compare_snapshot();
  if(!s) return {ok:true,unchanged:true};
  if(!comparison_matches(s) || ifname_taken(IFNAME))
   return {ok:false,error:'The comparison fields were changed elsewhere; existing settings were preserved'};
  if(exclusive_mode() && other_ap_matching(()=>true))
   return {ok:false,error:'Save the MLO profile with exclusive mode off to keep the enabled standalone APs'};
  if(duplicate_ap_ssid(c.get('wireless',SECTION,'ssid'),radio_names(s.before.device)))
   return {ok:false,error:'Use a different SSID for MLO and the enabled standalone APs'};
  const still_running=observe(IFNAME).mld_observed && !observe(COMPARE_IFNAME).single;
  const result=stage_comparison(s.before,null);
  if(result.ok && still_running) result.requires_wifi_reload=false;
  return result;
 }

 function status() {
  const configured=own(), r=radios(), cfg=configured?c.get_all('wireless',SECTION):{}, hs=env.hostapd_status() || {};
  const comparison=configured?compare_snapshot():null;
  const desired=comparison?COMPARE_IFNAME:IFNAME;
  const enabled=configured && cfg.disabled!='1';
  let actual=desired,live=observe(actual);
  if(!live.mld_observed && !live.single) {
   const prior=desired==IFNAME?COMPARE_IFNAME:IFNAME, fallback=observe(prior);
   if(fallback.mld_observed || fallback.single) {actual=prior;live=fallback;}
  }
  const comparison_live=actual==COMPARE_IFNAME && !!live.single;
  const comparison_ready=!!comparison && comparison_live && live.single.frequency==comparison.frequency && live.single.width==comparison.width;
  return {ok:true,configured,enabled,ssid:cfg.ssid || '',encryption:cfg.encryption || 'sae',has_key:!!cfg.key,
   hidden:cfg.hidden=='1',exclusive:configured && exclusive_mode(),devices:comparison?comparison.before.device:cfg.device || [],radios:r,
   mlo_enabled:enabled && cfg.mlo=='1',modes:cfg.air6_mlo_modes ? json(cfg.air6_mlo_modes) : {},
   ifname:desired,active_ifname:live.mld_observed || live.single?actual:null,hostapd:hs.interfaces?.[actual] || null,observed:live,
   comparison_available:enabled && cfg.mlo=='1' && length(radio_names(cfg.device))>1,
   comparison:!!comparison,comparison_live,comparison_ready,
   comparison_frequency:comparison?.frequency,comparison_width:comparison?.width};
 }
 function configure(a) {
  if(a.operation=='compare_5g') return compare_5g();
  if(a.operation=='restore_mlo') return restore_mlo();
  const stage=a.operation=='save_mlo', paused=stage && a.enabled==false;
  if(a.operation && !stage) return {ok:false,error:'Unknown MLO operation'};
  if(stage && type(a.enabled)!='bool')return {ok:false,error:'Select whether to enable MLO'};
  const existing=c.get('wireless',SECTION);
  if(existing && !own()) return {ok:false,error:'wireless.air6_mlo already belongs to another configuration'};
  const comparison=existing ? compare_snapshot() : null;
  if(comparison && (!stage || !comparison_matches(comparison)))
   return {ok:false,error:'Restore the original MLO configuration before editing it'};
  const prior=existing ? c.get_all('wireless',SECTION) : {};
  let conflict=false;c.foreach('wireless','wifi-iface',(v)=>{if(v['.name']!=SECTION && v.ifname==IFNAME)conflict=true;});
  if(conflict)return {ok:false,error:'Interface air6-mld is already owned by another WiFi configuration'};
  const ssid=a.ssid, security=a.encryption;
  const selected=paused && !length(a.devices) ? radio_names(comparison?.before?.device ?? prior.device) : a.devices;
  const exclusive=(a.exclusive==null) ? true : !!a.exclusive;
  if(type(ssid)!='string' || length(ssid)<1 || length(ssid)>32 || separators(ssid))return {ok:false,error:'SSID must be 1..32 bytes without control separators'};
  if(!(security in ['sae','owe']))return {ok:false,error:'MLO requires WPA3-SAE or OWE with mandatory PMF'};
  let key=a.key;
  if(security=='sae' && (!key || key==''))key=own()?c.get('wireless',SECTION,'key'):null;
  if(security=='sae' && (type(key)!='string' || length(key)<8 || length(key)>63 || separators(key)))return {ok:false,error:'SAE passphrase must be 8..63 bytes'};
  if(type(selected)!='array' || length(selected)<2 || length(selected)>3)return {ok:false,error:'Select two or three native radios'};
  const available=radios(), targets=[], seen={};let phy=null;
  const planned={};
  const prior_modes=prior.air6_mlo_modes ? json(prior.air6_mlo_modes) : {};
  for(let name in selected) {
   const r=filter(available,(v)=>v.id==name)[0];
   if(paused && !r?.eligible && index(radio_names(comparison?.before?.device ?? prior.device),name)>=0 && !seen[name]) {
    seen[name]=true;
    planned[name]=prior_modes?.[name] ?? c.get('wireless',name,'htmode');
    continue;
   }
   if(!r?.eligible || seen[name])return {ok:false,error:'Radio is unavailable or duplicated: '+name};
   if(phy && phy!=r.phy)return {ok:false,error:'All MLO links must share one native wiphy'};
   if(seen['index'+r.radio])return {ok:false,error:'Duplicate native radio index'};
   seen[name]=true;seen['index'+r.radio]=true;phy=r.phy;
   const mode=a.modes?.[name] ?? (paused ? prior_modes?.[name] ?? r.htmode : null);
   if(index(r.modes,mode)<0)return {ok:false,error:'Unsupported EHT width for '+name};
   planned[name]=mode;
   push(targets,{name:name,htmode:mode});
  }
  let saved=snapshots(), saved_if=iface_snapshots(), warnings=[];
  const legacy=c.get('wireless',LEGACY_MLD)=='wifi-iface' &&
   (c.get('wireless',LEGACY_MLD,'ifname')==LEGACY_IFNAME || c.get('wireless',LEGACY_MLD,'mlo')=='1');
  /* Exclusive mode: auto-disable other APs when MLO is enabled, and restore them if turned off */
  if(paused) {
   restore_ifaces(saved_if,warnings);
   saved_if={};
  } else if(exclusive) {
   const other_aps=[];
   c.foreach('wireless','wifi-iface',(v)=>{
    if(v['.name']!=SECTION && (!legacy || v['.name']!=LEGACY_MLD) && v.mode=='ap') push(other_aps,v['.name']);
   });
   for(let name in other_aps) disable_iface(name,saved_if);
  } else {
   const legacy_snapshot=legacy ? saved_if[LEGACY_MLD] : null;
   if(legacy) delete saved_if[LEGACY_MLD];
   restore_ifaces(saved_if,warnings);
   saved_if={};
   if(legacy_snapshot) saved_if[LEGACY_MLD]=legacy_snapshot;
  }
  // Keep the old AP restorable while preventing a duplicate active MLD.
  if(legacy && !paused) disable_iface(LEGACY_MLD,saved_if);
  if(stage && !paused && !exclusive && duplicate_ap_ssid(ssid,selected))
   return {ok:false,error:'Use a different SSID for MLO and the enabled standalone APs'};
  for(let name,s in saved)if(paused || index(selected,name)<0){restore(name,s,warnings);delete saved[name];}
  for(let t in paused ? [] : targets) {
   saved[t.name] ??= {};
   for(let opt,val in {htmode:t.htmode,disabled:'0'}) {
    const now=c.get('wireless',t.name,opt), old=saved[t.name][opt];
    saved[t.name][opt]={before:old && now==old.applied?old.before:now,applied:val};
    c.set('wireless',t.name,opt,val);
   }
  }
  c.set('wireless',SECTION,'wifi-iface');
  for(let opt,val in {air6_owner:OWNER,mlo:'1',mode:'ap',ifname:IFNAME,ssid:ssid,encryption:security,ieee80211w:'2',hidden:a.hidden?'1':'0',disabled:paused?'1':'0',air6_exclusive:exclusive?'1':'0',air6_mlo_modes:sprintf('%J',planned)})c.set('wireless',SECTION,opt,val);
  c.set('wireless',SECTION,RADIO_RESTORE,sprintf('%J',saved));
  c.set('wireless',SECTION,AP_RESTORE,sprintf('%J',saved_if));
  if(comparison)c.delete('wireless',SECTION,COMPARE_KEY);
  if(!existing) for(let opt,val in {network:'lan',sae_pwe:'2',ocv:'0',rnr:'1',ieee80211k:'1',bss_transition:'1',disassoc_low_ack:'0',skip_inactivity_poll:'1',wpa_group_rekey:'86400',wpa_master_rekey:'86400',multicast_to_unicast:'0'})c.set('wireless',SECTION,opt,val);
  c.set('wireless',SECTION,'device',selected);
  if(security=='sae')c.set('wireless',SECTION,'key',key);else c.delete('wireless',SECTION,'key');
  c.reorder('wireless',SECTION,0);
  if(!c.commit('wireless'))return {ok:false,error:'Unable to commit wireless configuration'};
  if(stage)return {ok:true,requires_wifi_reload:true,warnings:warnings};
  env.reload();return {ok:true,reloading:true,warnings:warnings};
 }
 function disable() {
  if(c.get('wireless',SECTION) && !own())return {ok:false,error:'Managed section ownership changed; left untouched'};
  if(own() && compare_snapshot())return {ok:false,error:'Restore the original MLO configuration first'};
  const saved=snapshots(),saved_if=iface_snapshots(),warnings=[];
  restore_ifaces(saved_if,warnings);
  for(let name,s in saved)restore(name,s,warnings);
  if(own())c.delete('wireless',SECTION);
  if(!c.commit('wireless'))return {ok:false,error:'Unable to commit wireless restoration'};
  c.set('air6_mlo','config','enabled','0');c.set('air6_mlo','config','snapshots','{}');c.set('air6_mlo','config','iface_snapshots','{}');c.commit('air6_mlo');
  env.reload();return {ok:true,reloading:true,warnings:warnings};
 }
 return {status:status,configure:configure,disable:disable};
}
