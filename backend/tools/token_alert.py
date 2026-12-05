#!/usr/bin/env python3
"""
自习室选座助手 · token 临期 / 过期邮件提醒

触发：systemd timer 每天 15:00 跑一次；也可手动执行排查。
口径：
  - 剩余 > WARN_DAYS 天：不发信。
  - 0 < 剩余 ≤ WARN_DAYS 天：发一次「临期提醒」；同一 exp 不重复发。
  - 已过期：发一次「过期提醒」；同一 exp 不重复发。
  - credentials 里的 exp 变化（更新过 token）后，提醒记录自动重置。

敏感配置读 private/smtp.json（0600，不进 Git）；提醒状态记 private/alert_flag.json。
仅用标准库，不依赖后端 flask/requests 环境。
"""
import base64
import datetime
import json
import os
import smtplib
import ssl
import sys
import time
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PRIVATE_DIR = BASE_DIR / "private"
CRED_FILE = PRIVATE_DIR / "credentials.json"
SMTP_FILE = PRIVATE_DIR / "smtp.json"
FLAG_FILE = PRIVATE_DIR / "alert_flag.json"

WARN_DAYS = 3
# 收件人从 private/smtp.json 的 recipient 读取；这里仅留占位，不写真实邮箱
DEFAULT_RECIPIENT = ""


def jwt_exp() -> int:
    cred = json.loads(CRED_FILE.read_text(encoding="utf-8"))
    tok = cred.get("token", "")
    if tok.startswith("Bearer "):
        tok = tok[7:]
    try:
        payload = tok.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return int(json.loads(base64.urlsafe_b64decode(payload)).get("exp", 0) or 0)
    except Exception:
        return 0


def load_flag() -> dict:
    return json.loads(FLAG_FILE.read_text(encoding="utf-8")) if FLAG_FILE.exists() else {}


def save_flag(flag: dict):
    FLAG_FILE.write_text(json.dumps(flag, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(FLAG_FILE, 0o600)
    except OSError:
        pass


def send_mail(subject: str, body: str, smtp: dict):
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = Header(subject, "utf-8")
    msg["From"] = formataddr((str(Header(smtp.get("sender_name", "自习室选座助手"), "utf-8")),
                              smtp["smtp_user"]))
    msg["To"] = smtp["recipient"]
    ctx = ssl.create_default_context()
    with smtplib.SMTP_SSL(smtp["smtp_host"], smtp.get("smtp_port", 465),
                          context=ctx, timeout=15) as s:
        s.login(smtp["smtp_user"], smtp["smtp_auth_code"])
        s.sendmail(smtp["smtp_user"], [smtp["recipient"]], msg.as_string())


def main() -> int:
    smtp = json.loads(SMTP_FILE.read_text(encoding="utf-8")) if SMTP_FILE.exists() else {}
    recipient = smtp.get("recipient") or DEFAULT_RECIPIENT
    if not recipient:
        print("未配置收件人（private/smtp.json 的 recipient），跳过发信。")
        return 0

    exp = jwt_exp()
    now = time.time()
    rem = (exp - now) / 86400 if exp else None

    flag = load_flag()
    if flag.get("exp") != exp:
        flag = {"exp": exp, "warned": False, "expiredWarned": False}

    exp_str = (datetime.datetime.fromtimestamp(exp).strftime("%Y-%m-%d %H:%M:%S")
               if exp else "未知")

    # 未到临期阈值
    if exp and rem is not None and rem > WARN_DAYS:
        print(f"token 剩余 {rem:.1f} 天，未到提醒阈值（{WARN_DAYS} 天），不发信。")
        return 0

    # 临期窗口内（未过期）
    if exp and rem is not None and rem > 0:
        if flag.get("warned"):
            print(f"本临期周期已提醒过，不重复发（剩余 {rem:.1f} 天）。")
            return 0
        subject = "【选座助手】登录凭证即将到期，请及时更新"
        body = (
            f"你的选座助手平台登录凭证（token）将于 {exp_str} 到期，\n"
            f"剩余约 {rem:.1f} 天。\n\n"
            f"请在到期前用 Fiddler 重新抓取一次小程序包，把新的 token（连同完整 "
            f"User-Agent）更新到服务器凭证；否则到期后网页端将无法取数 / 操作。\n"
        )
        send_mail(subject, body, {**smtp, "recipient": recipient})
        flag["warned"] = True
        save_flag(flag)
        print("临期提醒邮件已发送。")
        return 0

    # 已过期
    if flag.get("expiredWarned"):
        print("已发过过期提醒，不重复发。")
        return 0
    subject = "【选座助手】登录凭证已过期，网页端已暂停取数"
    body = (
        f"你的选座助手平台登录凭证已过期（到期时间 {exp_str}）。\n"
        f"请尽快重新抓包更新 token，恢复网页端功能。\n"
    )
    send_mail(subject, body, {**smtp, "recipient": recipient})
    flag["expiredWarned"] = True
    save_flag(flag)
    print("过期提醒邮件已发送。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
