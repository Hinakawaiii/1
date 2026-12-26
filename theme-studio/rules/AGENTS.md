# Theme Studio 规则

目标：保证 Antigravity App / CLI / IDE 三端主题色值一致、对比度达标且 SVG 资源安全。

1. **三端同步派生**：修改 `themes/*.json` 调色板后，用 `theme_studio.py derive` 同步 CLI 与 IDE 主题并做 `contrast` 验算，避免手工改三处遗漏。
2. **SVG 静默与无障碍**：主题壁纸禁止内嵌 `<script>` 或外部资源 URL；含 CSS 动画时必须附带 `@media (prefers-reduced-motion: reduce)`。
