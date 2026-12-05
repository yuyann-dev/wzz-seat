#!/usr/bin/env python3
"""
parse_har.py — 解析上游自习室小程序抓包 HAR，提取凭证与上游接口清单。

用法：
    python3 parse_har.py 路径/抓包.har [--out ../backend/private]

产出（写入 --out 目录，不进 Git）：
    har_report.json      hosts / 接口清单 / 鉴权头名 / 入参响应样例
    credentials.draft.json  token、UA 草稿（完整值仅落本地，终端脱敏）

安全：终端只打印脱敏摘要；完整凭证只写本地文件。
"""
import json
import re
import sys
from pathlib import Path

# 疑似鉴权头（小写匹配）
AUTH_HEADERS = {"authorization", "token", "x-token", "accesstoken", "access-token", "cookie", "x-access-token"}
# 与业务无关的 host（微信/统计/CDN/日志），归类时剔除
IGNORE_HOST = re.compile(r"(weixin|qq\.com|wx\.qlogo|umeng|sentry|google|cdn|aliyuncs\.com/oss|myqcloud|tencentcloud|beacon|cnzz)", re.I)


def _mask(v: str) -> str:
    if not v:
        return ""
    return v[:8] + "…" + f"(len={len(v)})" if len(v) > 12 else "***"


def load_har(path: str) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    return data.get("log", {}).get("entries", [])


def parse(entries: list):
    hosts, endpoints, auth = {}, [], {}
    ua = ""

    for e in entries:
        req = e.get("request", {})
        url = req.get("url", "")
        method = req.get("method", "")
        if not url:
            continue
        host = re.sub(r"^https?://", "", url).split("/")[0]
        if IGNORE_HOST.search(host):
            continue
        hosts[host] = hosts.get(host, 0) + 1

        headers = {h["name"].lower(): h["value"] for h in req.get("headers", [])}
        if headers.get("user-agent"):
            ua = headers["user-agent"]

        # 收集鉴权头名与脱敏值
        for k, v in headers.items():
            if k in AUTH_HEADERS and v:
                auth.setdefault(k, v)

        # 请求体样例
        post = req.get("postData", {})
        req_body = post.get("text", "") or ""
        try:
            req_body = json.loads(req_body) if req_body else None
        except json.JSONDecodeError:
            pass

        # 响应样例（截断）
        resp = e.get("response", {})
        resp_text = resp.get("content", {}).get("text", "")
        try:
            resp_text = json.loads(resp_text) if resp_text else None
        except json.JSONDecodeError:
            resp_text = (resp_text or "")[:200]

        endpoints.append({
            "host": host,
            "method": method,
            "path": re.sub(r"^https?://[^/]+", "", url),
            "reqBody": req_body,
            "respBody": resp_text,
            "status": resp.get("status"),
        })

    return hosts, endpoints, auth, ua


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    har_path = sys.argv[1]
    out_dir = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else Path(__file__).parent.parent / "backend" / "private"
    out_dir.mkdir(parents=True, exist_ok=True)

    entries = load_har(har_path)
    hosts, endpoints, auth, ua = parse(entries)

    # 业务 host：请求量最高的非忽略域名
    biz_host = sorted(hosts.items(), key=lambda x: -x[1])[:1]
    report = {
        "entries": len(entries),
        "hosts": hosts,
        "businessHost": biz_host[0][0] if biz_host else "",
        "authHeaderNames": list(auth.keys()),
        "userAgent": ua,
        "endpoints": endpoints,
    }
    (out_dir / "har_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    draft = {"base_url": "", "token": "", "ua": ua}
    # 优先把 authorization / token 的值取作 token 草稿
    for k in ("authorization", "token", "x-token", "x-access-token"):
        if auth.get(k):
            draft["token"] = auth[k]
            break
    (out_dir / "credentials.draft.json").write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")

    # 终端脱敏摘要
    print(f"请求条数: {len(entries)}")
    print(f"业务 host: {report['businessHost']}")
    print(f"hosts: {hosts}")
    print(f"鉴权头: {list(auth.keys())}")
    print(f"UA: {_mask(ua)}")
    if draft["token"]:
        print(f"token 草稿: {_mask(draft['token'])}")
    print(f"\n接口清单（{len(endpoints)} 条）已写入 {out_dir/'har_report.json'}")
    for ep in endpoints[:30]:
        print(f"  {ep['method']:5} {ep['host']}{ep['path']}  -> {ep['status']}")


if __name__ == "__main__":
    main()
