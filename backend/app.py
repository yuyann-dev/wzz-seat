"""
自习室远程选座助手 · 后端代理

职责：
- 站点口令校验（首次自设，哈希存储，不明文）
- 平台凭证（token + UA + appId）托管在 private/，向上游转发时附带
- 上游接口转发（路由表 ROUTES，规格见 docs/API.md）
- mock 开关：骨架阶段返回内置示例数据，不请求上游

部署：独立 venv、独立系统用户，仅监听 127.0.0.1，由 nginx 反代。
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import base64
import time
import datetime
from pathlib import Path

import requests
import yaml
from flask import Flask, jsonify, request, send_from_directory

BASE_DIR = Path(__file__).parent
PRIVATE_DIR = BASE_DIR / "private"
PRIVATE_DIR.mkdir(exist_ok=True)
CONFIG_FILE = BASE_DIR / "config.yaml"
CRED_FILE = PRIVATE_DIR / "credentials.json"   # token / UA / appId（不进 Git）
AUTH_FILE = PRIVATE_DIR / "auth.json"          # 口令哈希（不进 Git）
FRONTEND_DIR = BASE_DIR.parent / "frontend"

CFG = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8")) if CONFIG_FILE.exists() else {}
MOCK = CFG.get("mock", True)
UPSTREAM = CFG.get("upstream", {})

app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="")


# ---------------- 凭证与口令 ----------------

def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def load_credentials():
    return _load_json(CRED_FILE)


def save_credentials(data: dict):
    CRED_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(CRED_FILE, 0o600)


def _creds_from_har_text(text: str) -> dict:
    """从 HAR 文本里提取 Bearer token / UA / appId；提取不到就留空。"""
    out = {"token": "", "ua": "", "appId": ""}
    try:
        har = json.loads(text)
        entries = har.get("log", {}).get("entries", [])
    except Exception:
        entries = []
    for e in entries:
        for h in e.get("request", {}).get("headers", []):
            name = (h.get("name") or "").lower()
            val = h.get("value") or ""
            if name == "authorization" and val.startswith("Bearer "):
                out["token"] = val
            elif name == "user-agent" and not out["ua"]:
                out["ua"] = val
        for q in e.get("request", {}).get("queryString", []):
            if q.get("name") == "appId":
                out["appId"] = q.get("value") or ""
    return out


def _probe_credentials(cred: dict):
    """用给定凭证打一次年卡接口，返回 (是否可用, 上游响应)。"""
    base = (UPSTREAM.get("base_url") or cred.get("base_url", "")).rstrip("/")
    headers = {
        "Authorization": cred.get("token", ""),
        "User-Agent": cred.get("ua", ""),
        "xweb_xhr": "1",
        "Referer": f"https://servicewechat.com/{cred.get('appId', '')}/215/page-frame.html",
    }
    try:
        r = requests.get(base + "/opsli-boot/api/v1/applet/card/user_cards",
                         headers=headers, params={"appId": cred.get("appId", "")}, timeout=15)
        d = r.json()
        return d.get("success") is not False, d
    except Exception as ex:
        return False, {"msg": f"上游请求异常: {ex}"}


def _list_hars() -> dict:
    files = []
    for p in sorted(PRIVATE_DIR.glob("*.har"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            txt = p.read_text(encoding="utf-8-sig", errors="replace")
            cred = _creds_from_har_text(txt)
            exp = _exp_of_token(cred["token"])
            now = time.time()
            files.append({
                "file": p.name, "name": p.name,
                "sizeMB": round(p.stat().st_size / 1024 / 1024, 1),
                "mtimeStr": datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
                "exp": exp,
                "expStr": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(exp)) if exp else None,
                "daysLeft": round((exp - now) / 86400, 1) if exp else None,
                "expired": bool(exp and exp < now),
                "hasUa": bool(cred["ua"]),
            })
        except Exception:
            continue
    return {"ok": True, "files": files, "dirs": [str(PRIVATE_DIR)]}


def _save_token(body: dict) -> dict:
    cred = load_credentials()
    token = (body.get("token") or "").strip()
    ua = (body.get("ua") or "").strip()

    if body.get("harText"):
        c = _creds_from_har_text(body["harText"])
        token = token or c["token"]
        ua = ua or c["ua"]
        if c["appId"]:
            cred["appId"] = c["appId"]
    elif body.get("harPath"):
        p = PRIVATE_DIR / Path(body["harPath"]).name
        if p.exists():
            c = _creds_from_har_text(p.read_text(encoding="utf-8-sig", errors="replace"))
            token = token or c["token"]
            ua = ua or c["ua"]

    if not token:
        return {"ok": False, "alive": False, "msg": "没解析到 Bearer token，请粘贴新的抓包或 token"}

    new = dict(cred)
    new["token"] = token
    if ua:
        new["ua"] = ua

    ok, resp = _probe_credentials(new)
    if not ok:
        return {"ok": False, "alive": False,
                "msg": "新凭证校验失败：" + (resp.get("msg") or "上游拒绝，请核对 token / UA")}

    save_credentials(new)
    exp = _exp_of_token(token)
    return {"ok": True, "alive": True, "msg": "凭证已更新并通过上游校验",
            "token": {"expStr": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(exp)) if exp else None,
                      "daysLeft": round((exp - time.time()) / 86400, 1) if exp else None,
                      "myUserId": _jwt_userid()}}


def _hash_password(password: str, salt: str) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000)
    return dk.hex()


def get_auth():
    return _load_json(AUTH_FILE)


def is_password_set() -> bool:
    return bool(get_auth().get("hash"))


def set_password(password: str):
    """仅供部署时一次性预置口令；站点不提供任何设置/修改口令的 HTTP 入口。"""
    salt = secrets.token_hex(16)
    auth = {"salt": salt, "hash": _hash_password(password, salt)}
    AUTH_FILE.write_text(json.dumps(auth, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(AUTH_FILE, 0o600)


def verify_password(password: str) -> bool:
    auth = get_auth()
    if not auth.get("hash"):
        return False
    return hmac.compare_digest(_hash_password(password, auth["salt"]), auth["hash"])


def _client_key() -> str:
    return request.headers.get("X-Access-Key", "")


def _authed() -> bool:
    auth = get_auth()
    if not auth.get("hash"):
        return False
    return secrets.compare_digest(_client_key(), auth.get("session", ""))


def _issue_session() -> str:
    key = secrets.token_urlsafe(32)
    auth = get_auth()
    auth["session"] = key
    AUTH_FILE.write_text(json.dumps(auth, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(AUTH_FILE, 0o600)
    return key


# ---------------- 上游路由表（规格见 docs/API.md） ----------------
#
# action:
#   method  上游 HTTP 方法
#   path    上游路径（不含域名）
#   rename  前端参数名 -> 上游参数名
#   times   True 时把 date+start/end 拼成 startTime/endTime
ROUTES = {
    "stores":    {"method": "GET",  "path": "/opsli-boot/api/v1/applet/fp/store/org/getStoreBrief",
                  "defaults": {"pageNo": "1", "pageSize": "500",
                               "lon": "", "lat": ""}},
    "store":     {"method": "GET",  "path": "/opsli-boot/api/v1/applet/sp/store/org/getStoreDetail",
                  "rename": {"storeId": "id"}},
    "seats":      {"method": "GET",  "path": "/opsli-boot/api/v1/applet/store/live_situation/query",
                  "times": True},
    "live":      {"method": "GET",  "path": "/opsli-boot/api/v1/applet/store/live_situation/query",
                  "times": True},
    "occupancy": {"method": "GET",  "path": "/opsli-boot/api/v1/applet/seat/querySeatSpareTime",
                  "times": True, "time_fields": {"start": "studyBeginTime", "end": "studyEndTime"}},
    "order":     {"method": "GET",  "path": "/opsli-boot/api/v1/applet/seat/order/queryOrderDetails"},
    "orders":    {"method": "GET",  "path": "/opsli-boot/api/v1/applet/seat/order/querySeatOrderList"},
    "cards":     {"method": "GET",  "path": "/opsli-boot/api/v1/applet/card/user_cards"},
    "availStores": {"method": "GET", "path": "/opsli-boot/api/v1/applet/card/available-stores",
                  "defaults": {"currentPage": "1", "pageSize": "1000"}},
    "door":      {"method": "POST", "path": "/opsli-boot/api/v1/applet/seat/order/openDoor/judgment_condition"},
    "light":     {"method": "POST", "path": "/opsli-boot/api/v1/applet/seat/order/openLight"},
    "chooseSeat": {"method": "POST", "path": "/opsli-boot/api/v1/applet/seat/order/chooseSeatNow"},
    "isOpen":    {"method": "GET",  "path": "/opsli-boot/api/v1/applet/store/live_situation/iz_open"},
    "areas":     {"method": "GET",  "path": "/opsli-boot/api/v1/applet/fp/store/org/getStoreArea"},
    "cardDetail": {"method": "GET", "path": "/opsli-boot/api/v1/applet/card/userCards/detail"},
    "cardFlow":  {"method": "GET",  "path": "/opsli-boot/api/v1/applet/card/user_card_detail"},
    "weeklyCancel": {"method": "GET", "path": "/opsli-boot/api/v1/applet/seat/order/queryWeeklyCancelCount"},
    "prices":    {"method": "GET",  "path": "/opsli-boot/api/v1/applet/store-space-booking-prices/list"},
    "cancelRule": {"method": "GET",  "path": "/opsli-boot/api/v1/applet/seat/order/{storeId}/queryCancelRule",
                  "path_param": "storeId"},
}

# 已规划、但平台接口本次抓包未触发，先返回 501，待补抓/反编译后接入。
NOT_IMPLEMENTED = {
    "agenda", "book", "settle", "changeSeat", "extend",
    "checkin", "leave", "cancel",
}

TOKEN_INVALID_CODES = {12002}


def _upstream(action: str, query: dict, body: dict | None):
    cred = load_credentials()
    base = (UPSTREAM.get("base_url") or cred.get("base_url", "")).rstrip("/")
    if not base:
        return {"ok": False, "msg": "上游地址未配置（待抓包）"}, 502

    exp = _jwt_exp()
    if exp and exp < time.time():
        return {"ok": False, "msg": "平台登录态已过期（token 到期），需重新抓包更新托管凭证"}, 401

    route = ROUTES[action]
    referer = f"https://servicewechat.com/{cred.get('appId', '')}/215/page-frame.html"
    headers = {
        "Authorization": cred.get("token", ""),
        "User-Agent": cred.get("ua", ""),
        "Content-Type": "application/json",
        "Accept": "*/*",
        "xweb_xhr": "1",
        "Referer": referer,
    }

    q = dict(query)
    q["appId"] = cred.get("appId") or CFG.get("appId", "")
    for k, v in (route.get("defaults") or {}).items():
        q.setdefault(k, v)

    for old, new in (route.get("rename") or {}).items():
        if old in q:
            q[new] = q.pop(old)

    if route.get("times"):
        date = q.pop("date", "")
        start = q.pop("start", "")
        end = q.pop("end", "")
        tf = route.get("time_fields") or {"start": "startTime", "end": "endTime"}
        if date and start:
            q[tf["start"]] = f"{date} {start}:00"
        if date and end:
            q[tf["end"]] = f"{date} {end}:00"
        q.setdefault("chooseWay", "1")

    path = route["path"]
    pp = route.get("path_param")
    if pp:
        path = path.replace("{" + pp + "}", str(q.pop(pp, "")))

    try:
        resp = requests.request(
            route["method"], base + path,
            headers=headers, params=q, json=body or None, timeout=15,
        )
        data = resp.json()
    except Exception as ex:  # 网络/解析异常
        return {"ok": False, "msg": f"上游请求异常: {ex}"}, 502

    if isinstance(data, dict) and data.get("code") in TOKEN_INVALID_CODES:
        return {"ok": False, "msg": "平台登录态已失效，需更新托管凭证", "upstream": data}, 401

    return data, 200


# ---------------- 归一化适配：上游原始结构 -> 前端期望结构 ----------------

def _payload_of_token(tok: str) -> dict:
    if tok.startswith("Bearer "):
        tok = tok[7:]
    try:
        payload = tok.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))
    except Exception:
        return {}


def _jwt_userid() -> str:
    return str(_payload_of_token(load_credentials().get("token", "")).get("userid", ""))


def _jwt_payload() -> dict:
    return _payload_of_token(load_credentials().get("token", ""))


def _jwt_exp() -> int:
    """token 过期时间戳；解析不到返回 0。"""
    return int(_jwt_payload().get("exp", 0) or 0)


def _exp_of_token(tok: str) -> int:
    return int(_payload_of_token(tok).get("exp", 0) or 0)


def _norm_card(c: dict) -> dict:
    return {
        "userCardId": c.get("userCardId"),
        "name": c.get("cardName") or "年卡",
        "remain": c.get("remainValue"),
        "remainUnit": "天",
        "expiredTime": c.get("expiredTime"),
        "statusLabel": "有效" if c.get("status") == 1 else "失效",
        "usable": c.get("status") == 1,
        "cardTypeCode": c.get("cardTypeCode"),
        "showImage": c.get("showImage"),
    }


def adapt(action: str, data, area_map: dict | None = None, brief_map: dict | None = None):
    """按 action 把上游 data 归一化成前端读取的结构。失败/空数据原样返回。"""
    area_map = area_map or {}
    brief_map = brief_map or {}
    if action == "stores":
        rows = (data or {}).get("storeBriefList") or []
        stores = [{
            "storeId": r.get("id"),
            "storeName": r.get("storeName") or "",
            "city": area_map.get(r.get("cityId"), "") or r.get("cityName") or "",
            "cityId": r.get("cityId"),
            "addr": r.get("storeAreaAll") or r.get("storeAreaTotal") or "",
            "bizTime": (r.get("businessStartTime") or "") + "~" + (r.get("businessEndTime") or ""),
            "seatAll": r.get("storeSeatAll"),
            "seatUsed": r.get("storeSeatUsed"),
            "photos": r.get("storePhotoAll") or [],
        } for r in rows]
        by_city = {}
        for s in stores:
            by_city.setdefault(s["city"] or "其它", []).append(s["storeId"])
        return {"ok": True, "stores": stores, "byCity": by_city,
                "cityCount": len(by_city), "total": len(stores)}

    if action == "availStores":
        rows = (data or {}).get("rows") or []
        stores = []
        for r in rows:
            sid = r.get("storeId")
            b = brief_map.get(sid, {})
            stores.append({
                "storeId": sid,
                "storeName": r.get("storeName") or "",
                "city": b.get("city") or "",
                "cityId": b.get("cityId"),
                "addr": r.get("storeAreaName") or b.get("addr", ""),
                "bizTime": r.get("storeBusinessTime") or "",
                "distance": r.get("distance"),
                "currentStore": bool(r.get("currentStore")),
                "seatAll": b.get("seatAll"), "seatUsed": b.get("seatUsed"),
                "photos": b.get("photos") or [],
            })
        by_city = {}
        for s in stores:
            by_city.setdefault(s["city"] or "其它", []).append(s["storeId"])
        return {"ok": True, "stores": stores, "byCity": by_city,
                "cityCount": len(by_city), "total": len(stores)}

    if action == "cards":
        cards = [_norm_card(c) for c in (data or [])]
        primary = cards[0] if cards else None
        return {"ok": True, "cards": cards, "primaryCard": primary}

    if action == "cardDetail":
        d = data or {}
        ct = d.get("cardTypeVo") or {}
        return {"ok": True, "detail": {
            "id": d.get("id"), "name": d.get("cardName"),
            "cardTypeCode": ct.get("cardTypeCode"), "cardTypeName": ct.get("cardTypeName"),
            "durationDesc": d.get("durationDesc"), "subDurationDesc": d.get("subDurationDesc"),
            "cardDesc": d.get("cardDesc"), "validDayDesc": d.get("validDayDesc"),
            "validDay": d.get("validDay"), "originalPrice": d.get("originalPrice"),
            "salesPrice": d.get("salesPrice"),
            "allowCouponStacking": d.get("allowCouponStacking"),
        }}

    if action == "cardFlow":
        rows = (data or {}).get("rows") or []
        flow = [{
            "time": r.get("operateTime"), "recordType": r.get("recordType"),
            "bizType": r.get("bizType"), "value": r.get("value"),
            "name": r.get("cardName"), "photo": r.get("sltTwo"),
        } for r in rows]
        return {"ok": True, "flow": flow, "total": (data or {}).get("total"),
                "pageNo": (data or {}).get("currentPage"),
                "pageCount": (data or {}).get("pageCount")}

    if action == "prices":
        out = {}
        for block in (data or []):
            for sp in (block.get("spacePriceList") or []):
                out[str(sp.get("spaceId"))] = sp.get("price")
        return {"ok": True, "prices": out}

    if action in ("seats", "live"):
        my = _jwt_userid()
        rooms = []
        total_free = total_taken = 0
        for room in (data or []):
            seats = []
            for sc in room.get("seatSelectionConfigs") or []:
                uid = sc.get("userId")
                seats.append({
                    "seatId": sc.get("seatId"), "spaceId": sc.get("spaceId"),
                    "spaceName": sc.get("spaceName"), "seatName": sc.get("seatName"),
                    "x": sc.get("coordinateX"), "y": sc.get("coordinateY"),
                    "w": sc.get("imageWidth"), "h": sc.get("imageLength"),
                    "taken": bool(uid), "mine": str(uid) == my,
                    "photo": sc.get("userPhoto"),
                })
            free = sum(1 for s in seats if not s["taken"])
            taken = len(seats) - free
            total_free += free
            total_taken += taken
            rooms.append({
                "roomId": room.get("roomId"), "roomName": room.get("roomName"),
                "img": room.get("bgImgUrl"), "imgW": room.get("bgImgWidth"),
                "imgH": room.get("bgImgLength"), "seats": seats,
                "free": free, "taken": taken,
            })
        return {"ok": True, "rooms": rooms, "myUserId": my,
                "free": total_free, "taken": total_taken}

    if action == "store":
        d = data or {}
        store = {
            "storeName": d.get("storeName"),
            "photos": d.get("storePhotoAll") or [],
            "distance": d.get("storeDistance"),
            "bizStart": d.get("businessStartTime"), "bizEnd": d.get("businessEndTime"),
            "seatUsed": d.get("storeSeatUsed"), "seatAll": d.get("storeSeatAll"),
            "demandMinutes": d.get("storeDemandTime"),
            "maxMinutes": d.get("orderLongestReservationTime"),
            "demandDay": d.get("storeDemandDay"),
        }
        return {"ok": True, "store": store, "prices": [], "cancelRule": None}

    if action == "order":
        d = dict(data or {})
        d["storeName"] = d.get("fullName") or d.get("storeName")
        d["devices"] = d.get("buttonNames") or []
        d["begin"] = d.get("studyBeginTime")
        d["end"] = d.get("studyEndTime")
        d["date"] = d.get("studyDate")
        d["endDate"] = d.get("endStudyDate")
        return {"ok": True, "order": d, "cancelRule": None}

    if action == "orders":
        rows = (data or {}).get("seatOrderListList") or []
        orders = [{
            "orderId": r.get("orderId"),
            "storeName": r.get("fullName"),
            "orderStatus": r.get("orderStatus"),
            "status": r.get("orderStatus"),
            "areaName": r.get("areaName"),
            "date": r.get("studyDate"),
            "begin": r.get("startTime"),
            "end": r.get("endTime"),
            "spaceName": r.get("spaceName"),
            "seatName": r.get("seatName"),
            "seatId": r.get("seatId"),
        } for r in rows]
        return {"ok": True, "orders": orders,
                "pageNo": (data or {}).get("pageNo"),
                "pageCount": (data or {}).get("pageCount"),
                "pageSize": (data or {}).get("pageSize")}

    if action == "occupancy":
        ranges = []
        now = datetime.datetime.now()
        for item in (data or []):
            if not isinstance(item, str):
                continue
            stamps = re.findall(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", item)
            if len(stamps) < 2:
                continue
            b, e = stamps[0].strip(), stamps[1].strip()
            state = "unknown"
            try:
                bt = datetime.datetime.strptime(b, "%Y-%m-%d %H:%M:%S")
                et = datetime.datetime.strptime(e, "%Y-%m-%d %H:%M:%S")
                state = "past" if et < now else ("future" if bt > now else "now")
            except Exception:
                pass
            ranges.append({"begin": b, "end": e, "raw": item, "state": state})
        return {"ok": True, "ranges": ranges}

    return {"ok": True, "data": data}


# ---------------- Mock 数据（骨架阶段兜底） ----------------

MOCK_STORES = {
    "ok": True,
    "total": 2,
    "stores": [
        {"storeId": "mock-store-1", "storeName": "示例门店 A", "distance": "—",
         "storeAreaName": "示例地址，待接口填充", "storeBusinessTime": "06:00~24:00"},
        {"storeId": "mock-store-2", "storeName": "示例门店 B", "distance": "—",
         "storeAreaName": "示例地址，待接口填充", "storeBusinessTime": "06:00~24:00"},
    ],
}

MOCK_STATUS = {
    "ok": True,
    "mock": True,
    "primaryCard": {
        "cardName": "年卡", "remainValue": 139, "remainUnit": "天",
        "expiredTime": "2027-04-23", "note": "骨架示例值，以平台接口为准",
    },
    "cards": [],
}


# ---------------- 路由 ----------------

@app.get("/api/status")
def api_status():
    if MOCK:
        return jsonify({**MOCK_STATUS, "passwordSet": is_password_set()})
    data, _ = _upstream("cards", {}, None)
    adapted = adapt("cards", data.get("data") if isinstance(data, dict) else None)
    adapted["passwordSet"] = is_password_set()

    try:
        ucid = ""
        cd = data.get("data") if isinstance(data, dict) else None
        if isinstance(cd, list) and cd:
            ucid = cd[0].get("userCardId", "")
        av, _ = _upstream("availStores", {"userCardId": ucid}, None)
        rows = (av.get("data") or {}).get("rows") or []
        adapted["zeroCount"] = len(rows)
        # 可抵扣门店覆盖的城市数：brief 补城市归属，areas 映射城市名
        ar, _ = _upstream("areas", {}, None)
        area_map = {x.get("id"): x.get("areaName")
                    for x in (ar.get("data", {}).get("areaResults") or [])} if isinstance(ar, dict) else {}
        br, _ = _upstream("stores", {"pageNo": "1", "pageSize": "500"}, None)
        brief = {x["storeId"]: x for x in adapt("stores", br.get("data"), area_map)["stores"]}
        cities = {brief.get(r.get("storeId"), {}).get("city") for r in rows}
        adapted["cities"] = len([c for c in cities if c])
    except Exception:
        adapted["zeroCount"] = None
        adapted["cities"] = None

    exp = _jwt_exp()
    now = time.time()
    if exp:
        adapted["tokenExp"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(exp))
        adapted["tokenRemainingDays"] = round((exp - now) / 86400, 1)
        adapted["tokenExpired"] = exp < now
    else:
        adapted["tokenExp"] = None
        adapted["tokenRemainingDays"] = None
        adapted["tokenExpired"] = None
    return jsonify(adapted)


@app.post("/api/setup")
def api_setup():
    """站点口令已固定预置（private/auth.json），禁止设置或修改。"""
    return jsonify({"ok": False, "msg": "站点口令已固定，不可修改"}), 403


@app.post("/api/login")
def api_login():
    """校验口令，返回会话 key。body: {password}"""
    pw = (request.json or {}).get("password", "")
    if not verify_password(pw):
        return jsonify({"ok": False, "needLogin": True, "msg": "口令不对"}), 401
    return jsonify({"ok": True, "session": _issue_session()})


# 读操作公开（后端用托管凭证向上游取数）；写操作需口令。
AUTHED_POST = {"book", "changeSeat", "extend", "checkin", "door", "leave",
               "cancel", "settle", "face", "token", "light", "chooseSeat"}


def _face_create(body: dict) -> dict:
    """人脸两步：图片传 OSS → 用 OSS 地址建档。body.image 为 dataURL 或 base64。"""
    cred = load_credentials()
    base = (UPSTREAM.get("base_url") or cred.get("base_url", "")).rstrip("/")
    appid = cred.get("appId") or CFG.get("appId", "")
    referer = f"https://servicewechat.com/{appid}/215/page-frame.html"
    headers = {
        "Authorization": cred.get("token", ""),
        "User-Agent": cred.get("ua", ""),
        "Accept": "*/*", "xweb_xhr": "1",
        "Referer": referer, "Origin": "https://servicewechat.com",
    }
    data_url = (body.get("image") or body.get("dataUrl") or "").strip()
    if not data_url:
        return {"ok": False, "msg": "缺少图片"}
    m = re.match(r"data:image/[a-zA-Z]+;base64,(.*)", data_url, re.S)
    raw = base64.b64decode(m.group(1) if m else data_url)

    up = requests.post(base + "/opsli-boot/api/v1/store/home/page/upload/file",
                       files={"file": ("face.jpg", raw, "image/jpeg")},
                       headers=headers, timeout=20)
    try:
        upj = up.json()
    except Exception:
        return {"ok": False, "msg": "上传图片失败：上游返回异常", "imageBytes": len(raw)}
    if not upj.get("success"):
        return {"ok": False, "msg": "上传图片失败：" + str(upj.get("msg") or up.text[:120]),
                "uploadCode": upj.get("code"), "uploadMsg": upj.get("msg"),
                "imageBytes": len(raw), "uploadField": "file"}
    oss = (upj.get("data") or [None])[0]
    if not oss:
        return {"ok": False, "msg": "上传未返回图片地址", "uploadCode": upj.get("code"),
                "imageBytes": len(raw), "uploadField": "file"}

    cr = requests.post(base + "/opsli-boot/api/v1/applet/user-face/create",
                       json={"url": oss, "appId": appid}, headers=headers, timeout=15)
    try:
        crj = cr.json()
    except Exception:
        return {"ok": False, "msg": "人脸建档失败：上游返回异常",
                "uploadedUrl": oss, "imageBytes": len(raw), "uploadField": "file"}
    if not crj.get("success"):
        return {"ok": False, "msg": "人脸建档失败：" + str(crj.get("msg") or cr.text[:120]),
                "createCode": crj.get("code"), "createMsg": crj.get("msg"),
                "uploadedUrl": oss, "imageBytes": len(raw), "uploadField": "file"}
    return {"ok": True, "url": oss, "uploadedUrl": oss, "uploadField": "file",
            "imageBytes": len(raw), "createCode": crj.get("code"), "createMsg": crj.get("msg")}


def _active_order(store_id: str):
    """取当前门店进行中（orderStatus=6）的订单，供状况卡联动灯光/开门。"""
    if not store_id:
        return None
    ol, _ = _upstream("orders", {"pageNo": "1", "pageSize": "30"}, None)
    odata = (ol or {}).get("data") or {}
    for r in odata.get("seatOrderListList") or []:
        if r.get("orderStatus") != 6:
            continue
        od, _ = _upstream("order", {"orderId": r.get("orderId")}, None)
        dd = (od or {}).get("data") or {}
        if str(dd.get("storeId")) != str(store_id):
            continue
        adv = dd.get("advanceOpeningTime") or 0
        can_open = False
        try:
            bt = datetime.datetime.strptime(r.get("startTime"), "%Y-%m-%d %H:%M:%S")
            et = datetime.datetime.strptime(r.get("endTime"), "%Y-%m-%d %H:%M:%S")
            now = datetime.datetime.now()
            can_open = (bt - datetime.timedelta(minutes=adv)) <= now <= et
        except Exception:
            pass
        return {
            "orderId": r.get("orderId"),
            "spaceName": r.get("spaceName"), "seatName": r.get("seatName"),
            "date": (r.get("studyDate") or "")[:10], "begin": r.get("startTime"), "end": r.get("endTime"),
            "lightOpenStatus": dd.get("lightOpenStatus"),
            "advanceOpeningTime": adv,
            "operateHardwareTime": dd.get("operateHardwareTime"),
            "openWindowFrom": (f"开始前 {adv} 分钟" if adv else None),
            "canOpenNow": can_open,
            "statusInfo": {"label": "正在进行", "tone": "blue"},
        }
    return None


def _proxy(action: str, query: dict, body: dict | None):
    # 门店列表：以年卡可抵扣门店为主，全量 brief 仅用来补城市归属/照片/座位数。
    if action == "stores":
        cr, _ = _upstream("cards", {}, None)
        ucid = ""
        cd = cr.get("data") if isinstance(cr, dict) else None
        if isinstance(cd, list) and cd:
            ucid = cd[0].get("userCardId", "")
        q2 = dict(query)
        if ucid:
            q2["userCardId"] = ucid
        ar, _ = _upstream("areas", q2, None)
        area_map = {x.get("id"): x.get("areaName")
                    for x in (ar.get("data", {}).get("areaResults") or [])} if isinstance(ar, dict) else {}
        br, _ = _upstream("stores", q2, None)
        brief = {x["storeId"]: x for x in adapt("stores", br.get("data"), area_map)["stores"]}
        av, _ = _upstream("availStores", q2, None)
        out = adapt("availStores", av.get("data"), area_map, brief)
        return jsonify(out), 200

    data, status = _upstream(action, query, body)
    if status == 200 and isinstance(data, dict) and data.get("success") is not False:
        area_map = None
        if action == "stores":
            ar, _ = _upstream("areas", query, None)
            area_map = {x.get("id"): x.get("areaName")
                        for x in (ar.get("data", {}).get("areaResults") or [])} if isinstance(ar, dict) else {}
        out = adapt(action, data.get("data"), area_map)
        if action in ("live", "store"):
            iso, _ = _upstream("isOpen", query, None)
            is_open = bool(iso.get("data")) if isinstance(iso, dict) else None
            out["isOpen"] = is_open
            if action == "store" and isinstance(out.get("store"), dict):
                out["store"]["isOpen"] = is_open
            if action == "store":
                sid = query.get("storeId")
                if sid:
                    cr, _ = _upstream("cancelRule", {"storeId": sid}, None)
                    if isinstance(cr, dict) and isinstance(cr.get("data"), dict):
                        out["cancelRule"] = cr["data"]
                    pr, _ = _upstream("prices", {"storeId": sid, "seatType": "SEAT"}, None)
                    if isinstance(pr, dict):
                        out["prices"] = adapt("prices", pr.get("data")).get("prices", {})
            if action == "live":
                out["activeOrder"] = _active_order(query.get("storeId"))
        return jsonify(out), 200
    return jsonify(data), status


@app.get("/api/<action>")
def api_get(action):
    if MOCK:
        if action == "stores":
            return jsonify(MOCK_STORES)
        if action == "orders":
            return jsonify({"ok": True, "mock": True, "orders": [], "history": []})
        if action == "store":
            return jsonify({"ok": True, "mock": True, "store": {"photos": []}})
        if action == "seats":
            return jsonify({"ok": True, "mock": True, "rooms": []})
        return jsonify({"ok": True, "mock": True, "action": action, "data": []})

    if action == "hars":
        return jsonify(_list_hars())
    if action in ROUTES:
        return _proxy(action, dict(request.args), None)
    if action in NOT_IMPLEMENTED:
        return jsonify({"ok": False, "msg": "该功能待对接平台接口", "action": action}), 501
    return jsonify({"ok": False, "msg": "未知接口"}), 404


@app.post("/api/<action>")
def api_post(action):
    if action in AUTHED_POST and not _authed():
        return jsonify({"ok": False, "needLogin": True}), 401
    body = request.json or {}

    if MOCK:
        return jsonify({"ok": True, "mock": True, "action": action, "echo": body})

    if action == "token":
        return jsonify(_save_token(body))
    if action == "face":
        return jsonify(_face_create(body))
    if action in ROUTES:
        return _proxy(action, dict(request.args), body)
    if action in NOT_IMPLEMENTED:
        return jsonify({"ok": False, "msg": "该功能待对接平台接口", "action": action}), 501
    return jsonify({"ok": False, "msg": "未知接口"}), 404


@app.get("/")
def index():
    return send_from_directory(FRONTEND_DIR, "index.html")


if __name__ == "__main__":
    app.run(host=CFG.get("server", {}).get("host", "127.0.0.1"),
            port=CFG.get("server", {}).get("port", 8790), debug=False)
