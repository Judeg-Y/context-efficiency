# 第三方声明

本工程移植自 **HKUDS/Game-Anything**（https://github.com/HKUDS/Game-Anything），MIT 许可，许可证全文见 `LICENSE-Game-Anything`。

| 文件 | 来源 | 改动 |
| --- | --- | --- |
| `src/rules.js` | `games/hanzi/game/rules.js` | 仅把 `window.GAME_RULES` 改为 `globalThis.GAME_RULES`；规则与字库数据未改 |
| `src/ga-kernel.js` | `games/hanzi/game/ga-kernel.js` | `window.GAKernel` 改为 `globalThis.GAKernel`，去掉浏览器 `document` 守卫 |
| `src/i18n.js` | `games/hanzi/game/i18n/zh-CN.json` | 扁平化为 CommonJS 模块 |
| `src/informed-agent.mjs` | `games/hanzi/agents/informed.mjs` | 未改动，仅用于 `tools/ablation.mjs` |

本工程新增（原创）部分：`src/platform.js`、`src/audio.js`、`src/view.js`、`src/main.js`、`tools/*`——即抖音小游戏适配、Canvas 视图、音效与工程化脚本。

Game-Anything 版权归其贡献者所有（Copyright (c) 2026 Game-Anything contributors）。
