#!/usr/bin/env python3
"""theme-studio: zero-hook Antigravity theme validator, deriver, and packager (stdlib only)."""
import argparse
import json
import os
import re
import sys
import zipfile

ROOT = os.environ.get("PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULTS = {
    "min_contrast_aa": 4.5,
    "strict_contrast": 5.4,
    "min_contrast_comment": 3.0,
    "allowed_xml_namespaces": ["http://www.w3.org/2000/svg", "http://www.w3.org/1999/xlink"],
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg


def parse_hex_rgba(hex_str):
    s = hex_str.strip().lstrip("#")
    if len(s) == 6:
        r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
        return r / 255.0, g / 255.0, b / 255.0, 1.0
    if len(s) == 8:
        r, g, b, a = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), int(s[6:8], 16)
        return r / 255.0, g / 255.0, b / 255.0, a / 255.0
    raise ValueError(f"Unsupported hex color: {hex_str}")


def blend_over(fg_hex, bg_hex):
    fr, fg, fb, fa = parse_hex_rgba(fg_hex)
    br, bg, bb, _ = parse_hex_rgba(bg_hex)
    r = fr * fa + br * (1.0 - fa)
    g = fg * fa + bg * (1.0 - fa)
    b = fb * fa + bb * (1.0 - fa)
    return r, g, b


def _lin(c):
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def contrast_ratio(fg_hex, bg_hex):
    fr, fg, fb = blend_over(fg_hex, bg_hex)
    br, bg, bb, _ = parse_hex_rgba(bg_hex)
    l1 = 0.2126 * _lin(fr) + 0.7152 * _lin(fg) + 0.0722 * _lin(fb)
    l2 = 0.2126 * _lin(br) + 0.7152 * _lin(bg) + 0.0722 * _lin(bb)
    hi, lo = max(l1, l2), min(l1, l2)
    return round((hi + 0.05) / (lo + 0.05), 2)


def _mix_hex(hex1, hex2, weight1):
    r1, g1, b1, _ = parse_hex_rgba(hex1)
    r2, g2, b2, _ = parse_hex_rgba(hex2)
    r = round((r1 * weight1 + r2 * (1 - weight1)) * 255)
    g = round((g1 * weight1 + g2 * (1 - weight1)) * 255)
    b = round((b1 * weight1 + b2 * (1 - weight1)) * 255)
    return f"#{r:02X}{g:02X}{b:02X}"


def check_theme_contrast(theme_path, cfg):
    with open(theme_path, encoding="utf-8") as f:
        data = json.load(f)
    seeds = data.get("seeds") or {}
    syntax = data.get("syntax") or {}
    bg = seeds.get("background", "#000000")
    card = seeds.get("card", bg)
    min_aa = float(cfg.get("min_contrast_aa", 4.5))
    min_com = float(cfg.get("min_contrast_comment", 3.0))

    checks = [
        ("foreground/bg", seeds.get("foreground"), bg, min_aa),
        ("primary/bg", seeds.get("primary"), bg, min_aa),
        ("primaryForeground/primary", seeds.get("primaryForeground"), seeds.get("primary"), min_aa),
        ("codeForeground/bg", seeds.get("codeForeground"), bg, min_aa),
        ("link/bg", seeds.get("link"), bg, min_aa),
        ("success/bg", seeds.get("success"), bg, min_aa),
        ("warning/bg", seeds.get("warning"), bg, min_aa),
        ("error/bg", seeds.get("error"), bg, min_aa),
        ("foreground/card", seeds.get("foreground"), card, min_aa),
    ]
    for tok, col in syntax.items():
        thr = min_com if tok == "comment" else min_aa
        checks.append((f"syntax.{tok}/bg", col, bg, thr))

    failures = []
    min_seen = 21.0
    for label, fg, target_bg, thr in checks:
        if not fg or not target_bg:
            continue
        ratio = contrast_ratio(fg, target_bg)
        min_seen = min(min_seen, ratio)
        if ratio < thr:
            failures.append({"pair": label, "ratio": ratio, "required": thr, "fg": fg, "bg": target_bg})

    return {
        "file": os.path.basename(theme_path),
        "id": data.get("id"),
        "mode": data.get("mode"),
        "min_ratio": min_seen,
        "failures": failures,
    }


def derive_cli_and_ide(theme_path):
    with open(theme_path, encoding="utf-8") as f:
        t = json.load(f)
    tid = t["id"]
    mode = t.get("mode", "dark")
    is_light = mode == "light"
    seeds = t["seeds"]
    syn = t["syntax"]
    bg = seeds["background"]
    fg = seeds["foreground"]
    display_name = " ".join(w.capitalize() for w in tid.split("-"))

    cli = {
        "name": display_name,
        "base": "light" if is_light else "dark",
        "light": is_light,
        "paintScreen": True,
        "cursor": seeds["primary"],
        "colors": {
            "bg": bg,
            "fg": fg,
            "accent": seeds["primary"],
            "border": _mix_hex(fg, bg, 0.22),
            "userFg": seeds["link"],
            "agentFg": seeds["success"],
            "addFg": seeds["success"],
            "addBg": _mix_hex(seeds["success"], bg, 0.14),
            "addWordBg": _mix_hex(seeds["success"], bg, 0.25),
            "removeFg": seeds["error"],
            "removeBg": _mix_hex(seeds["error"], bg, 0.14),
            "removeWordBg": _mix_hex(seeds["error"], bg, 0.25),
            "lineNumFg": syn.get("comment", _mix_hex(fg, bg, 0.5)),
            "toolFg": seeds["warning"],
            "taskFg": seeds["primary"],
            "errorFg": seeds["error"],
            "warningFg": seeds["warning"],
            "linkFg": seeds["link"],
            "mutedFg": syn.get("punctuation", _mix_hex(fg, bg, 0.72)),
            "dimFg": syn.get("comment", _mix_hex(fg, bg, 0.5)),
            "hoverBg": seeds.get("card", bg),
            "searchBg": _mix_hex(seeds["primary"], bg, 0.25),
            "searchActiveBg": _mix_hex(seeds["primary"], bg, 0.38),
        },
        "code": {
            "keyword": syn.get("keyword", seeds["primary"]),
            "string": syn.get("string", seeds["success"]),
            "comment": syn.get("comment", fg),
            "number": syn.get("number", seeds["warning"]),
            "type": syn.get("className", seeds["warning"]),
            "func": syn.get("function", seeds["link"]),
            "atom": syn.get("constant", seeds["primary"]),
            "variable": syn.get("variable", fg),
            "builtin": syn.get("builtin", seeds["link"]),
            "operator": syn.get("operator", fg),
            "meta": syn.get("attrName", seeds["warning"]),
            "property": syn.get("property", seeds["primary"]),
            "tag": syn.get("tag", seeds["error"]),
        },
    }

    sb = seeds.get("sidebar", bg)
    sb_strong = seeds.get("sidebarStrong", sb)
    ide = {
        "$schema": "vscode://schemas/color-theme",
        "name": display_name,
        "type": "light" if is_light else "dark",
        "colors": {
            "editor.background": bg,
            "editor.foreground": fg,
            "sideBar.background": sb,
            "sideBar.foreground": fg,
            "sideBar.border": seeds.get("border", _mix_hex(fg, bg, 0.15)),
            "activityBar.background": sb_strong,
            "activityBar.foreground": seeds["primary"],
            "titleBar.activeBackground": sb_strong,
            "titleBar.activeForeground": fg,
            "statusBar.background": sb_strong,
            "statusBar.foreground": syn.get("punctuation", fg),
            "editorGroupHeader.tabsBackground": sb,
            "tab.activeBackground": bg,
            "tab.activeForeground": fg,
            "tab.activeBorderTop": seeds["primary"],
            "tab.inactiveBackground": sb,
            "tab.inactiveForeground": syn.get("comment", fg),
            "panel.background": sb,
            "panel.border": seeds.get("border", _mix_hex(fg, bg, 0.15)),
            "button.background": seeds["primary"],
            "button.foreground": seeds.get("primaryForeground", bg),
            "textLink.foreground": seeds["link"],
            "editorLineNumber.foreground": syn.get("comment", fg),
            "editorLineNumber.activeForeground": seeds["primary"],
            "editorCursor.foreground": seeds["primary"],
            "focusBorder": seeds["primary"],
        },
        "tokenColors": [
            {"scope": ["comment", "punctuation.definition.comment"], "settings": {"foreground": syn.get("comment", fg), "fontStyle": "italic"}},
            {"scope": ["keyword", "storage.type", "storage.modifier"], "settings": {"foreground": syn.get("keyword", seeds["primary"])}},
            {"scope": ["string", "string.quoted"], "settings": {"foreground": syn.get("string", seeds["success"])}},
            {"scope": ["constant.numeric"], "settings": {"foreground": syn.get("number", seeds["warning"])}},
            {"scope": ["constant.language", "constant.character"], "settings": {"foreground": syn.get("constant", seeds["primary"])}},
            {"scope": ["entity.name.function", "support.function"], "settings": {"foreground": syn.get("function", seeds["link"])}},
            {"scope": ["entity.name.type", "entity.name.class", "support.class"], "settings": {"foreground": syn.get("className", seeds["warning"])}},
            {"scope": ["variable", "variable.other"], "settings": {"foreground": syn.get("variable", fg)}},
            {"scope": ["variable.other.property", "support.type.property-name"], "settings": {"foreground": syn.get("property", seeds["primary"])}},
            {"scope": ["entity.name.tag"], "settings": {"foreground": syn.get("tag", seeds["error"])}},
            {"scope": ["entity.other.attribute-name"], "settings": {"foreground": syn.get("attrName", seeds["warning"])}},
            {"scope": ["keyword.operator", "punctuation"], "settings": {"foreground": syn.get("operator", fg)}},
        ],
    }
    return tid, cli, ide


def audit_svgs(root, cfg):
    assets = os.path.join(os.path.abspath(root), "assets")
    if not os.path.isdir(assets):
        return {"svg_count": 0, "issues": []}
    allowed = set(cfg.get("allowed_xml_namespaces", []))
    issues = []
    count = 0
    for fn in sorted(os.listdir(assets)):
        if not fn.lower().endswith(".svg"):
            continue
        count += 1
        fp = os.path.join(assets, fn)
        with open(fp, encoding="utf-8", errors="replace") as f:
            txt = f.read()
        if re.search(r"<script\b", txt, re.IGNORECASE):
            issues.append({"file": fn, "issue": "contains <script>"})
        for url in re.findall(r"https?://[^\s\"'<>)]+", txt, re.IGNORECASE):
            if url not in allowed:
                issues.append({"file": fn, "issue": f"external URL: {url}"})
        if ("@keyframes" in txt or "animation:" in txt) and "prefers-reduced-motion" not in txt:
            issues.append({"file": fn, "issue": "CSS animation missing prefers-reduced-motion"})
    return {"svg_count": count, "issues": issues}


def package_theme_zip(root, out_zip):
    root = os.path.abspath(os.path.expanduser(root))
    include_top = ["plugin.json", "LICENSE", "README.md"]
    include_dirs = ["themes", "cli-themes", "ide-themes", "assets", "docs"]
    written = 0
    os.makedirs(os.path.dirname(os.path.abspath(out_zip)), exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fn in include_top:
            fp = os.path.join(root, fn)
            if os.path.isfile(fp):
                zf.write(fp, arcname=fn)
                written += 1
        for d in include_dirs:
            dp = os.path.join(root, d)
            if not os.path.isdir(dp):
                continue
            for cur, _, files in os.walk(dp):
                for fn in sorted(files):
                    fp = os.path.join(cur, fn)
                    rel = os.path.relpath(fp, root).replace("\\", "/")
                    zf.write(fp, arcname=rel)
                    written += 1
    return written


def main():
    cfg = load_config()
    p = argparse.ArgumentParser(prog="theme_studio.py")
    sub = p.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("contrast")
    p1.add_argument("--root", default=".")
    p1.add_argument("--json", action="store_true")

    p2 = sub.add_parser("audit-svg")
    p2.add_argument("--root", default=".")
    p2.add_argument("--json", action="store_true")

    p3 = sub.add_parser("derive")
    p3.add_argument("--theme", required=True)
    p3.add_argument("--out-root", default=".")
    p3.add_argument("--apply", action="store_true")

    p4 = sub.add_parser("package")
    p4.add_argument("--root", default=".")
    p4.add_argument("--out", required=True)

    a = p.parse_args()
    if a.cmd == "contrast":
        tdir = os.path.join(os.path.abspath(a.root), "themes")
        results = [check_theme_contrast(os.path.join(tdir, fn), cfg)
                   for fn in sorted(os.listdir(tdir)) if fn.endswith(".json")] if os.path.isdir(tdir) else []
        if a.json:
            print(json.dumps(results, ensure_ascii=False, indent=2))
            return 0
        fails = 0
        for r in results:
            status = "PASS" if not r["failures"] else f"FAIL({len(r['failures'])})"
            print(f"- {r['file']} [{status}] min_ratio={r['min_ratio']}:1")
            for fl in r["failures"]:
                fails += 1
                print(f"    ! {fl['pair']}: {fl['ratio']}:1 < {fl['required']}:1 ({fl['fg']} on {fl['bg']})")
        return 1 if fails else 0

    if a.cmd == "audit-svg":
        res = audit_svgs(a.root, cfg)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        print(f"SVG Audit: {res['svg_count']} files, {len(res['issues'])} issues")
        for iss in res["issues"]:
            print(f"  ! {iss['file']}: {iss['issue']}")
        return 1 if res["issues"] else 0

    if a.cmd == "derive":
        tid, cli, ide = derive_cli_and_ide(a.theme)
        out_root = os.path.abspath(a.out_root)
        cli_path = os.path.join(out_root, "cli-themes", f"{tid}.json")
        ide_path = os.path.join(out_root, "ide-themes", f"{tid}-color-theme.json")
        print(f"Derive '{tid}' [{'APPLIED' if a.apply else 'DRY-RUN'}]:")
        print(f"  CLI -> {cli_path}")
        print(f"  IDE -> {ide_path}")
        if a.apply:
            os.makedirs(os.path.dirname(cli_path), exist_ok=True)
            os.makedirs(os.path.dirname(ide_path), exist_ok=True)
            with open(cli_path, "w", encoding="utf-8") as f:
                json.dump(cli, f, ensure_ascii=False, indent=2)
                f.write("\n")
            with open(ide_path, "w", encoding="utf-8") as f:
                json.dump(ide, f, ensure_ascii=False, indent=2)
                f.write("\n")
        return 0

    if a.cmd == "package":
        cnt = package_theme_zip(a.root, a.out)
        print(f"Packaged {cnt} files -> {a.out}")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
