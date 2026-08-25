# context-efficiency

给 AI Agent（DSH / Claude Code / 其他支持 skills 的工具）用的**上下文效率 skill**。

在长任务、多步骤开发 / 创作 / 分析中，帮助 agent 判断并执行省 token 的动作：何时把状态落盘、何时拆子 agent、何时开新对话、如何用 git 传递状态、如何避免重复读文件。

## 为什么需要它

多轮对话里，每一轮都要把全部历史重新送入模型（prefill），token 消耗按 O(N²) 增长。省 token 的关键不是「少说话」，而是「把能压缩的状态落到文件 / git，让下一个对话无缝接管」。

## 安装

方式一：skills CLI（推荐）

```bash
npx skills add <你的用户名>/context-efficiency
```

方式二：手动复制

```bash
mkdir -p ~/.agents/skills/context-efficiency
cp SKILL.md ~/.agents/skills/context-efficiency/SKILL.md
```

## 使用

- 自动触发：任务多轮变长、或用户关心 token 时，agent 按 description 自动加载。
- 显式调用：说「用 context-efficiency」。

## 内容概览

- 核心判断原则：状态可压缩性
- 五条省 token 动作
- 反模式清单
- 开发 / 创作分场景速查

## License

MIT
