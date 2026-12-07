'use strict';
'require view'; 'require rpc'; 'require ui';
const get=rpc.declare({object:'luci.air6wifipower',method:'status',expect:{}});
const set=rpc.declare({object:'luci.air6wifipower',method:'set',params:['level'],expect:{}});
return view.extend({load:()=>get(),render:function(s){
 const body=E('div'), current=E('p'), controls=[];
 function update(r) {
  current.textContent=_('Saved level: lv')+r.level+(r.pending?_(' (applies once Wi-Fi is enabled)'):'');
  controls.forEach((b,i)=>b.className='btn '+(i==r.level?'cbi-button-action':'cbi-button-apply'));
  while(body.firstChild) body.removeChild(body.firstChild);
  const bandLabels={'2g':'2.4 GHz','5g':'5 GHz','6g':'6 GHz',radio0:'2.4 GHz',radio1:'5 GHz',radio2:'6 GHz'};
  const rows=(r.radios||[]).map(x=>E('tr',{class:'tr'},[
   E('td',{class:'td'},bandLabels[x.band || x.radio] || x.radio),
   E('td',{class:'td'},x.reported_dbm!=null?x.reported_dbm+' dBm':x.disabled?_('Disabled'):x.online===false?_('No active link'):_('Unavailable')),
   E('td',{class:'td'},x.ceiling_dbm==null?'—':x.ceiling_dbm+' dBm'),
   E('td',{class:'td'},x.reason || (x.online===false?'—':x.shared_phy?_('Shared TX power limit'):_('Separate TX power limit')))]));
  body.appendChild(E('table',{class:'table'},[E('tr',{class:'tr table-titles'},[_('Band'),_('Driver-Reported Power'),_('Channel Power Ceiling'),_('Control Mode')].map(x=>E('th',{class:'th'},x)))].concat(rows)));
 }
 for(let i=0;i<4;i++) controls.push(E('button',{class:'btn',style:'margin-right:.6em',click:ui.createHandlerFn(this,()=>set(i).then(r=>{
  if (!r.ok) {
   const detail=r.partially_applied?_(' Some radios accepted the request. The selected level was not saved.'):'';
   ui.addNotification(null,E('p',{},(r.error || _('Power update failed'))+detail),'error');
  }
  if (Number.isInteger(r.level)) update(r);
 }))},'lv'+i));
 if (Number.isInteger(s.level)) update(s);
 else current.textContent=_('Saved level unavailable');
 return E('div',{class:'cbi-map'},[E('h2',{},_('Wi-Fi TX Power')),E('div',{class:'cbi-map-descr'},_('The physical LEVEL button cycles through levels; settings persist across reboots.')),E('div',{class:'cbi-section'},[current,E('div',{class:'cbi-page-actions'},controls)]),E('div',{class:'cbi-section'},[E('p',{},_('lv0, lv1 and lv2 set a PHY limit 9, 6 or 3 dB below its highest active band ceiling, with a minimum limit of 6 dBm. lv3 uses automatic power. Each band is still subject to its own channel limits.')),body])]);
},handleSave:null,handleSaveApply:null,handleReset:null});
