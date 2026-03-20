import os
import smtplib
from email.mime.text import MIMEText


def send_verification_email(to_email: str, code: str) -> tuple[bool, str]:
    smtp_host = os.getenv("SMTP_HOST")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER")
    smtp_password = os.getenv("SMTP_PASSWORD")
    smtp_from = os.getenv("SMTP_FROM", smtp_user or "")
    smtp_use_tls = os.getenv("SMTP_USE_TLS", "1") == "1"

    if not smtp_host or not smtp_user or not smtp_password or not smtp_from:
        return False, "未配置SMTP参数，无法发送真实邮件（需配置 SMTP_HOST/SMTP_USER/SMTP_PASSWORD/SMTP_FROM）"

    msg = MIMEText(
        f"您的论坛注册验证码为：{code}，有效期10分钟。若非本人操作请忽略。",
        "plain",
        "utf-8",
    )
    msg["Subject"] = "论坛CMS邮箱验证码"
    msg["From"] = smtp_from
    msg["To"] = to_email

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
            if smtp_use_tls:
                server.starttls()
            server.login(smtp_user, smtp_password)
            server.sendmail(smtp_from, [to_email], msg.as_string())
        return True, "验证码已发送，请查收邮箱"
    except Exception as exc:
        return False, f"邮件发送失败：{exc}"
