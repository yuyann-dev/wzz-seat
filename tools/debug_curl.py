import json, subprocess, shlex
c = json.load(open("backend/private/credentials.json"))
appid = c["appId"]
ref = "https://servicewechat.com/" + appid + "/215/page-frame.html"
url = c["base_url"] + "/opsli-boot/api/v1/applet/card/user_cards?status=&appId=" + appid
cmd = [
    "curl", "-s", "-i", "--max-time", "15", url,
    "-H", "Authorization: " + c["token"],
    "-H", "User-Agent: " + c["ua"],
    "-H", "Accept: */*",
    "-H", "xweb_xhr: 1",
    "-H", "Referer: " + ref,
    "-H", "Origin: https://servicewechat.com",
]
out = subprocess.run(cmd, capture_output=True, text=True)
print(out.stdout[:800])
print("ERR", out.stderr[:200])
