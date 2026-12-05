import json, requests
c = json.load(open("backend/private/credentials.json"))
appid = c["appId"]
ref = "https://servicewechat.com/" + appid + "/215/page-frame.html"
h = {
    "Authorization": c["token"],
    "User-Agent": c["ua"],
    "Content-Type": "application/json",
    "Accept": "*/*",
    "xweb_xhr": "1",
    "Referer": ref,
    "Origin": "https://servicewechat.com",
}
r = requests.get(c["base_url"] + "/opsli-boot/api/v1/applet/card/user_cards",
                 params={"status": "", "appId": appid}, headers=h, timeout=15)
print("http", r.status_code)
print("resp headers:")
for k, v in r.headers.items():
    print("  ", k, ":", v[:80])
print("body", r.text[:300])
print("\n--- UA 完整值 ---")
print(c["ua"])
