# Theme Studio 插件设计文档

> 目标：为 `astral-neko-prism` 等 Antigravity 主题插件提供三端同步派生、WCAG 对比度验算、SVG 安全性检查与 Zip 打包能力。

## 1. 核心功能

| 子命令 | 作用 |
|---|---|
| `contrast` | 按 WCAG 2.1 相对亮度公式校验 `seeds` 与全部 `syntax` 高亮色相对背景/卡片的对比度（支持半透明 Hex 混色） |
| `audit-svg` | 检查 `assets/*.svg` 是否包含 `<script>`、外部 HTTP URL，以及带动画 SVG 是否声明 `prefers-reduced-motion` |
| `derive` | 从一份 App 主题 `themes/<id>.json` 自动生成格式对齐的 `cli-themes/<id>.json` 与 `ide-themes/<id>-color-theme.json`（默认 dry-run） |
| `package` | 将主题所需文件打包为可分发 `.zip`，不触动原目录结构 |

## 2. 架构

```text
theme-studio/
├── plugin.json
├── config.json             WCAG 阈值与允许的 XML 命名空间
├── rules/AGENTS.md         主题制作规范（2 条）
├── skills/theme-studio/    使用指南
├── scripts/theme_studio.py 纯标准库工具
└── tests/                  单测（含对库内真实主题的只读验算）
```

## 3. 测试

```bash
python3 -B theme-studio/tests/test_theme_studio.py
```
