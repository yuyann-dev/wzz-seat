import json, requests, sys, os

# 凭证文件在后端 private/ 目录；部署时按实际路径调整
cred = json.load(open(os.path.join(os.path.dirname(__file__), "..", "backend", "private", "credentials.json")))
base = cred.get("base_url", "https://<upstream-api-host>")
appid = cred["appId"]
h = {
    "Authorization": cred["token"],
    "User-Agent": cred["ua"],
    "xweb_xhr": "1",
    "Referer": "https://servicewechat.com/%s/page-frame.html" % appid,
    "Content-Type": "application/json",
}
# userCardId 从本人年卡接口返回里取，不要写死真实卡号
q = {"userCardId": "<your-user-card-id>",
     "currentPage": 1, "pageSize": 1000, "appId": appid}
r = requests.get(base + "/opsli-boot/api/v1/applet/card/available-stores",
                 headers=h, params=q, timeout=15)
d = r.json()
data = d.get("data") or {}
rows = data.get("rows") or []
print("code", d.get("code"), "success", d.get("success"),
      "total", data.get("total"), "rows", len(rows), "pageCount", data.get("pageCount"))
if rows:
    print("keys:", list(rows[0].keys()))
    for x in rows[:3]:
        print(" -", x.get("storeName"), "|", x.get("storeAreaName", "")[:30])
