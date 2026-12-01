'use strict';
'require view'; 'require rpc'; 'require ui';
const get=rpc.declare({object:'luci.air6wifipower',method:'status',expect:{}});
const set=rpc.declare({object:'luci.air6wifipower',method:'set',params:['level'],expect:{}});
return view.extend({load:()=>get(),render:function(s){
 const body=E('div'), current=E('p'), controls=[];
 function update(r) {
  current.textContent=_('Current level: lv')+r.level+(r.pending?_(' (applies once Wi-Fi is enabled)'):'');
  controls.forEach((b,i)=>b.className='btn '+(i==r.level?'cbi-button-action':'cbi-button-apply'));
  while(body.firstChild) body.removeChild(body.firstChild);
  const rows=(r.radios||[]).map(x=>E('tr',{class:'tr'},[
   E('td',{class:'td'},x.radio=='radio0'?'2.4G':x.radio=='radio1'?'5G':'6G'),
   E('td',{class:'td'},x.reported_dbm==null?_('Disabled'):x.reported_dbm+' dBm'),
   E('td',{class:'td'},x.ceiling_dbm==null?'—':x.ceiling_dbm+' dBm'),
   E('td',{class:'td'},x.shared_phy?_('Shared TX power ceiling with other bands'):_('Independent TX power ceiling'))]));
  body.appendChild(E('table',{class:'table'},[E('tr',{class:'tr table-titles'},[_('Band'),_('Current Power'),_('Power Ceiling'),_('Control Mode')].map(x=>E('th',{class:'th'},x)))].concat(rows)));
 }
 for(let i=0;i<4;i++) controls.push(E('button',{class:'btn',style:'margin-right:.6em',click:ui.createHandlerFn(this,()=>set(i).then(r=>{if(!r.ok)ui.addNotification(null,E('p',{},r.error),'error');update(r);}))},'lv'+i));
 update(s);
 return E('div',{class:'cbi-map'},[E('h2',{},_('Wi-Fi TX Power')),E('div',{class:'cbi-map-descr'},_('The physical LEVEL button cycles through levels; settings persist across reboots.')),E('div',{class:'cbi-section'},[current,E('div',{class:'cbi-page-actions'},controls)]),E('div',{class:'cbi-section'},[E('h3',{},_('Power Levels')),E('p',{},_('lv0 / lv1 / lv2 / lv3 reduce power by 9 / 6 / 3 / 0 dB below the current ceiling respectively.')),body,E('p',{class:'cbi-map-descr'},_('The driver shares an RF power ceiling; actual per-band TX power is subject to channel and regulatory limits.'))])]);
},handleSave:null,handleSaveApply:null,handleReset:null});
