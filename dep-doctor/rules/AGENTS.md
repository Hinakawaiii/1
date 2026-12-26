# Dep Doctor 规则

目标：早发现依赖漂移与 Windows/Linux 跨端兼容性问题。

1. **增删依赖要对账**：新增第三方 `import` 后用 `dep_doctor.py check` 核对 `requirements*.txt` / `pyproject.toml`，避免漏声明。
2. **平台模块加保护**：`win32*`、`winreg`、`fcntl` 等平台专属模块须包在 `try/except ImportError` 或 `sys.platform` 分支中，并在跨端测试前先核对环境矩阵。
