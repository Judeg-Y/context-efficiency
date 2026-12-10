// 平台适配层：抖音小游戏（tt.*）与浏览器预览共用同一套接口。
const isTT = typeof tt !== 'undefined' && typeof tt.createCanvas === 'function';

function safe(fn, def) {
  try {
    const v = fn();
    return v === undefined ? def : v;
  } catch (e) {
    return def;
  }
}

const platform = {
  isTT,

  createCanvas() {
    if (isTT) return tt.createCanvas();
    return document.getElementById('game');
  },

  systemInfo() {
    if (isTT) {
      const info = safe(() => tt.getSystemInfoSync(), {}) || {};
      return { width: info.windowWidth || 375, height: info.windowHeight || 667, dpr: info.pixelRatio || 2 };
    }
    return { width: window.innerWidth, height: window.innerHeight, dpr: Math.min(window.devicePixelRatio || 1, 3) };
  },

  onTouch(canvas, handlers) {
    if (isTT) {
      tt.onTouchStart((e) => handlers.start(pick(e)));
      tt.onTouchEnd((e) => handlers.end(pick(e)));
      return;
    }
    const toLocal = (e) => {
      const r = canvas.getBoundingClientRect();
      return { x: e.clientX - r.left, y: e.clientY - r.top };
    };
    canvas.addEventListener('pointerdown', (e) => handlers.start(toLocal(e)));
    canvas.addEventListener('pointerup', (e) => handlers.end(toLocal(e)));
    canvas.addEventListener('pointercancel', (e) => handlers.end(toLocal(e)));
  },

  getStorage(key, def) {
    if (isTT) {
      const v = safe(() => tt.getStorageSync(key), null);
      return v === null || v === '' || v === undefined ? def : v;
    }
    const raw = safe(() => window.localStorage.getItem(key), null);
    if (raw === null) return def;
    try { return JSON.parse(raw); } catch (e) { return def; }
  },

  setStorage(key, val) {
    if (isTT) { safe(() => tt.setStorageSync(key, val)); return; }
    safe(() => window.localStorage.setItem(key, JSON.stringify(val)));
  },

  vibrate(strong) {
    if (isTT) safe(() => tt.vibrateShort({ type: strong ? 'heavy' : 'light' }));
    else if (typeof navigator !== 'undefined' && navigator.vibrate) safe(() => navigator.vibrate(strong ? 40 : 15));
  },

  share(payload) {
    if (isTT) {
      safe(() => tt.shareAppMessage({ title: payload.title, imageUrl: '', query: '' }));
      return;
    }
    if (typeof navigator !== 'undefined' && navigator.share) {
      safe(() => navigator.share({ title: payload.title, text: payload.title }));
    }
  },

  showShareMenu() {
    if (isTT) safe(() => tt.showShareMenu());
  },
};

function pick(e) {
  const t = (e && e.changedTouches && e.changedTouches[0]) || (e && e.touches && e.touches[0]) || e || {};
  return { x: t.clientX || t.x || 0, y: t.clientY || t.y || 0 };
}

module.exports = { platform };
