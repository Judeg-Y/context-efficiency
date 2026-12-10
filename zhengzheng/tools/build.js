'use strict';

// 把 src/*.js 打成单文件 game.js（抖音小游戏入口），带一个极简 require 垫片。
// 用法：node tools/build.js

const fs = require('fs');
const path = require('path');

const root = path.join(__dirname, '..');
const srcDir = path.join(root, 'src');
const order = ['rules', 'config', 'platform', 'audio', 'view', 'game', 'main'];

const out = [];
out.push('// 蒸蒸日上 —— 由 tools/build.js 从 src/*.js 生成，改 src 后重新构建，别直接改这里。');
out.push('(function () {');
out.push('var __mods = {}, __cache = {};');
out.push('function __req(name) {');
out.push("  name = String(name).replace(/^\\.\\//, '').replace(/\\.js$/, '');");
out.push('  if (__cache[name]) return __cache[name].exports;');
out.push('  var m = { exports: {} };');
out.push('  __cache[name] = m;');
out.push('  __mods[name](m, m.exports, __req);');
out.push('  return m.exports;');
out.push('}');

for (const name of order) {
  const file = path.join(srcDir, name + '.js');
  const code = fs.readFileSync(file, 'utf8');
  out.push('__mods[' + JSON.stringify(name) + '] = function (module, exports, require) {');
  out.push(code.replace(/\s+$/, ''));
  out.push('};');
}

// 浏览器/抖音里没有 module，直接进入口；node 里只导出 createGame 供测试用
out.push("if (typeof module !== 'undefined' && module.exports) { module.exports = __req('game'); } else { __req('main'); }");
out.push('})();');

const target = path.join(root, 'game.js');
fs.writeFileSync(target, out.join('\n') + '\n');
console.log('已生成 ' + path.relative(root, target) + '（' + fs.statSync(target).size + ' 字节）');

// 预览目录自带一份，preview/index.html 单独拷出去也能跑（用于部署体验链接）
const previewDir = path.join(root, 'preview');
if (fs.existsSync(previewDir)) {
  fs.writeFileSync(path.join(previewDir, 'game.js'), out.join('\n') + '\n');
}
