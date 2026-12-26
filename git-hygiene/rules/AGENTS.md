# Git Hygiene 规则

目标：保持提交干净、可审阅、可追溯。

1. **精确暂存**：优先用 `git add <具体路径>`，避免顺手 `git add -A` 把 `.data/`、`__pycache__/` 或临时文件带进提交。
2. **不跳过校验**：不使用 `git commit --no-verify` 绕过本地校验或 hook。
3. **原子提交**：一次提交聚焦一个逻辑改动；提交前先用 `git status` 和 `git diff --cached --stat` 核对内容。
