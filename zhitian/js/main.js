/* 纸田 · 启动与主循环 */
(function () {
  'use strict';
  var ZT = window.ZT;

  ZT.game.init();
  ZT.ui.init();

  // 离开期间作物照样生长，回来时告诉玩家
  var s = ZT.game.get();
  var away = (Date.now() - s.lastSeen) / 1000;
  if (away > 60) {
    var ripe = ZT.game.counts(Date.now()).ripe;
    if (ripe) ZT.ui.toast('你离开了 ' + ZT.util.fmtSpan(away) + '，有 ' + ripe + ' 块田成熟了');
  }

  setInterval(function () {
    ZT.ui.frame();
  }, 1000);
  setInterval(function () {
    ZT.game.save();
  }, 10000);
})();
