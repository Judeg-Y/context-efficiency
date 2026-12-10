// 打包：把 src/ 下的 CommonJS 模块合成单文件 game.js（抖音小游戏入口，也是浏览器预览入口）。
// 用法：node tools/build.js
const fs = require('fs');
const path = require('path');

const root = path.resolve(__dirname, '..');
const srcDir = path.join(root, 'src');
const files = fs.readdirSync(srcDir).filter((f) => f.endsWith('.js')).sort();

let out = '/* 合成打工人 —— 由 tools/build.js 生成，请勿手改；改 src/ 后重新打包 */\n';
out += '(function () {\n';
out += 'var __defs = {};\nvar __cache = {};\n';
out += 'function __req(name) {\n';
out += '  name = name.replace(/^\\.\\//, "");\n';
out += '  if (name.slice(-3) !== ".js") name += ".js";\n';
out += '  if (!__defs[name]) throw new Error("模块不存在: " + name);\n';
out += '  if (__cache[name]) return __cache[name].exports;\n';
out += '  var m = { exports: {} };\n';
out += '  __cache[name] = m;\n';
out += '  __defs[name](m, m.exports, __req);\n';
out += '  return m.exports;\n';
out += '}\n';

for (const f of files) {
  const code = fs.readFileSync(path.join(srcDir, f), 'utf8');
  out += '__defs[' + JSON.stringify(f) + '] = function (module, exports, require) {\n';
  out += code + '\n};\n';
}
out += '__req("main.js");\n';
out += '})();\n';

const target = path.join(root, 'game.js');
fs.writeFileSync(target, out);
console.log('已生成 ' + path.relative(root, target) + '  ' + (out.length / 1024).toFixed(1) + ' KB，模块 ' + files.length + ' 个');
