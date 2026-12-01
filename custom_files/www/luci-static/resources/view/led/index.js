'use strict';
'require view'; 'require rpc'; 'require ui';
const get=rpc.declare({object:'luci.led',method:'get',expect:{}});
const set=rpc.declare({object:'luci.led',method:'set',params:['group','enabled','poll_interval'],expect:{}});
return view.extend({load:()=>get(),render:function(d){
 const interval=E('input',{type:'number',min:2,max:60,value:d.poll_interval||2});
 return E('div',{},[E('h2',{},_('Front Panel LEDs')),E('label',{},[_('Update Interval (sec)'),interval]),E('button',{class:'btn cbi-button-apply',click:function(){set('poll_interval','',String(interval.value)).then(r=>{if(!r.result)ui.addNotification(null,E('p',{},r.error),'error');});}},_('Apply Interval')),...['power','status','wifi','sim','lte','level'].map(g=>E('div',{class:'cbi-value'},[E('label',{},({power:_('Power'),status:_('Status'),wifi:'Wi-Fi',sim:_('SIM Card'),lte:_('Mobile Network'),level:_('Signal Strength')})[g]),E('input',{type:'checkbox',checked:d.flags[g]!='0'?'checked':null,change:function(){set(g,this.checked?'1':'0',String(interval.value)).then(r=>{if(!r.result)ui.addNotification(null,E('p',{},r.error),'error');});}})]))]);
},handleSave:null,handleSaveApply:null,handleReset:null});
