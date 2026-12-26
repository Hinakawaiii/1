# Dep Doctor 插件设计文档

> 目标：在跨平台 Python 仓库中用静态分析提前识别"漏写依赖"、"未使用依赖"和"未保护的平台专属导入"。

## 1. 机制与边界

- **静态导入对比**：利用 `ast` 与 Python 内置 `sys.stdlib_module_names` 过滤标准库与本地模块，借助 `config.json` 的 `pkg_aliases` 将 `PIL`↔`Pillow`、`cv2`↔`opencv-python` 等别名对账到 `requirements*.txt` 与 `pyproject.toml`。动态 `importlib.import_module` 无法静态覆盖。
- **跨平台守护检查**：识别模块顶层未包在 `try/except ImportError` 或 `sys.platform`/`os.name` 条件分支中的 `win32*`、`winreg`、`fcntl` 等导入。
- **零 Hook 开销**：仅提供 Skill 与 CLI，不挂生命周期 Hook。

## 2. 架构

```text
dep-doctor/
├── plugin.json
├── config.json           别名表、Windows/POSIX 模块表、CLI 包白名单
├── rules/AGENTS.md       依赖与跨平台规则（2 条）
├── skills/dep-doctor/    check 与 env 命令指南
├── scripts/dep_doctor.py 纯标准库静态诊断器
└── tests/                单测
```

## 3. 测试

```bash
python3 -B dep-doctor/tests/test_dep_doctor.py
```
