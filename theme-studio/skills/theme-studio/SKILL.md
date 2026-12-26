---
name: theme-studio
description: Audit Antigravity theme WCAG contrast, check SVG wallpapers for scripts/external URLs/reduced-motion, derive matching CLI and IDE theme JSONs from an App theme, and build clean distribution zip bundles. Use when working on theme plugins.
---

# Theme Studio 主题工坊

脚本：`$PLUGIN_ROOT/scripts/theme_studio.py`（纯标准库，**无 Hook 开销**）。

## 常用命令
```bash
# 1. 校验主题目录（App/CLI/IDE）与所有色值 WCAG 对比度
python3 -B "$PLUGIN_ROOT/scripts/theme_studio.py" contrast --root /path/to/theme-plugin

# 2. 审计 assets/*.svg（无 script、无外部 URL、动画支持 reduced-motion）
python3 -B "$PLUGIN_ROOT/scripts/theme_studio.py" audit-svg --root /path/to/theme-plugin

# 3. 从 App 主题 JSON 派生 CLI 与 IDE 主题（默认 dry-run，传 --apply 写入）
python3 -B "$PLUGIN_ROOT/scripts/theme_studio.py" derive --theme themes/my-theme.json --out-root /path/to/theme-plugin --apply

# 4. 打包可分发的主题 zip
python3 -B "$PLUGIN_ROOT/scripts/theme_studio.py" package --root /path/to/theme-plugin --out /tmp/my-theme.zip
```
