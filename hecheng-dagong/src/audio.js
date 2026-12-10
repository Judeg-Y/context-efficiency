// 音效：全部运行时合成（tt.getAudioContext / 浏览器 AudioContext），零音频素材文件。
function createAudio(platform) {
  let ctx = null;
  let muted = false;
  let failed = false;

  function get() {
    if (ctx || failed) return ctx;
    try {
      if (platform.isTT) {
        ctx = tt.getAudioContext ? tt.getAudioContext() : null;
      } else if (typeof window !== 'undefined') {
        const AC = window.AudioContext || window.webkitAudioContext;
        ctx = AC ? new AC() : null;
      }
    } catch (e) {
      ctx = null;
    }
    if (!ctx) failed = true;
    return ctx;
  }

  function tone(freq, dur, opt) {
    const o = opt || {};
    const c = get();
    if (!c || muted) return;
    try {
      if (c.state === 'suspended' && c.resume) c.resume();
      const now = (c.currentTime || 0) + (o.delay || 0);
      const osc = c.createOscillator();
      const gain = c.createGain();
      osc.type = o.type || 'sine';
      osc.frequency.setValueAtTime(freq, now);
      if (o.to) osc.frequency.exponentialRampToValueAtTime(Math.max(20, o.to), now + dur);
      const vol = o.vol || 0.12;
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.exponentialRampToValueAtTime(vol, now + 0.012);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + dur);
      osc.connect(gain);
      gain.connect(c.destination);
      osc.start(now);
      osc.stop(now + dur + 0.02);
    } catch (e) { /* 音频失败不影响玩法 */ }
  }

  function seq(notes, step, opt) {
    notes.forEach((f, i) => tone(f, opt.dur || 0.12, Object.assign({}, opt, { delay: i * step })));
  }

  const sfx = {
    move: () => tone(210, 0.05, { type: 'triangle', vol: 0.08 }),
    tap: () => tone(620, 0.035, { type: 'triangle', vol: 0.08 }),
    merge: (level) => {
      const f = 262 * Math.pow(2, ((level || 1) * 2) / 12);
      tone(f, 0.1, { type: 'triangle', vol: 0.14 });
      tone(f * 1.5, 0.12, { type: 'sine', vol: 0.1, delay: 0.05 });
    },
    freeze: () => tone(130, 0.28, { type: 'sawtooth', vol: 0.1, to: 70 }),
    fire: () => tone(420, 0.4, { type: 'square', vol: 0.09, to: 110 }),
    wild: () => seq([660, 880, 990], 0.07, { type: 'sine', vol: 0.1 }),
    ticket: () => seq([523, 659, 784], 0.06, { type: 'triangle', vol: 0.12 }),
    rescue: () => seq([784, 1047], 0.07, { type: 'sine', vol: 0.13 }),
    win: () => seq([523, 659, 784, 1047, 1319], 0.09, { type: 'triangle', vol: 0.13, dur: 0.3 }),
    over: () => tone(220, 0.7, { type: 'sawtooth', vol: 0.1, to: 70 }),
  };

  return {
    play(name, arg) {
      const fn = sfx[name];
      if (fn) fn(arg);
    },
    unlock() { const c = get(); if (c && c.state === 'suspended' && c.resume) c.resume(); },
    setMuted(v) { muted = !!v; },
    isMuted() { return muted; },
  };
}

module.exports = { createAudio };
