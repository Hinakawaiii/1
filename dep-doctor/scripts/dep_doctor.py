#!/usr/bin/env python3
"""dep-doctor: zero-hook dependency drift & cross-platform checker (stdlib only).

Subcommands:
  check --root DIR [--json]
  env   --root DIR [--json]
"""
import argparse
import ast
from collections import defaultdict
import importlib.metadata
import json
import os
import re
import sys

try:
    import tomllib
except ImportError:
    tomllib = None

ROOT = os.environ.get("PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULTS = {
    "skip_dirs": [".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".data", "dist", "build"],
    "test_dirs": ["tests", "test"],
    "pkg_aliases": {},
    "windows_only_modules": ["winreg", "msvcrt", "winsound", "win32api", "win32con", "win32gui"],
    "posix_only_modules": ["fcntl", "termios", "tty", "pty", "pwd", "grp"],
    "cli_only_packages": ["pytest", "ruff", "mypy", "black", "flake8", "pyinstaller"],
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg


def stdlib_names():
    names = set(getattr(sys, "stdlib_module_names", ()))
    names.update(sys.builtin_module_names)
    return {n.lower() for n in names}


def norm_pkg(name):
    return re.sub(r"[-_.]+", "-", name.strip().lower())


def parse_requirements(repo_root):
    declared = {}  # norm_pkg -> {"raw": str, "file": str, "marker": str}
    req_files = sorted(
        fn for fn in os.listdir(repo_root)
        if fn.startswith("requirements") and fn.endswith(".txt") and os.path.isfile(os.path.join(repo_root, fn))
    )

    def _read_req(path, seen):
        ap = os.path.abspath(path)
        if ap in seen or not os.path.isfile(ap):
            return
        seen.add(ap)
        with open(ap, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if not line:
                    continue
                if line.startswith("-r ") or line.startswith("--requirement "):
                    sub = line.split(None, 1)[1].strip()
                    _read_req(os.path.join(os.path.dirname(ap), sub), seen)
                    continue
                if line.startswith("-"):
                    continue
                marker = ""
                if ";" in line:
                    line, marker = [x.strip() for x in line.split(";", 1)]
                m = re.match(r"^([A-Za-z0-9_.-]+)", line)
                if m:
                    raw = m.group(1)
                    declared[norm_pkg(raw)] = {"raw": raw, "file": os.path.basename(ap), "marker": marker}

    seen = set()
    for fn in req_files:
        _read_req(os.path.join(repo_root, fn), seen)

    pyproj = os.path.join(repo_root, "pyproject.toml")
    if tomllib and os.path.isfile(pyproj):
        try:
            with open(pyproj, "rb") as f:
                data = tomllib.load(f)
            proj = data.get("project") or {}
            deps = list(proj.get("dependencies") or [])
            for grp in (proj.get("optional-dependencies") or {}).values():
                if isinstance(grp, list):
                    deps.extend(grp)
            for item in deps:
                if not isinstance(item, str):
                    continue
                spec, marker = ([x.strip() for x in item.split(";", 1)] + [""])[:2]
                m = re.match(r"^([A-Za-z0-9_.-]+)", spec)
                if m:
                    raw = m.group(1)
                    declared.setdefault(norm_pkg(raw), {"raw": raw, "file": "pyproject.toml", "marker": marker})
        except Exception:
            pass
    return declared


def discover_local_modules(repo_root, cfg):
    skip = set(cfg.get("skip_dirs", []))
    local = set()
    py_files = []
    for cur, dirs, files in os.walk(repo_root):
        dirs[:] = sorted(d for d in dirs if d not in skip and not d.startswith("."))
        rel_dir = os.path.relpath(cur, repo_root).replace("\\", "/")
        if rel_dir == ".":
            for d in dirs:
                if os.path.isfile(os.path.join(cur, d, "__init__.py")):
                    local.add(d.lower())
        for fn in sorted(files):
            if not fn.endswith(".py"):
                continue
            fp = os.path.join(cur, fn)
            rel = os.path.relpath(fp, repo_root).replace("\\", "/")
            py_files.append(rel)
            if rel_dir == ".":
                local.add(os.path.splitext(fn)[0].lower())
    return py_files, local


def _is_platform_if(test_node):
    try:
        src = ast.unparse(test_node).lower()
    except Exception:
        return False
    return any(k in src for k in ("sys.platform", "os.name", "platform.system", "is_windows", "is_win"))


def scan_file_imports(fp, rel, win_mods, posix_mods):
    with open(fp, encoding="utf-8", errors="replace") as f:
        tree = ast.parse(f.read(), filename=rel)

    top_mods = defaultdict(list)  # mod_low -> [lineno]
    unguarded_platform = []       # (mod, platform_kind, lineno)

    def visit(node, guarded=False, in_func=False):
        if isinstance(node, ast.Try):
            # Body inside try is guarded if there's an ImportError/Exception/OSError/bare handler
            has_guard = any(
                h.type is None or "ImportError" in ast.dump(h.type) or "OSError" in ast.dump(h.type) or "Exception" in ast.dump(h.type)
                for h in node.handlers
            )
            for child in node.body:
                visit(child, guarded=guarded or has_guard, in_func=in_func)
            for h in node.handlers:
                for child in h.body:
                    visit(child, guarded=guarded, in_func=in_func)
            for child in node.orelse + node.finalbody:
                visit(child, guarded=guarded, in_func=in_func)
            return
        if isinstance(node, ast.If):
            p_guard = _is_platform_if(node.test)
            for child in node.body + node.orelse:
                visit(child, guarded=guarded or p_guard, in_func=in_func)
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for child in node.body:
                visit(child, guarded=guarded, in_func=True)
            return

        if isinstance(node, ast.Import):
            for a in node.names:
                root = a.name.split(".")[0].lower()
                top_mods[root].append(node.lineno)
                if not guarded and not in_func:
                    if root in win_mods:
                        unguarded_platform.append((root, "windows", node.lineno))
                    elif root in posix_mods:
                        unguarded_platform.append((root, "posix", node.lineno))
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                root = node.module.split(".")[0].lower()
                top_mods[root].append(node.lineno)
                if not guarded and not in_func:
                    if root in win_mods:
                        unguarded_platform.append((root, "windows", node.lineno))
                    elif root in posix_mods:
                        unguarded_platform.append((root, "posix", node.lineno))
        else:
            for child in ast.iter_child_nodes(node):
                visit(child, guarded=guarded, in_func=in_func)

    visit(tree)
    return top_mods, unguarded_platform


def build_alias_lookup(cfg):
    mod_to_pkgs = defaultdict(set)
    for pkg, mods in (cfg.get("pkg_aliases") or {}).items():
        np = norm_pkg(pkg)
        for m in mods:
            mod_to_pkgs[m.lower()].add(np)
    return mod_to_pkgs


def analyze_repo(repo_root, cfg):
    repo_root = os.path.abspath(os.path.expanduser(repo_root))
    if not os.path.isdir(repo_root):
        raise FileNotFoundError(f"Repository root not found: {repo_root}")

    declared = parse_requirements(repo_root)
    py_files, local_mods = discover_local_modules(repo_root, cfg)
    std = stdlib_names()
    win_mods = {m.lower() for m in cfg.get("windows_only_modules", [])}
    posix_mods = {m.lower() for m in cfg.get("posix_only_modules", [])}
    test_dirs = set(cfg.get("test_dirs", ["tests", "test"]))
    mod_to_pkgs = build_alias_lookup(cfg)
    cli_pkgs = {norm_pkg(p) for p in cfg.get("cli_only_packages", [])}

    runtime_imports = defaultdict(set)  # mod -> {rel_file}
    test_imports = defaultdict(set)
    platform_warnings = []

    for rel in py_files:
        fp = os.path.join(repo_root, rel)
        try:
            mods, plat = scan_file_imports(fp, rel, win_mods, posix_mods)
        except Exception:
            continue
        is_test = rel.split("/")[0] in test_dirs or os.path.basename(rel).startswith("test_")
        bucket = test_imports if is_test else runtime_imports
        for m in mods:
            if m in std or m in local_mods:
                continue
            bucket[m].add(rel)
        for mod, kind, ln in plat:
            platform_warnings.append({"file": rel, "line": ln, "module": mod, "platform": kind})

    def is_declared(mod):
        if norm_pkg(mod) in declared:
            return True
        return any(p in declared for p in mod_to_pkgs.get(mod, ()))

    missing = []
    for mod in sorted(runtime_imports):
        if not is_declared(mod) and mod not in win_mods and mod not in posix_mods:
            missing.append({"module": mod, "files": sorted(runtime_imports[mod])[:5]})

    all_imported = set(runtime_imports) | set(test_imports)
    possibly_unused = []
    for np, info in sorted(declared.items()):
        if np in cli_pkgs:
            continue
        aliases = {m.lower() for m in (cfg.get("pkg_aliases") or {}).get(np, [])}
        # Also match norm_pkg(mod) == np
        matched = any(norm_pkg(m) == np or m in aliases for m in all_imported)
        if not matched:
            possibly_unused.append({"package": info["raw"], "file": info["file"]})

    return {
        "repo": repo_root,
        "python_files": len(py_files),
        "declared_count": len(declared),
        "declared": declared,
        "missing_from_requirements": missing,
        "possibly_unused": possibly_unused,
        "unguarded_platform_imports": platform_warnings,
    }


def check_env(repo_root, cfg):
    res = analyze_repo(repo_root, cfg)
    installed = {norm_pkg(d.metadata["Name"]) for d in importlib.metadata.distributions() if d.metadata.get("Name")}
    missing_env = []
    present_env = []
    for np, info in sorted(res["declared"].items()):
        if np in installed:
            present_env.append(info["raw"])
        else:
            missing_env.append({"package": info["raw"], "file": info["file"], "marker": info["marker"]})

    sh_crlf = []
    skip = set(cfg.get("skip_dirs", []))
    for cur, dirs, files in os.walk(res["repo"]):
        dirs[:] = [d for d in dirs if d not in skip and not d.startswith(".")]
        for fn in files:
            if fn.endswith(".sh"):
                fp = os.path.join(cur, fn)
                try:
                    with open(fp, "rb") as f:
                        if b"\r\n" in f.read():
                            sh_crlf.append(os.path.relpath(fp, res["repo"]).replace("\\", "/"))
                except OSError:
                    pass

    return {
        "python_version": sys.version.split()[0],
        "platform": sys.platform,
        "venv_present": os.path.isdir(os.path.join(res["repo"], ".venv")),
        "installed_declared": len(present_env),
        "missing_in_current_env": missing_env,
        "shell_scripts_with_crlf": sh_crlf,
    }


def main():
    cfg = load_config()
    p = argparse.ArgumentParser(prog="dep_doctor.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("check", "env"):
        sp = sub.add_parser(name)
        sp.add_argument("--root", default=".")
        sp.add_argument("--json", action="store_true")
    a = p.parse_args()

    if a.cmd == "check":
        res = analyze_repo(a.root, cfg)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        print(f"Dep Doctor Check: {res['repo']} ({res['python_files']} .py files, {res['declared_count']} declared deps)")
        print(f"- Missing in requirements: {len(res['missing_from_requirements'])}")
        for m in res["missing_from_requirements"]:
            print(f"    ! {m['module']} (imported in {', '.join(m['files'])})")
        print(f"- Possibly unused declarations: {len(res['possibly_unused'])}")
        for u in res["possibly_unused"]:
            print(f"    ? {u['package']} ({u['file']})")
        print(f"- Unguarded platform imports: {len(res['unguarded_platform_imports'])}")
        for w in res["unguarded_platform_imports"]:
            print(f"    ! {w['file']}:{w['line']} imports {w['platform']}-only `{w['module']}` without try/platform guard")
        return 0

    if a.cmd == "env":
        res = check_env(a.root, cfg)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        print(f"Dep Doctor Env: Python {res['python_version']} on {res['platform']} | .venv={res['venv_present']}")
        print(f"- Declared deps installed here: {res['installed_declared']} | missing: {len(res['missing_in_current_env'])}")
        for m in res["missing_in_current_env"]:
            mk = f" [{m['marker']}]" if m["marker"] else ""
            print(f"    - {m['package']} ({m['file']}){mk}")
        if res["shell_scripts_with_crlf"]:
            print(f"- Shell scripts with CRLF: {', '.join(res['shell_scripts_with_crlf'])}")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
