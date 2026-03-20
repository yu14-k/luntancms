# 论坛 CMS 部署与可选功能说明（中英双语）
# Forum CMS Deployment & Optional Features (Bilingual)

## 1) 项目用途声明 / Legal & Usage Disclaimer

### 中文
本项目由制作者提供，仅用于学习、研究与技术交流。  
任何搭建者、部署者或使用者将本系统用于违法违规用途（包括但不限于诈骗、传播违法信息、侵犯他人权益等），由其自行承担全部法律责任。制作者不对任何非法使用行为承担责任。

### English
This project is provided by the creator for learning, research, and technical exchange only.  
If any deployer/operator/user uses this CMS for unlawful purposes (including but not limited to fraud, illegal content distribution, or infringement), all legal liabilities shall be borne solely by that party. The creator is not responsible for any illegal use.

---

## 2) 默认管理员账号 / Default Admin Account

- 默认用户名 / Default username: `admin`
- 默认密码 / Default password: `admin123`

> 首次上线后请立即修改密码，并设置强随机密钥（见 `APP_SECRET_KEY`）。
> Change the default password immediately after first deployment, and configure a strong random secret (`APP_SECRET_KEY`).

---

## 3) 通用部署前提 / Common Prerequisites

- Python 3.10+（建议 3.11） / Python 3.10+ (3.11 recommended)
- 可写目录（用于 SQLite `forum.db`） / Writable directory (for SQLite `forum.db`)
- 安装依赖文件 / Dependency file: `requirements.txt`

项目入口 / App entry:
- ASGI app: `app.main:app`
- 默认端口 / Default port: `8000`

---

## 4) Windows 部署 / Windows Deployment

### 中文
```powershell
cd C:\path\to\luntancms
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:APP_SECRET_KEY = "请替换为高强度随机字符串"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### English
```powershell
cd C:\path\to\luntancms
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:APP_SECRET_KEY = "replace-with-a-strong-random-secret"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

---

## 5) Linux 部署 / Linux Deployment

### 中文
```bash
cd /path/to/luntancms
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export APP_SECRET_KEY="请替换为高强度随机字符串"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### English
```bash
cd /path/to/luntancms
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export APP_SECRET_KEY="replace-with-a-strong-random-secret"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

---

## 6) macOS 部署 / macOS Deployment

### 中文
```bash
cd /path/to/luntancms
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export APP_SECRET_KEY="请替换为高强度随机字符串"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### English
```bash
cd /path/to/luntancms
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export APP_SECRET_KEY="replace-with-a-strong-random-secret"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

---

## 7) 生产建议 / Production Recommendations

### 中文
- 建议使用反向代理（Nginx/Caddy）+ HTTPS。  
- 在 HTTPS 下，系统会自动附加更严格的安全头（如 HSTS）。  
- 建议将应用作为 systemd/服务守护运行（避免进程退出）。

### English
- Use a reverse proxy (Nginx/Caddy) with HTTPS.  
- Under HTTPS, stricter security headers (e.g., HSTS) are automatically applied.  
- Run the app as a service (e.g., systemd) for process supervision.

---

## 8) 可选功能说明（可开可关） / Optional Features (Enable or Disable)

### A. 邮箱验证码真实发送 / Real Email Verification Sending

**默认行为 / Default behavior**
- 未配置 SMTP 时：系统不会真实发信，会在页面提示开发验证码（便于联调）。
- Without SMTP: no real email is sent; a development code is shown in page messages.

**开启方式 / How to enable**
配置以下环境变量后即可开启真实邮件发送：
Set the following environment variables to enable real email delivery:

- `SMTP_HOST`
- `SMTP_PORT` (默认 default `587`)
- `SMTP_USER`
- `SMTP_PASSWORD`
- `SMTP_FROM`
- `SMTP_USE_TLS` (`1` 或 `0` / `1` or `0`)

### B. 安全密钥 / Security Secret

**默认行为 / Default behavior**
- 若不设置 `APP_SECRET_KEY`，将使用项目默认值（不适合生产）。
- If `APP_SECRET_KEY` is not set, a default value is used (not production-safe).

**开启方式 / How to enable**
- 设置强随机 `APP_SECRET_KEY`，用于 JWT 签名。
- Set a strong random `APP_SECRET_KEY` for JWT signing.

### C. HTTPS 强化 / HTTPS Hardening

**默认行为 / Default behavior**
- HTTP 环境下无法启用 HSTS。  
- HSTS is not applied under plain HTTP.

**开启方式 / How to enable**
- 使用 HTTPS 访问并部署反向代理，自动获得更强安全头策略。
- Deploy behind HTTPS/reverse proxy to benefit from stricter security headers.

---

## 9) 安全功能（已内置） / Built-in Security Features

- CSRF 表单校验（网页 POST） / CSRF validation for web POST forms
- 输入清洗与 XSS 防护 / Input sanitization and XSS mitigation
- 邮箱验证码发送频控（60 秒） / Email code send throttling (60 seconds)
- 空邮箱账户登录风控：最小间隔 + 连续失败锁定  
  Empty-email account login controls: minimum interval + lockout after consecutive failures
- 登录后服务端生成随机 `session_id` Cookie  
  Random server-generated `session_id` cookie after login
- 常见安全响应头（CSP、X-Frame-Options 等）  
  Common security headers (CSP, X-Frame-Options, etc.)

---

## 10) 快速自检 / Quick Checklist

### 中文
- [ ] 已修改默认 `admin` 密码  
- [ ] 已设置 `APP_SECRET_KEY`  
- [ ] 若需要真实邮件，已配置 SMTP 环境变量  
- [ ] 生产环境已启用 HTTPS + 反向代理

### English
- [ ] Default `admin` password has been changed  
- [ ] `APP_SECRET_KEY` is configured  
- [ ] SMTP environment variables are set (if real email is required)  
- [ ] HTTPS + reverse proxy is enabled in production
