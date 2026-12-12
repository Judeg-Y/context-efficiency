/* 纸田 · 声音：全部用 WebAudio 实时合成，没有音频文件 */
(function () {
  'use strict';
  var ZT = (window.ZT = window.ZT || {});
  var ctx = null;
  var master = null;
  var musicTimer = null;
  var noiseBuf = null;
  var Au = (ZT.audio = { sfxOn: true, musicOn: true });

  // 浏览器要求先有用户操作才能出声
  Au.unlock = function () {
    if (!ctx) {
      var AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      ctx = new AC();
      master = ctx.createGain();
      master.gain.value = 0.9;
      master.connect(ctx.destination);
      noiseBuf = ctx.createBuffer(1, Math.floor(ctx.sampleRate * 0.6), ctx.sampleRate);
      var d = noiseBuf.getChannelData(0);
      for (var i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    }
    if (ctx.state === 'suspended') ctx.resume();
    Au.startMusic();
  };

  function tone(freq, when, dur, vol, type) {
    var o = ctx.createOscillator();
    var g = ctx.createGain();
    o.type = type || 'sine';
    o.frequency.value = freq;
    g.gain.setValueAtTime(0.0001, when);
    g.gain.exponentialRampToValueAtTime(vol, when + 0.008);
    g.gain.exponentialRampToValueAtTime(0.0001, when + dur);
    o.connect(g);
    g.connect(master);
    o.start(when);
    o.stop(when + dur + 0.03);
  }

  // 木琴 / 八音盒质感：正弦波加一个很短的高次泛音
  function mallet(freq, when, vol) {
    tone(freq, when, 0.38, vol, 'sine');
    tone(freq * 4, when, 0.05, vol * 0.22, 'sine');
  }

  // 纸张窸窣声：一段带通滤波的噪声
  function rustle(when, dur, vol, freq) {
    var src = ctx.createBufferSource();
    src.buffer = noiseBuf;
    var f = ctx.createBiquadFilter();
    f.type = 'bandpass';
    f.frequency.value = freq;
    f.Q.value = 0.7;
    var g = ctx.createGain();
    g.gain.setValueAtTime(vol, when);
    g.gain.exponentialRampToValueAtTime(0.0001, when + dur);
    src.connect(f);
    f.connect(g);
    g.connect(master);
    src.start(when);
    src.stop(when + dur + 0.03);
  }

  Au.sfx = function (name) {
    if (!ctx || !Au.sfxOn || ctx.state !== 'running') return;
    var t = ctx.currentTime + 0.01;
    var i;
    switch (name) {
      case 'plant':
        mallet(392, t, 0.15);
        mallet(329.63, t + 0.07, 0.11);
        rustle(t, 0.09, 0.05, 1800);
        break;
      case 'water':
        for (i = 0; i < 4; i++) tone(900 - i * 120, t + i * 0.055, 0.09, 0.06, 'sine');
        rustle(t, 0.28, 0.045, 2600);
        break;
      case 'harvest':
        mallet(523.25, t, 0.15);
        mallet(659.25, t + 0.07, 0.15);
        rustle(t, 0.07, 0.05, 3200);
        break;
      case 'gold':
        [783.99, 987.77, 1174.66, 1567.98].forEach(function (fq, k) {
          mallet(fq, t + k * 0.07, 0.12);
        });
        break;
      case 'coin':
        mallet(880, t, 0.11);
        mallet(1174.66, t + 0.08, 0.13);
        break;
      case 'grow':
        mallet(440, t, 0.07);
        break;
      case 'click':
        mallet(620, t, 0.05);
        break;
      case 'error':
        tone(170, t, 0.14, 0.09, 'triangle');
        break;
      case 'page':
        rustle(t, 0.55, 0.1, 900);
        rustle(t + 0.12, 0.4, 0.06, 1500);
        break;
    }
  };

  // ---- 背景音乐：五声音阶上的随机漫步 ----
  var SCALE = [261.63, 293.66, 329.63, 392.0, 440.0, 523.25, 587.33, 659.25, 783.99];
  var RHYTHM = [0.32, 0.32, 0.64, 0.32, 0.32, 0.64, 0.64];
  var BASS = [0, 3, 1, 3];
  var step = 0;
  var idx = 4;
  var nextTime = 0;

  function schedule() {
    if (!ctx || ctx.state !== 'running') return;
    if (nextTime < ctx.currentTime) nextTime = ctx.currentTime + 0.05;
    while (nextTime < ctx.currentTime + 0.6) {
      if (step % 8 === 0) mallet(SCALE[BASS[(step / 8) % 4]] / 2, nextTime, 0.06);
      if (Math.random() < 0.7) {
        var moves = [-2, -1, -1, 0, 1, 1, 2];
        idx = ZT.util.clamp(idx + moves[Math.floor(Math.random() * moves.length)], 0, SCALE.length - 1);
        mallet(SCALE[idx], nextTime, 0.04);
      }
      nextTime += RHYTHM[step % RHYTHM.length];
      step++;
    }
  }

  Au.startMusic = function () {
    if (!ctx || !Au.musicOn || musicTimer) return;
    nextTime = ctx.currentTime + 0.1;
    musicTimer = setInterval(schedule, 200);
  };

  Au.stopMusic = function () {
    if (musicTimer) clearInterval(musicTimer);
    musicTimer = null;
  };

  Au.set = function (sfxOn, musicOn) {
    Au.sfxOn = sfxOn;
    Au.musicOn = musicOn;
    if (musicOn) Au.startMusic();
    else Au.stopMusic();
  };
})();
