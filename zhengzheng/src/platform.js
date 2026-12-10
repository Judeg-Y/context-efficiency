'use strict';

// 平台适配：抖音小游戏（tt.*）与浏览器预览两条路径，接口一致。

function createPlatform() {
  const isTT = typeof tt !== 'undefined' && tt && typeof tt.createCanvas === 'function';
  return isTT ? createTT() : createBrowser();
}

function createTT() {
  const info = tt.getSystemInfoSync();
  const w = info.windowWidth;
  const h = info.windowHeight;
  const dpr = info.pixelRatio || 1;
  // 刘海屏/挖孔屏：顶部安全区，HUD 要让开
  const safeTop = info.safeArea && info.safeArea.top > 0 ? info.safeArea.top : 0;
  const canvas = tt.createCanvas();
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  const size = { w: w, h: h, dpr: dpr, safeTop: safeTop };

  return {
    kind: 'tt',
    canvas: canvas,
    size: function () { return size; },
    storage: {
      get: function (key) {
        try {
          const v = tt.getStorageSync(key);
          return v === '' || v === undefined || v === null ? null : v;
        } catch (e) {
          return null;
        }
      },
      set: function (key, value) {
        try { tt.setStorageSync(key, value); } catch (e) { /* 存不上不影响本局 */ }
      },
    },
    onTap: function (cb) {
      tt.onTouchStart(function (e) {
        const t = (e.touches && e.touches[0]) || (e.changedTouches && e.changedTouches[0]);
        if (t) cb(t.clientX, t.clientY);
      });
    },
    onHide: function (cb) { tt.onHide(cb); },
    onShow: function (cb) { tt.onShow(cb); },
    vibrate: function (kind) {
      try { tt.vibrateShort({ type: kind === 'medium' ? 'medium' : 'light' }); } catch (e) { /* 忽略 */ }
    },
    share: function (title) {
      try { tt.shareAppMessage({ title: title }); } catch (e) { /* 忽略 */ }
      return true;
    },
    audioContext: function () {
      return tt.getAudioContext ? tt.getAudioContext() : null;
    },
    raf: function (fn) { return requestAnimationFrame(fn); },
    now: function () { return Date.now(); },
    init: function () {
      try { if (tt.showShareMenu) tt.showShareMenu(); } catch (e) { /* 忽略 */ }
    },
  };
}

function createBrowser() {
  let canvas = document.getElementById('game');
  if (!canvas) {
    canvas = document.createElement('canvas');
    canvas.id = 'game';
    document.body.appendChild(canvas);
  }
  let size = { w: 375, h: 667, dpr: 1, safeTop: 0 };

  function resize() {
    const rect = canvas.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const w = Math.max(240, Math.round(rect.width || 375));
    const h = Math.max(360, Math.round(rect.height || 667));
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    size = { w: w, h: h, dpr: dpr, safeTop: 0 };
  }
  window.addEventListener('resize', resize);
  resize();

  let lastTouch = 0;
  let hideCb = null;
  let showCb = null;
  document.addEventListener('visibilitychange', function () {
    if (document.hidden) {
      if (hideCb) hideCb();
    } else if (showCb) {
      showCb();
    }
  });

  function toLocal(ev, cb) {
    const rect = canvas.getBoundingClientRect();
    cb(ev.clientX - rect.left, ev.clientY - rect.top);
  }

  return {
    kind: 'browser',
    canvas: canvas,
    size: function () { return size; },
    storage: {
      get: function (key) {
        try {
          const v = window.localStorage.getItem(key);
          return v === null ? null : JSON.parse(v);
        } catch (e) {
          return null;
        }
      },
      set: function (key, value) {
        try { window.localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* 忽略 */ }
      },
    },
    onTap: function (cb) {
      canvas.addEventListener('touchstart', function (e) {
        e.preventDefault();
        lastTouch = Date.now();
        toLocal(e.changedTouches[0], cb);
      }, { passive: false });
      canvas.addEventListener('mousedown', function (e) {
        if (Date.now() - lastTouch < 600) return; // 触屏之后紧跟的鼠标事件不算
        toLocal(e, cb);
      });
    },
    onHide: function (cb) { hideCb = cb; },
    onShow: function (cb) { showCb = cb; },
    vibrate: function (kind) {
      try {
        if (navigator.vibrate) navigator.vibrate(kind === 'medium' ? 30 : 12);
      } catch (e) { /* 忽略 */ }
    },
    share: function (title) {
      try {
        if (navigator.share) {
          navigator.share({ title: title, text: title });
          return true;
        }
      } catch (e) { /* 忽略 */ }
      return false;
    },
    audioContext: function () {
      const AC = window.AudioContext || window.webkitAudioContext;
      return AC ? new AC() : null;
    },
    raf: function (fn) { return window.requestAnimationFrame(fn); },
    now: function () { return Date.now(); },
    init: function () {},
  };
}

module.exports = { createPlatform };
