/* 纸田 · 工具函数与事件总线 */
(function () {
  'use strict';
  var ZT = (window.ZT = window.ZT || {});

  // 可复现的伪随机数，用于生成稳定的纸片毛边
  function rng(seed) {
    var a = seed >>> 0;
    return function () {
      a = (a + 0x6d2b79f5) >>> 0;
      var t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function fmtTime(sec) {
    sec = Math.max(0, Math.ceil(sec));
    if (sec < 60) return sec + '秒';
    var h = Math.floor(sec / 3600);
    var m = Math.floor((sec % 3600) / 60);
    var s = sec % 60;
    if (h > 0) return m ? h + '时' + (m < 10 ? '0' : '') + m + '分' : h + '小时';
    if (s === 0) return m + '分钟';
    return m + ':' + (s < 10 ? '0' : '') + s;
  }

  // 一段时长（按分钟取整，不带秒）：20分钟 / 3小时5分
  function fmtSpan(sec) {
    sec = Math.max(0, Math.floor(sec));
    if (sec < 60) return sec + '秒';
    var h = Math.floor(sec / 3600);
    var m = Math.floor((sec % 3600) / 60);
    if (h > 0) return m ? h + '小时' + m + '分' : h + '小时';
    return m + '分钟';
  }

  // 田间标签用的紧凑时钟：1:05 / 3:20
  function fmtClock(sec) {
    sec = Math.max(0, Math.ceil(sec));
    var h = Math.floor(sec / 3600);
    var m = Math.floor((sec % 3600) / 60);
    var s = sec % 60;
    var mm = (m < 10 ? '0' : '') + m;
    if (h > 0) return h + ':' + mm;
    return m + ':' + (s < 10 ? '0' : '') + s;
  }

  function fmtNum(n) {
    return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  }

  function clamp(v, a, b) {
    return v < a ? a : v > b ? b : v;
  }

  function pick(arr) {
    return arr[Math.floor(Math.random() * arr.length)];
  }

  function weighted(table) {
    var total = 0;
    var keys = Object.keys(table);
    keys.forEach(function (k) {
      total += table[k];
    });
    var r = Math.random() * total;
    for (var i = 0; i < keys.length; i++) {
      r -= table[keys[i]];
      if (r <= 0) return keys[i];
    }
    return keys[keys.length - 1];
  }

  ZT.util = { rng: rng, fmtTime: fmtTime, fmtSpan: fmtSpan, fmtClock: fmtClock, fmtNum: fmtNum, clamp: clamp, pick: pick, weighted: weighted };

  // 极简事件总线
  var handlers = {};
  ZT.bus = {
    on: function (name, fn) {
      (handlers[name] = handlers[name] || []).push(fn);
    },
    emit: function (name, payload) {
      (handlers[name] || []).forEach(function (fn) {
        fn(payload);
      });
    }
  };
})();
