// 平台适配层：抖音小游戏（tt.*）与浏览器预览共用同一套接口。
const isTT = typeof tt !== 'undefined' && typeof tt.createCanvas === 'function';

// 激励视频广告单元 ID：在抖音开放平台创建后填入，留空则不展示广告入口。
const AD_UNIT_ID = '';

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
  adEnabled: isTT && !!AD_UNIT_ID,

  createCanvas() {
    if (isTT) return tt.createCanvas();
    return document.getElementById('game');
  },

  systemInfo() {
    if (isTT) {
      const info = safe(() => tt.getSystemInfoSync(), {}) || {};
      return {
        width: info.windowWidth || 375,
        height: info.windowHeight || 667,
        dpr: info.pixelRatio || 2,
      };
    }
    return {
      width: window.innerWidth,
      height: window.innerHeight,
      dpr: Math.min(window.devicePixelRatio || 1, 3),
    };
  },

  onTouch(canvas, handlers) {
    if (isTT) {
      if (handlers.start) tt.onTouchStart((e) => handlers.start(pick(e)));
      if (handlers.move) tt.onTouchMove((e) => handlers.move(pick(e)));
      if (handlers.end) tt.onTouchEnd((e) => handlers.end(pick(e)));
      return;
    }
    const toLocal = (e) => {
      const rect = canvas.getBoundingClientRect();
      return { x: e.clientX - rect.left, y: e.clientY - rect.top };
    };
    canvas.addEventListener('pointerdown', (e) => handlers.start && handlers.start(toLocal(e)));
    canvas.addEventListener('pointermove', (e) => handlers.move && handlers.move(toLocal(e)));
    canvas.addEventListener('pointerup', (e) => handlers.end && handlers.end(toLocal(e)));
    canvas.addEventListener('pointercancel', (e) => handlers.end && handlers.end(toLocal(e)));
    window.addEventListener('keydown', (e) => {
      const map = { ArrowUp: 0, ArrowRight: 1, ArrowDown: 2, ArrowLeft: 3, w: 0, d: 1, s: 2, a: 3 };
      if (map[e.key] !== undefined && handlers.key) handlers.key(map[e.key]);
    });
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
      safe(() => tt.shareAppMessage({ title: payload.title, imageUrl: payload.imageUrl || '', query: payload.query || '' }));
      return true;
    }
    if (typeof navigator !== 'undefined' && navigator.share) {
      safe(() => navigator.share({ title: payload.title, text: payload.text || payload.title }));
    }
    return false;
  },

  showShareMenu() {
    if (isTT) safe(() => tt.showShareMenu());
  },

  // 看激励视频：cb(true) 表示完整看完
  showRewarded(cb) {
    if (!platform.adEnabled) { cb(false); return; }
    let ad = null;
    try { ad = tt.createRewardedVideoAd({ adUnitId: AD_UNIT_ID }); } catch (e) { cb(false); return; }
    if (!ad) { cb(false); return; }
    let done = false;
    const finish = (ok) => { if (done) return; done = true; cb(ok); };
    const onClose = (res) => {
      if (ad.offClose) ad.offClose(onClose);
      finish(!!(res && res.isEnded));
    };
    ad.onClose(onClose);
    const show = () => ad.show().catch(() => finish(false));
    if (ad.load) ad.load().then(show).catch(() => finish(false));
    else show();
  },
};

function pick(e) {
  const t = (e && (e.changedTouches && e.changedTouches[0])) || (e && e.touches && e.touches[0]) || e || {};
  return { x: t.clientX || t.x || 0, y: t.clientY || t.y || 0 };
}

module.exports = { platform, AD_UNIT_ID };
