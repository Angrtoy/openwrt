 'use strict';
'require view'; 'require rpc'; 'require ui'; 'require poll';
var callStatus=rpc.declare({object:'luci.usbmode',method:'status'});
var callApply=rpc.declare({object:'luci.usbmode',method:'set_mode',params:['mode','network','ocp_autorecover']});
var callOcp=rpc.declare({object:'luci.usbmode',method:'set_ocp',params:['enabled']});
return view.extend({
 load:function(){return callStatus();},
 render:function(s){
  var self=this;
  this.mode=E('select',{},[E('option',{value:'device',selected:(s.mode==='device')?'selected':null},_('Device - Connect to PC')),E('option',{value:'host',selected:(s.mode==='host')?'selected':null},_('Host - USB Storage / NIC'))]);
  this.net=E('select',{},[E('option',{value:'ecm',selected:(s.network==='ecm')?'selected':null},_('ECM + ADB (macOS / Linux)')),E('option',{value:'rndis',selected:(s.network==='rndis')?'selected':null},_('RNDIS + ADB (Windows)'))]);
  this.ocp=E('input',{type:'checkbox',checked:s.autorecover==='1'?'checked':null,disabled:!s.ocp_present?'disabled':null});
  this.statusBox=E('div');this.devicesBox=E('div');this.driverBox=E('div');
  this.btn=E('button',{class:'btn cbi-button cbi-button-apply',disabled:!s.supported?'disabled':null,click:ui.createHandlerFn(this,this.apply)},_('Save & Apply'));
  function row(label,control,desc){return E('div',{class:'cbi-value'},[E('label',{class:'cbi-value-title'},label),E('div',{class:'cbi-value-field'},[control,E('div',{class:'cbi-value-description'},desc || '')])]);}
  this.update(s);poll.add(function(){return callStatus().then(function(x){self.update(x);});},5);
  return E('div',{class:'cbi-map'},[E('h2',{},_('USB Mode')),E('p',{},_('Switching USB role or network protocol re-enumerates USB; active USB networking and ADB will briefly disconnect.')),
   E('div',{class:'cbi-section'},[row(_('USB Role'),this.mode,_('Device connects to a PC; Host connects USB storage or Ethernet adapters.')),row(_('PC Network Protocol'),this.net,_('Used in Device mode only. USB NIC bridges to LAN and uses LAN IP & DHCP.')),
   row(_('Over-Current Auto Recovery'),this.ocp,s.ocp_present?_('Automatically restore USB power after over-current.'):_('Current kernel does not expose the over-current auto-recovery interface; unavailable.')),
   E('p',{class:'alert-message warning'},_('Host mode supplies 5V power: unplug any USB cable connected to a PC before switching.')),E('div',{class:'cbi-page-actions'},[this.btn])]),
   E('div',{class:'cbi-section'},[E('h3',{},_('Runtime Status')),this.statusBox]),E('div',{class:'cbi-section'},[E('h3',{},_('Connected USB Devices')),this.devicesBox]),
   E('div',{class:'cbi-section'},[E('h3',{},_('Storage & NIC Drivers')),this.driverBox]),E('p',{},[E('a',{href:L.url('admin/system/mounts')},_('Manage Mount Points')), ' · ',E('a',{href:L.url('admin/network/network')},_('Configure USB NIC Interfaces')), ' · ',E('a',{href:L.url('admin/status/logs/syslog')},_('View System Log'))])]);
 },
 update:function(s){this.current=s;var op=s.operation||{};this.btn.disabled=!s.supported||op.state==='running'||this.saving;
  if(this.ocp.disabled&&s.ocp_present)this.ocp.checked=s.autorecover==='1';
  this.ocp.disabled=!s.ocp_present;
  this.statusBox.replaceChildren(E('p',{},_('Saved: ')+s.mode+' / '+s.network+_('; Active role: ')+s.role+_('; Service: ')+(s.ready?_('Ready'):_('Not Ready'))),E('p',{},_('USB Link: ')+(s.udc_state||'—')+_('; Function: ')+(s.gadget||'—')+_('; USB Network: ')+(s.usb_network||'—')),
   E('p',{class:op.state==='failed'?'alert-message error':''},op.state==='running'?_('Applying USB settings...'):op.state==='success'?_('Last USB update succeeded'):op.error||s.error||''));
  this.devicesBox.replaceChildren(...(s.devices||[]).map(function(d){return E('p',{},d.port+' · '+d.product+' · '+d.vendor+':'+d.product_id+' · '+d.speed+' Mbps');}));
  if(!(s.devices||[]).length)this.devicesBox.appendChild(E('p',{},s.role==='host'?_('No external USB devices detected'):_('A PC connected in Device mode is not listed as an external USB device.')));
  this.driverBox.replaceChildren(...Object.keys(s.drivers||{}).map(function(k){return E('span',{style:'display:inline-block;margin:0 1.2em .5em 0'},k+'：'+(s.drivers[k]?_('Loaded'):_('Not Loaded')));}));
 },
 apply:function(){
  var self=this,mode=this.mode.value,network=this.net.value,previous=this.current;
  var enabled=this.ocp.checked?'1':'0',ocp=previous.ocp_present&&enabled!==previous.autorecover?enabled:'';
  function accepted(r){if(!r.result)throw Error(r.error||_('USB update failed'));return r;}
  this.saving=true;
  this.btn.disabled=true;
  var save;
  if(previous.combined_apply){
   save=callApply(mode,network,ocp).then(accepted);
  }else if(mode==='host'&&previous.role==='device'&&previous.udc_state==='configured'){
   save=Promise.reject(Error(_('Unplug the USB cable from the computer before switching to Host mode.')));
  }else{
   // Compatibility with the prior RPC. Apply OCP while the USB LAN is still connected.
   save=(ocp?callOcp(ocp).then(accepted):Promise.resolve()).then(function(){return callApply(mode,network).then(accepted);});
  }
  return save.then(function(r){
   if(r.pending){
    self.update(Object.assign({},self.current,{operation:{state:'running'}}));
    return;
   }
   return callStatus().then(function(s){self.update(s);});
  }).catch(function(e){ui.addNotification(null,E('p',{},e.message),'error');}).finally(function(){
   self.saving=false;
   self.btn.disabled=!self.current.supported||((self.current.operation||{}).state==='running');
  });
 },
 handleSave:null,handleSaveApply:null,handleReset:null
});
