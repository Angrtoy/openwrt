'use strict';
'require view';
'require rpc';

var status = rpc.declare({ object: 'luci.air6firmware', method: 'status', expect: {} });
var mounts = rpc.declare({ object: 'luci', method: 'getMountPoints', expect: { result: [] } });

function t(zh, en, ja) {
 var lang = (L.env.lang || 'zh').toLowerCase();
 return lang.indexOf('zh') === 0 ? zh : lang.indexOf('ja') === 0 ? ja : en;
}
return view.extend({
 load: function() { return Promise.all([status(), mounts().catch(function() { return []; })]); },
 render: function(result) {
  var info = result[0];
  var overlay = result[1].filter(function(entry) { return entry.mount === '/overlay'; })[0];
  var rows = [
   [t('当前版本','Version','バージョン'), info.version],
   [t('构建编号','Build','ビルド'), info.buildCode],
   [t('内核版本','Kernel','カーネル'), 'Linux ' + info.kernel],
   [t('发布日期','Released','公開日'), info.releasedAt]
  ];
  if (overlay && overlay.size)
   rows.push([t('系统空间（可用 / 总计）','System (free / total)','システム（空き / 合計）'),
    (overlay.avail / 1048576).toFixed(1) + ' / ' + (overlay.size / 1048576).toFixed(1) + ' MiB']);
  return E('div', { 'class': 'cbi-map' }, [
   E('h2', {}, t('Air6 系统更新','Air6 System Update','Air6 システム更新')),
   E('div', { 'class': 'table' }, rows.map(function(pair) {
    return E('div', { 'class': 'tr' }, pair.map(function(v) {
     return E('div', { 'class': 'td left' }, [document.createTextNode(String(v || '-'))]);
    }));
   })),
   E('p', {}, t('此版本使用 Windows 线刷包更新。请按当前布局选择，重装前备份设置。',
    'Use the Windows package for your layout. Back up settings before reinstalling.',
    '現在の構成用の Windows パッケージを使用してください。設定を先に保存してください。')),
   E('a', { 'class': 'btn cbi-button cbi-button-action', href: 'https://github.com/Angrtoy/openwrt/releases',
    target: '_blank', rel: 'noopener noreferrer' }, t('查看发布版本','View releases','リリース一覧'))
  ]);
 },
 handleSaveApply: null, handleSave: null, handleReset: null
});
