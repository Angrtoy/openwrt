'use strict';
'require view';
'require dom';
'require ui';
'require rpc';
'require poll';

var statusRPC = rpc.declare({ object: 'luci.air6firmware', method: 'status', expect: {} });
var checkRPC = rpc.declare({ object: 'luci.air6firmware', method: 'check', expect: {} });
var installRPC = rpc.declare({ object: 'luci.air6firmware', method: 'upgrade', params: ['digest'], expect: {} });
var mountsRPC = rpc.declare({ object: 'luci', method: 'getMountPoints', expect: { result: [] } });

function t(zh, en, ja) {
 var lang = (L.env.lang || 'zh').toLowerCase();
 return lang.indexOf('zh') == 0 ? zh : lang.indexOf('ja') == 0 ? ja : en;
}
function label(value) { return document.createTextNode(String(value || '—')); }
function capacity(mount) {
 if (!mount || !mount.size) return '—';
 return (mount.avail / 1048576).toFixed(1) + ' / ' + (mount.size / 1048576).toFixed(1) + ' MiB';
}
var messages = {
 idle: t('点击检查更新，获取适用于此设备的版本。','Check for updates for this device.','この端末の更新を確認してください。'),
 checking: t('正在获取并验证更新清单…','Verifying the update catalog…','更新情報を確認中…'),
 downloading: t('正在下载并校验差分包…','Downloading and verifying the update…','ダウンロードと検証中…'),
 installing: t('正在备份并写入文件，请保持供电。','Backing up and installing. Keep power connected.','バックアップと更新中です。電源を切らないでください。'),
 available: t('发现可用更新','Update available','更新があります'),
 current: t('已是此通道的最新版本','Up to date on this channel','このチャンネルの最新版です'),
 installed: t('更新完成，请刷新页面。','Update installed. Refresh this page.','更新完了。再読み込みしてください。'),
 offline: t('无法连接更新源，请检查网络后重试。','Update source unavailable. Check the network and retry.','更新元に接続できません。'),
 outdated: t('更新源尚未同步当前版本，请稍后重试。','The update feed is behind this device. Retry later.','更新元の同期をお待ちください。'),
 incompatible: t('更新与设备或当前版本不匹配，已停止。','Device or version mismatch. Update blocked.','対応する更新がありません。'),
 signature: t('签名或文件校验失败，已拒绝安装。','Signature or checksum rejected.','署名または整合性の検証に失敗しました。'),
 changed: t('更新内容已变更，请重新检查。','The update has changed. Check again.','更新情報を再確認してください。'),
 conflict: t('本机文件与更新基线不同，未写入更新。','Local files differ. No files changed.','元のファイルが異なります。'),
 restored: t('安装未完成，已恢复原文件。','Installation failed. Original files restored.','元のファイルを復元しました。'),
 space: t('系统可用空间不足，需要至少 32 MiB。','At least 32 MiB of free space required.','空き容量が32 MiB以上必要です。'),
 failed: t('更新未完成，请查看维护日志。','Update incomplete. Review the maintenance log.','更新に失敗しました。ログを確認してください。')
};
return view.extend({
 load: function() { return Promise.all([statusRPC(), mountsRPC().catch(function(){return [];})]); },
 render: function(initial) {
  var info = E('div'), update = E('div'), busy = false, inFlight = false;
  var mounts = initial[1];
  function row(name, value) {
   return E('div', { 'class':'tr' }, [E('div', {'class':'td left','style':'width:40%'}, label(name)),
    E('div', {'class':'td left','style':'overflow-wrap:anywhere'}, label(value))]);
  }
  function refresh() { return statusRPC().then(draw); }
  function start(fn) {
   if (inFlight || busy) return;
   inFlight = true;
   return fn().then(function(r) {
    if (!r || !r.ok) throw new Error(t('操作未启动，请刷新后重试。','Refresh and try again.','再読み込みしてください。'));
    return refresh();
   }).catch(function(e){ ui.addNotification(null,E('p',{},label(e.message)),'danger'); })
     .finally(function(){inFlight=false;});
  }
  function draw(d) {
   var m=d.remote || {}, job=d.job || {}, phase=job.phase || 'idle';
   busy=/^(checking|downloading|installing)$/.test(phase);
   var system=mounts.filter(function(v){return v.mount=='/overlay';})[0];
   var data=mounts.filter(function(v){return v.mount=='/mnt/air6_b_data' && v.device=='/dev/mmcblk0p25';})[0];
   dom.content(info,E('div',{'class':'table'},[
    row(t('当前版本','Installed version','現在のバージョン'),d.version),
    row(t('构建编号','Build','ビルド'),d.buildCode),
    row(t('发布日期','Release date','公開日'),d.releasedAt),
    row(t('内核版本','Kernel','カーネル'),'Linux '+d.kernel),
    row(t('系统空间（可用 / 总计）','System (free / total)','システム（空き / 合計）'),capacity(system)),
    row(t('数据空间（可用 / 总计）','Data (free / total)','データ（空き / 合計）'),capacity(data))
   ]));
   var nodes=[E('p',{},t('从 GitHub 获取签名差分包。安装时保留网络设置和个人数据。','Signed file updates from GitHub preserve network settings and personal data.','GitHub の署名付き差分更新は設定と個人データを保持します。')),
    E('p',{'role':'status','aria-live':'polite'},[E('strong',{},label(messages[phase] || messages.failed))])];
   if (job.time && !busy) nodes.push(E('p',{},label(new Date(job.time*1000).toLocaleString())));
   var check=E('button',{'class':'btn cbi-button cbi-button-action','click':function(){return start(checkRPC);}},t('检查更新','Check for updates','更新を確認'));
   check.disabled=busy;
   var buttons=[check];
   if ((phase=='available' || phase=='current' || phase=='installed') && m.version) {
    nodes.push(E('h4',{},label(m.version+' · '+(m.bytes/1024).toFixed(1)+' KiB')));
    if (m.notes) nodes.push(E('p',{},label(t(m.notes.zh,m.notes.en,m.notes.ja))));
   }
   if (phase=='available' && m.fromBuild===d.buildCode && m.buildCode>d.buildCode && /^[a-f0-9]{64}$/.test(m.sha256)) {
    buttons.push(E('button',{'class':'btn cbi-button cbi-button-apply','click':function(){
     if(window.confirm(t('保留设置并安装 ','Keep settings and install ','設定を保持して更新 ')+m.version+'?'))
      return start(function(){return installRPC(m.sha256);});
    }},t('安装更新','Install update','更新を適用')));
   }
   nodes.push(E('div',{'style':'display:flex;gap:10px;flex-wrap:wrap'},buttons));
   dom.content(update,nodes);
  }
  draw(initial[0]);
  poll.add(function(){ if (busy && !inFlight) return refresh(); },2);
  return E('div',{'class':'cbi-map'},[
   E('h2',{},t('Air6 系统更新','Air6 System Update','Air6 システム更新')),
   E('div',{'class':'cbi-section'},[E('h3',{},t('系统信息','System information','システム情報')),info]),
   E('div',{'class':'cbi-section'},[E('h3',{},t('在线更新','Online update','オンライン更新')),update])
  ]);
 },
 handleSaveApply:null, handleSave:null, handleReset:null
});
