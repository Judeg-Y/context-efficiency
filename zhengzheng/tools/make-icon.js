'use strict';

// 生成小游戏图标 icon.png（512×512，方形满铺、无文字、无角标）。
// 平台要求：logo 核心图形完整、不带圆角、不带水印和角标。
// 用法：node tools/make-icon.js

const path = require('path');
const { Canvas } = require('skia-canvas');

const S = 512;
const canvas = new Canvas(S, S);
const ctx = canvas.getContext('2d');

function rr(x, y, w, h, r) {
  r = Math.max(0, Math.min(r, w / 2, h / 2));
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.lineTo(x + w - r, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + r);
  ctx.lineTo(x + w, y + h - r);
  ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  ctx.lineTo(x + r, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - r);
  ctx.lineTo(x, y + r);
  ctx.quadraticCurveTo(x, y, x + r, y);
  ctx.closePath();
}

// 背景
const bg = ctx.createLinearGradient(0, 0, 0, S);
bg.addColorStop(0, '#FFF3D6');
bg.addColorStop(1, '#FFC978');
ctx.fillStyle = bg;
ctx.fillRect(0, 0, S, S);

// 蒸汽
ctx.fillStyle = 'rgba(255,255,255,0.85)';
const puffs = [[200, 120, 34], [262, 92, 42], [322, 128, 30], [236, 170, 26], [300, 176, 22]];
for (const [x, y, r] of puffs) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fill();
}

// 蒸笼：自下而上三只
function basket(cx, bottomY, w, h, light, body, dark) {
  const x = cx - w / 2;
  const y = bottomY - h;
  const r = h * 0.24;
  const g = ctx.createLinearGradient(0, y, 0, bottomY);
  g.addColorStop(0, light);
  g.addColorStop(0.4, body);
  g.addColorStop(1, dark);
  rr(x, y, w, h, r);
  ctx.fillStyle = g;
  ctx.fill();
  ctx.save();
  rr(x, y, w, h, r);
  ctx.clip();
  ctx.strokeStyle = 'rgba(140,85,30,0.25)';
  ctx.lineWidth = 3;
  for (let lx = x + 18; lx < x + w; lx += 26) {
    ctx.beginPath();
    ctx.moveTo(lx, y + h * 0.24);
    ctx.lineTo(lx, bottomY - h * 0.2);
    ctx.stroke();
  }
  ctx.fillStyle = 'rgba(150,92,36,0.45)';
  ctx.fillRect(x, y, w, h * 0.2);
  ctx.fillRect(x, bottomY - h * 0.17, w, h * 0.17);
  ctx.fillStyle = 'rgba(255,255,255,0.32)';
  ctx.fillRect(x + w * 0.07, y, w * 0.05, h);
  ctx.restore();
  rr(x, y, w, h, r);
  ctx.strokeStyle = '#B97C38';
  ctx.lineWidth = 5;
  ctx.stroke();
}

const cx = S / 2;
basket(cx, 404, 300, 70, '#F8DBA4', '#EDBE78', '#D49B52');
basket(cx + 8, 330, 250, 66, '#F8DBA4', '#EDBE78', '#D49B52');
basket(cx - 6, 260, 196, 62, '#F8DBA4', '#EDBE78', '#D49B52');

// 锅
const pw = 330;
const ph = 76;
const px = cx - pw / 2;
const py = 408;
ctx.fillStyle = '#414B57';
rr(px - 30, py + 24, 54, 20, 10);
ctx.fill();
rr(px + pw - 24, py + 24, 54, 20, 10);
ctx.fill();
const pg = ctx.createLinearGradient(px, 0, px + pw, 0);
pg.addColorStop(0, '#414B57');
pg.addColorStop(0.28, '#8B96A5');
pg.addColorStop(0.62, '#5F6B7A');
pg.addColorStop(1, '#414B57');
rr(px, py, pw, ph, 18);
ctx.fillStyle = pg;
ctx.fill();
rr(px - 10, py, pw + 20, 16, 8);
ctx.fillStyle = '#8B96A5';
ctx.fill();

const out = path.join(__dirname, '..', 'icon.png');
canvas.toFile(out).then(function () {
  console.log('已生成 ' + out);
}).catch(function (e) {
  console.error(e);
  process.exit(1);
});
