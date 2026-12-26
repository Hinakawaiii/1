#!/usr/bin/env python3
"""api-smoke: zero-hook local HTTP readiness waiter & contract smoke runner (stdlib only)."""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.environ.get("PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULTS = {
    "loopback_hosts": ["localhost", "127.0.0.1", "::1", "[::1]"],
    "default_timeout_sec": 10,
    "default_wait_timeout_sec": 30,
    "default_interval_sec": 0.5,
    "max_body_preview": 240,
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg


def ensure_safe_target(url, allow_remote, cfg):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme: {parsed.scheme}")
    host = (parsed.hostname or "").lower()
    if not allow_remote and host not in {h.lower().strip("[]") for h in cfg.get("loopback_hosts", [])}:
        raise ValueError(f"Refusing non-loopback host '{host}' without --allow-remote")


def expand_env(obj):
    if isinstance(obj, str):
        return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", lambda m: os.environ.get(m.group(1), ""), obj)
    if isinstance(obj, dict):
        return {k: expand_env(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [expand_env(v) for v in obj]
    return obj


def http_call(method, url, headers=None, json_body=None, timeout=10.0):
    hdrs = dict(headers or {})
    data = None
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method.upper())
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            dt = (time.perf_counter() - t0) * 1000.0
            return resp.status, body, round(dt, 1), None
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace") if e.fp else ""
        dt = (time.perf_counter() - t0) * 1000.0
        return e.code, body, round(dt, 1), None
    except Exception as e:
        dt = (time.perf_counter() - t0) * 1000.0
        return None, "", round(dt, 1), str(e)


def resolve_dot_key(obj, dotted):
    cur = obj
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


def wait_ready(url, expect_status, expect_json, timeout_sec, interval_sec, allow_remote, cfg):
    ensure_safe_target(url, allow_remote, cfg)
    deadline = time.monotonic() + timeout_sec
    last_err = ""
    attempts = 0
    while True:
        attempts += 1
        status, body, dt, err = http_call("GET", url, timeout=min(5.0, timeout_sec))
        ok = err is None and status == expect_status
        if ok and expect_json:
            try:
                parsed = json.loads(body)
            except Exception as e:
                ok = False
                last_err = f"invalid JSON: {e}"
            else:
                for kv in expect_json:
                    k, v = kv.split("=", 1)
                    found, actual = resolve_dot_key(parsed, k)
                    if not found or str(actual) != v:
                        ok = False
                        last_err = f"expected {k}={v}, got {actual!r}"
                        break
        elif not ok:
            last_err = err or f"status={status}"

        if ok:
            return {"ready": True, "attempts": attempts, "status": status, "ms": dt}
        if time.monotonic() >= deadline:
            return {"ready": False, "attempts": attempts, "error": last_err}
        time.sleep(interval_sec)


def percentile(vals, p):
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return s[idx]


def run_suite(suite_path, base_url, repeat, allow_remote, cfg):
    ensure_safe_target(base_url, allow_remote, cfg)
    with open(suite_path, encoding="utf-8") as f:
        cases = json.load(f)
    if not isinstance(cases, list):
        raise ValueError("Suite file must contain a JSON array of test cases")

    preview_cap = int(cfg.get("max_body_preview", 240))
    req_timeout = float(cfg.get("default_timeout_sec", 10))
    results = []
    latencies = []

    for _ in range(max(1, repeat)):
        for idx, raw_case in enumerate(cases, 1):
            case = expand_env(raw_case)
            name = case.get("name") or f"case-{idx}"
            method = case.get("method", "GET")
            path = case.get("path", "/")
            url = urllib.parse.urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))
            ensure_safe_target(url, allow_remote, cfg)

            status, body, dt, err = http_call(
                method, url, headers=case.get("headers"), json_body=case.get("json"), timeout=req_timeout
            )
            latencies.append(dt)
            failures = []
            if err:
                failures.append(f"transport error: {err}")
            exp_status = case.get("expect_status", 200)
            if status is not None and status != exp_status:
                failures.append(f"status {status} != {exp_status}")

            exp_keys = case.get("expect_keys") or []
            exp_eq = case.get("expect_equals") or {}
            if exp_keys or exp_eq:
                try:
                    parsed = json.loads(body)
                except Exception as e:
                    failures.append(f"response is not valid JSON: {e}")
                else:
                    for k in exp_keys:
                        found, _ = resolve_dot_key(parsed, k)
                        if not found:
                            failures.append(f"missing JSON key '{k}'")
                    for k, v in exp_eq.items():
                        found, actual = resolve_dot_key(parsed, k)
                        if not found or actual != v:
                            failures.append(f"{k}: {actual!r} != {v!r}")

            max_ms = case.get("max_ms")
            if max_ms is not None and dt > float(max_ms):
                failures.append(f"latency {dt}ms > max_ms {max_ms}ms")

            results.append({
                "name": name,
                "ok": not failures,
                "status": status,
                "ms": dt,
                "failures": failures,
                "body_preview": body[:preview_cap] if failures else "",
            })

    passed = sum(1 for r in results if r["ok"])
    return {
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "p50_ms": percentile(latencies, 50),
        "p95_ms": percentile(latencies, 95),
        "results": results,
    }


def main():
    cfg = load_config()
    p = argparse.ArgumentParser(prog="api_smoke.py")
    sub = p.add_subparsers(dest="cmd", required=True)

    pw = sub.add_parser("wait")
    pw.add_argument("--url", required=True)
    pw.add_argument("--expect-status", type=int, default=200)
    pw.add_argument("--expect-json", action="append", default=[])
    pw.add_argument("--timeout", type=float, default=float(cfg.get("default_wait_timeout_sec", 30)))
    pw.add_argument("--interval", type=float, default=float(cfg.get("default_interval_sec", 0.5)))
    pw.add_argument("--allow-remote", action="store_true")
    pw.add_argument("--json", action="store_true")

    pr = sub.add_parser("run")
    pr.add_argument("--suite", required=True)
    pr.add_argument("--base-url", required=True)
    pr.add_argument("--repeat", type=int, default=1)
    pr.add_argument("--allow-remote", action="store_true")
    pr.add_argument("--json", action="store_true")

    a = p.parse_args()
    if a.cmd == "wait":
        res = wait_ready(a.url, a.expect_status, a.expect_json, a.timeout, a.interval, a.allow_remote, cfg)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            if res["ready"]:
                print(f"READY in {res['attempts']} attempt(s) ({res['ms']}ms, status={res['status']})")
            else:
                print(f"TIMEOUT after {res['attempts']} attempt(s): {res['error']}")
        return 0 if res["ready"] else 1

    if a.cmd == "run":
        res = run_suite(a.suite, a.base_url, a.repeat, a.allow_remote, cfg)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"API Smoke: {res['passed']}/{res['total']} passed (p50={res['p50_ms']}ms, p95={res['p95_ms']}ms)")
            for r in res["results"]:
                tag = "PASS" if r["ok"] else "FAIL"
                print(f"  [{tag}] {r['name']} ({r['ms']}ms, status={r['status']})")
                for fl in r["failures"]:
                    print(f"    ! {fl}")
        return 1 if res["failed"] else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
