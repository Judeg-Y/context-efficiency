'use strict';

// 音效：全部运行时合成，零素材。完美时音高随连击升高。

const PENTATONIC = [0, 2, 4, 7, 9];

function createAudio(platform) {
  let ctx = null;
  let failed = false;

  function ensure() {
    if (ctx || failed) return ctx;
    try {
      ctx = platform.audioContext();
      if (!ctx) failed = true;
    } catch (e) {
      ctx = null;
      failed = true;
    }
    return ctx;
  }

  function tone(o) {
    const c = ensure();
    if (!c) return;
    try {
      if (c.state === 'suspended' && c.resume) c.resume();
      const t0 = c.currentTime + (o.delay || 0);
      const osc = c.createOscillator();
      const gain = c.createGain();
      osc.type = o.type || 'sine';
      osc.frequency.setValueAtTime(o.f0, t0);
      if (o.f1) osc.frequency.exponentialRampToValueAtTime(o.f1, t0 + o.dur);
      gain.gain.setValueAtTime(0.0001, t0);
      gain.gain.exponentialRampToValueAtTime(o.vol, t0 + 0.012);
      gain.gain.exponentialRampToValueAtTime(0.0001, t0 + o.dur);
      osc.connect(gain);
      gain.connect(c.destination);
      osc.start(t0);
      osc.stop(t0 + o.dur + 0.03);
    } catch (e) {
      // 音频出问题不影响玩
    }
  }

  function play(name, o) {
    o = o || {};
    if (name === 'start') {
      tone({ type: 'triangle', f0: 392, dur: 0.12, vol: 0.16 });
      tone({ type: 'triangle', f0: 587, dur: 0.2, vol: 0.16, delay: 0.1 });
    } else if (name === 'land') {
      tone({ type: 'sine', f0: 190, f1: 70, dur: 0.16, vol: 0.28 });
    } else if (name === 'perfect') {
      const n = Math.min(Math.max(o.combo || 1, 1), 15) - 1;
      const step = PENTATONIC[n % 5] + 12 * Math.floor(n / 5);
      const f = 523.25 * Math.pow(2, step / 12);
      tone({ type: 'sine', f0: 170, f1: 80, dur: 0.12, vol: 0.2 });
      tone({ type: 'triangle', f0: f, dur: 0.24, vol: 0.18 });
      tone({ type: 'sine', f0: f * 2, dur: 0.12, vol: 0.07, delay: 0.02 });
    } else if (name === 'miss') {
      tone({ type: 'sine', f0: 240, f1: 110, dur: 0.26, vol: 0.18 });
    } else if (name === 'tick') {
      tone({ type: 'square', f0: 880, dur: 0.05, vol: 0.05 });
    } else if (name === 'over') {
      tone({ type: 'sine', f0: 660, f1: 990, dur: 0.32, vol: 0.16 });
      tone({ type: 'triangle', f0: 523.25, dur: 0.45, vol: 0.14, delay: 0.28 });
    } else if (name === 'tap') {
      tone({ type: 'sine', f0: 520, dur: 0.06, vol: 0.1 });
    }
  }

  return { play: play };
}

module.exports = { createAudio };
