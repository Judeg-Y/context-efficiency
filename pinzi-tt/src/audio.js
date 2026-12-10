// 音效：运行时合成（tt.getAudioContext / 浏览器 AudioContext），零音频素材。
function createAudio(platform) {
  let ctx = null;
  let failed = false;

  function get() {
    if (ctx || failed) return ctx;
    try {
      if (platform.isTT) ctx = tt.getAudioContext ? tt.getAudioContext() : null;
      else if (typeof window !== 'undefined') {
        const AC = window.AudioContext || window.webkitAudioContext;
        ctx = AC ? new AC() : null;
      }
    } catch (e) { ctx = null; }
    if (!ctx) failed = true;
    return ctx;
  }

  function tone(freq, dur, o) {
    const c = get();
    if (!c) return;
    try {
      if (c.state === 'suspended' && c.resume) c.resume();
      const now = (c.currentTime || 0) + ((o && o.delay) || 0);
      const osc = c.createOscillator();
      const gain = c.createGain();
      osc.type = (o && o.type) || 'sine';
      osc.frequency.setValueAtTime(freq, now);
      if (o && o.to) osc.frequency.exponentialRampToValueAtTime(Math.max(20, o.to), now + dur);
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.exponentialRampToValueAtTime((o && o.vol) || 0.12, now + 0.012);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + dur);
      osc.connect(gain);
      gain.connect(c.destination);
      osc.start(now);
      osc.stop(now + dur + 0.02);
    } catch (e) { /* 音频失败不影响玩法 */ }
  }

  const seq = (notes, step, o) => notes.forEach((f, i) => tone(f, (o && o.dur) || 0.12, Object.assign({}, o, { delay: i * step })));

  return {
    unlock() { const c = get(); if (c && c.state === 'suspended' && c.resume) c.resume(); },
    play(name) {
      if (name === 'tap') tone(620, 0.035, { type: 'triangle', vol: 0.08 });
      else if (name === 'pick') tone(440, 0.06, { type: 'triangle', vol: 0.1 });
      else if (name === 'right') seq([523, 659, 784], 0.06, { type: 'triangle', vol: 0.13 });
      else if (name === 'wrong') tone(300, 0.22, { type: 'sawtooth', vol: 0.09, to: 180 });
      else if (name === 'fake') tone(240, 0.25, { type: 'square', vol: 0.08, to: 150 });
      else if (name === 'walkout') tone(200, 0.4, { type: 'sawtooth', vol: 0.09, to: 90 });
      else if (name === 'win') seq([523, 659, 784, 1047], 0.09, { type: 'triangle', vol: 0.13, dur: 0.3 });
      else if (name === 'lose') tone(180, 0.6, { type: 'sawtooth', vol: 0.1, to: 70 });
    },
  };
}

module.exports = { createAudio };
