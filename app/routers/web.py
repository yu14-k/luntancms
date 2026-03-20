import random
import re
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password, verify_password
from app.database import get_db
from app.models.category import Category
from app.models.email_verification import EmailVerification
from app.models.forbidden_word import ForbiddenWord
from app.models.one_time_login_code import OneTimeLoginCode
from app.models.post import Post
from app.models.thread import Thread
from app.models.user import User
from app.routers.auth import get_current_web_user
from app.services.content_guard import detect_forbidden_word
from app.services.mailer import send_verification_email
from app.services.sanitizer import clean_user_text

router = APIRouter(tags=["web"])
templates = Jinja2Templates(directory="app/templates")

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CSRF_COOKIE_NAME = "csrf_token"
SESSION_COOKIE_NAME = "session_id"
EMAIL_CODE_INTERVAL_SECONDS = 60
EMPTY_LOGIN_INTERVAL_SECONDS = 5
EMPTY_LOGIN_MAX_FAILURES = 5
EMPTY_LOGIN_LOCK_MINUTES = 15


def _utcnow() -> datetime:
    return datetime.utcnow()


def _normalize_utc_naive(value: datetime | None) -> datetime | None:
    if not value:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _cookie_secure(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "").lower()
    return request.url.scheme == "https" or proto == "https"


def _is_csrf_valid(request: Request, csrf_token: str) -> bool:
    cookie_token = request.cookies.get(CSRF_COOKIE_NAME, "")
    if not cookie_token or not csrf_token:
        return False
    return secrets.compare_digest(cookie_token, csrf_token)


def _render(request: Request, template_name: str, db: Session, **kwargs):
    current_user = get_current_web_user(request, db)
    notice = request.query_params.get("msg")
    notice_type = request.query_params.get("msg_type", "info")
    csrf_token = request.cookies.get(CSRF_COOKIE_NAME) or secrets.token_urlsafe(32)
    response = templates.TemplateResponse(
        request=request,
        name=template_name,
        context={
            "current_user": current_user,
            "notice": notice,
            "notice_type": notice_type,
            "csrf_token": csrf_token,
            **kwargs,
        },
    )
    if request.cookies.get(CSRF_COOKIE_NAME) != csrf_token:
        response.set_cookie(
            CSRF_COOKIE_NAME,
            csrf_token,
            max_age=60 * 60 * 12,
            samesite="lax",
            secure=_cookie_secure(request),
        )
    return response


def _redirect_with_message(url: str, message: str, msg_type: str = "error") -> RedirectResponse:
    query = urlencode({"msg": message, "msg_type": msg_type})
    separator = "&" if "?" in url else "?"
    return RedirectResponse(url=f"{url}{separator}{query}", status_code=303)


def _is_local_login_request(request: Request) -> bool:
    client_host = request.client.host if request.client else ""
    forwarded = request.headers.get("x-forwarded-for")
    real_ip = request.headers.get("x-real-ip")
    if forwarded or real_ip:
        return False
    return client_host in {"127.0.0.1", "::1", "localhost"}


def _require_login(request: Request, db: Session) -> User:
    user = get_current_web_user(request, db)
    if not user:
        raise HTTPException(status_code=401, detail="请先登录")
    return user


def _require_admin(request: Request, db: Session) -> User:
    user = _require_login(request, db)
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="仅管理员可访问")
    return user


@router.get("/")
def home(request: Request, db: Session = Depends(get_db)):
    categories = db.query(Category).order_by(Category.id.asc()).all()
    threads = db.query(Thread).order_by(Thread.id.desc()).limit(30).all()
    latest_posts = db.query(Post).order_by(Post.id.desc()).limit(8).all()
    stats = {
        "users": db.query(User).count(),
        "threads": db.query(Thread).count(),
        "posts": db.query(Post).count(),
        "categories": db.query(Category).count(),
    }
    return _render(
        request,
        "index.html",
        db,
        categories=categories,
        threads=threads,
        latest_posts=latest_posts,
        stats=stats,
    )


@router.get("/category/{category_id}")
def category_page(category_id: int, request: Request, db: Session = Depends(get_db)):
    category = db.query(Category).filter(Category.id == category_id).first()
    if not category:
        raise HTTPException(status_code=404, detail="分类不存在")

    threads = db.query(Thread).filter(Thread.category_id == category_id).order_by(Thread.id.desc()).all()
    return _render(request, "category.html", db, category=category, threads=threads)


@router.get("/thread/view/{thread_id}")
def thread_page(thread_id: int, request: Request, db: Session = Depends(get_db)):
    thread = db.query(Thread).filter(Thread.id == thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="主题不存在")

    posts = db.query(Post).filter(Post.thread_id == thread_id).order_by(Post.id.asc()).all()
    return _render(request, "thread_detail.html", db, thread=thread, posts=posts)


@router.get("/register")
def register_page(request: Request, db: Session = Depends(get_db)):
    left = random.randint(1, 9)
    right = random.randint(1, 9)
    response = _render(
        request,
        "register.html",
        db,
        captcha_question=f"{left} + {right} = ?",
    )
    response.set_cookie(
        "register_captcha_answer",
        str(left + right),
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(request),
    )
    return response


@router.post("/register")
def register_submit(
    request: Request,
    username: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    csrf_token: str = Form(""),
    captcha: str = Form(...),
    email_code: str = Form(...),
    db: Session = Depends(get_db),
):
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message("/register", "请求校验失败，请刷新页面后重试")

    if len(username) < 3 or len(password) < 6:
        return _redirect_with_message("/register", "用户名至少3位，密码至少6位")

    if not EMAIL_PATTERN.match(email):
        return _redirect_with_message("/register", "邮箱格式不正确")

    expected_captcha = request.cookies.get("register_captcha_answer")
    if not expected_captcha or captcha.strip() != expected_captcha:
        return _redirect_with_message("/register", "图形验证码错误")

    latest_code = (
        db.query(EmailVerification)
        .filter(EmailVerification.email == email)
        .order_by(EmailVerification.id.desc())
        .first()
    )
    if (
        not latest_code
        or latest_code.is_used
        or (_normalize_utc_naive(latest_code.expires_at) or _utcnow()) < _utcnow()
        or latest_code.code != email_code.strip()
    ):
        return _redirect_with_message("/register", "邮箱验证码错误或已过期")

    existing = db.query(User).filter(User.username == username).first()
    if existing:
        return _redirect_with_message("/register", "用户名已存在")

    existing_email = db.query(User).filter(User.email == email).first()
    if existing_email:
        return _redirect_with_message("/register", "邮箱已注册")

    is_first_user = db.query(User).count() == 0
    user = User(
        username=username,
        email=email,
        password_hash=hash_password(password),
        is_admin=False,
        is_super_admin=False,
        email_verified=True,
    )
    db.add(user)
    latest_code.is_used = True
    db.commit()

    response = _redirect_with_message("/login", "注册成功，请登录", "success")
    response.delete_cookie("register_captcha_answer")
    return response


@router.post("/register/send-email-code")
def register_send_email_code(
    request: Request,
    email: str = Form(...),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message("/register", "请求校验失败，请刷新页面后重试")

    if not EMAIL_PATTERN.match(email):
        return _redirect_with_message("/register", "邮箱格式不正确")

    existing_email = db.query(User).filter(User.email == email).first()
    if existing_email:
        return _redirect_with_message("/register", "邮箱已注册")

    latest = (
        db.query(EmailVerification)
        .filter(EmailVerification.email == email)
        .order_by(EmailVerification.id.desc())
        .first()
    )
    latest_created = _normalize_utc_naive(latest.created_at) if latest else None
    if latest_created:
        wait_seconds = EMAIL_CODE_INTERVAL_SECONDS - int((_utcnow() - latest_created).total_seconds())
        if wait_seconds > 0:
            return _redirect_with_message("/register", f"发送过于频繁，请 {wait_seconds} 秒后再试")

    code = f"{random.randint(100000, 999999)}"
    expires_at = datetime.utcnow() + timedelta(minutes=10)
    row = EmailVerification(email=email, code=code, expires_at=expires_at, is_used=False)
    db.add(row)
    db.commit()

    ok, msg = send_verification_email(email, code)
    if ok:
        return _redirect_with_message("/register", msg, "success")

    return _redirect_with_message("/register", f"{msg}，当前验证码：{code}（开发模式提示）")


@router.get("/login")
def login_page(request: Request, db: Session = Depends(get_db)):
    return _render(request, "login.html", db)


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    csrf_token: str = Form(""),
    one_time_code: str = Form(""),
    db: Session = Depends(get_db),
):
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message("/login", "请求校验失败，请刷新页面后重试")

    user = db.query(User).filter(User.username == username).first()
    if not user or not verify_password(password, user.password_hash):
        return _redirect_with_message("/login", "用户名或密码错误")

    if user.is_super_admin and not _is_local_login_request(request):
        return _redirect_with_message("/login", "超级管理员仅允许本机登录，且不接受代理IP头")

    is_empty_email_account = not user.email
    if is_empty_email_account:
        now = _utcnow()
        locked_until = _normalize_utc_naive(user.empty_login_locked_until)
        if locked_until and locked_until > now:
            remain_minutes = max(1, int((locked_until - now).total_seconds() // 60) + 1)
            return _redirect_with_message("/login", f"该账户已锁定，请 {remain_minutes} 分钟后再试")

        last_attempt_at = _normalize_utc_naive(user.empty_login_last_attempt_at)
        if last_attempt_at and (now - last_attempt_at).total_seconds() < EMPTY_LOGIN_INTERVAL_SECONDS:
            return _redirect_with_message("/login", f"登录尝试过于频繁，请至少间隔 {EMPTY_LOGIN_INTERVAL_SECONDS} 秒")

        code = one_time_code.strip()
        if not code:
            user.empty_login_fail_count = (user.empty_login_fail_count or 0) + 1
            user.empty_login_last_attempt_at = now
            if user.empty_login_fail_count >= EMPTY_LOGIN_MAX_FAILURES:
                user.empty_login_locked_until = now + timedelta(minutes=EMPTY_LOGIN_LOCK_MINUTES)
                db.commit()
                return _redirect_with_message("/login", f"连续失败过多，账户已锁定 {EMPTY_LOGIN_LOCK_MINUTES} 分钟")
            db.commit()
            return _redirect_with_message("/login", "该账户需输入管理员发放的一次性验证码")

        row = (
            db.query(OneTimeLoginCode)
            .filter(
                OneTimeLoginCode.user_id == user.id,
                OneTimeLoginCode.code == code,
                OneTimeLoginCode.is_used == False,
            )
            .order_by(OneTimeLoginCode.id.desc())
            .first()
        )
        if not row or (_normalize_utc_naive(row.expires_at) or now) < now:
            user.empty_login_fail_count = (user.empty_login_fail_count or 0) + 1
            user.empty_login_last_attempt_at = now
            if user.empty_login_fail_count >= EMPTY_LOGIN_MAX_FAILURES:
                user.empty_login_locked_until = now + timedelta(minutes=EMPTY_LOGIN_LOCK_MINUTES)
                db.commit()
                return _redirect_with_message("/login", f"连续失败过多，账户已锁定 {EMPTY_LOGIN_LOCK_MINUTES} 分钟")
            db.commit()
            return _redirect_with_message("/login", "一次性验证码无效或已过期")

        row.is_used = True
        user.empty_login_fail_count = 0
        user.empty_login_locked_until = None
        user.empty_login_last_attempt_at = now
        db.commit()

    token = create_access_token(str(user.id))
    user.last_login_at = _utcnow()
    db.commit()
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(
        "access_token",
        token,
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(request),
    )
    response.set_cookie(
        SESSION_COOKIE_NAME,
        secrets.token_urlsafe(32),
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(request),
    )
    if is_empty_email_account:
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


@router.get("/logout")
def logout():
    response = RedirectResponse(url="/", status_code=303)
    response.delete_cookie("access_token")
    response.delete_cookie(SESSION_COOKIE_NAME)
    return response


@router.get("/thread/new")
def new_thread_page(request: Request, db: Session = Depends(get_db)):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    categories = db.query(Category).order_by(Category.id.asc()).all()
    return _render(request, "thread_new.html", db, categories=categories)


@router.post("/thread/new")
def create_thread_submit(
    request: Request,
    title: str = Form(...),
    content: str = Form(...),
    category_id: int = Form(...),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message("/thread/new", "请求校验失败，请刷新页面后重试")

    safe_title = clean_user_text(title, max_len=200)
    safe_content = clean_user_text(content)
    if len(safe_title) < 2 or len(safe_content) < 2:
        return _redirect_with_message("/thread/new", "标题或内容不合法，请勿提交脚本或空内容")

    category = db.query(Category).filter(Category.id == category_id).first()
    if not category:
        return _redirect_with_message("/thread/new", "分类不存在")

    words = db.query(ForbiddenWord).all()
    hit_word = detect_forbidden_word(f"{safe_title}\n{safe_content}", words)
    if hit_word:
        return _redirect_with_message("/thread/new", f"内容包含违禁词：{hit_word}")

    thread = Thread(
        title=safe_title,
        content=safe_content,
        category_id=category_id,
        author_id=current_user.id,
    )
    db.add(thread)
    db.commit()
    db.refresh(thread)
    return RedirectResponse(url=f"/thread/view/{thread.id}", status_code=303)


@router.post("/thread/view/{thread_id}/reply")
def create_reply_submit(
    thread_id: int,
    request: Request,
    content: str = Form(...),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message(f"/thread/view/{thread_id}", "请求校验失败，请刷新页面后重试")

    safe_content = clean_user_text(content)
    if len(safe_content) < 1:
        return _redirect_with_message(f"/thread/view/{thread_id}", "回复内容不合法")

    thread = db.query(Thread).filter(Thread.id == thread_id).first()
    if not thread:
        return _redirect_with_message("/", "主题不存在")

    words = db.query(ForbiddenWord).all()
    hit_word = detect_forbidden_word(safe_content, words)
    if hit_word:
        return _redirect_with_message(f"/thread/view/{thread_id}", f"回复包含违禁词：{hit_word}")

    post = Post(content=safe_content, thread_id=thread_id, author_id=current_user.id)
    db.add(post)
    db.commit()
    return RedirectResponse(url=f"/thread/view/{thread_id}", status_code=303)


@router.get("/admin")
def admin_page(request: Request, db: Session = Depends(get_db)):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="仅管理员可访问")
    categories = db.query(Category).order_by(Category.id.asc()).all()
    threads = db.query(Thread).order_by(Thread.id.desc()).limit(50).all()
    forbidden_words = db.query(ForbiddenWord).order_by(ForbiddenWord.id.desc()).all()
    users = db.query(User).order_by(User.id.desc()).all()
    if not current_user.is_super_admin:
        users = [item for item in users if not item.is_super_admin]
    return _render(
        request,
        "admin.html",
        db,
        categories=categories,
        threads=threads,
        forbidden_words=forbidden_words,
        users=users,
    )


@router.get("/admin/users/{user_id}")
def admin_user_detail(user_id: int, request: Request, db: Session = Depends(get_db)):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="仅管理员可访问")

    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="用户不存在")
    if target.is_super_admin and not current_user.is_super_admin:
        raise HTTPException(status_code=404, detail="用户不存在")

    user_threads = db.query(Thread).filter(Thread.author_id == user_id).order_by(Thread.id.desc()).limit(20).all()
    user_posts = db.query(Post).filter(Post.author_id == user_id).order_by(Post.id.desc()).limit(20).all()
    return _render(
        request,
        "admin_user_detail.html",
        db,
        target_user=target,
        user_threads=user_threads,
        user_posts=user_posts,
    )


@router.post("/admin/users/{user_id}/delete")
def admin_delete_user(
    user_id: int,
    request: Request,
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="仅管理员可访问")
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message("/admin", "请求校验失败，请刷新页面后重试")

    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        return _redirect_with_message("/admin", "用户不存在")

    if target.is_super_admin:
        return _redirect_with_message("/admin", "超级管理员账号不可被删除")

    if target.id == current_user.id:
        return _redirect_with_message("/admin", "不能删除当前登录账号")

    if target.is_admin:
        admin_count = db.query(User).filter(User.is_admin == True).count()
        if admin_count <= 1:
            return _redirect_with_message("/admin", "不能删除最后一个管理员账号")

    db.delete(target)
    db.commit()
    return _redirect_with_message("/admin", f"用户 {target.username} 已删除", "success")


@router.post("/admin/users/create-empty-email")
def admin_create_empty_email_user(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message("/admin", "请求校验失败，请刷新页面后重试")
    if not current_user.is_super_admin:
        return _redirect_with_message("/admin", "仅超级管理员可创建空邮箱账户")

    username = username.strip()
    if len(username) < 3:
        return _redirect_with_message("/admin", "用户名至少3位")
    if len(password) < 6:
        return _redirect_with_message("/admin", "密码至少6位")

    existing = db.query(User).filter(User.username == username).first()
    if existing:
        return _redirect_with_message("/admin", "用户名已存在")

    row = User(
        username=username,
        email=None,
        password_hash=hash_password(password),
        is_admin=False,
        is_super_admin=False,
        is_internal_invited=True,
        email_verified=False,
    )
    db.add(row)
    db.commit()
    return _redirect_with_message("/admin", f"空邮箱账户 {username} 创建成功", "success")


@router.post("/admin/users/{user_id}/issue-one-time-code")
def admin_issue_one_time_code(
    user_id: int,
    request: Request,
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message("/admin", "请求校验失败，请刷新页面后重试")
    if not current_user.is_admin:
        return _redirect_with_message("/admin", "仅管理员可发放一次性验证码")

    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        return _redirect_with_message("/admin", "用户不存在")
    if target.is_super_admin:
        return _redirect_with_message("/admin", "不能对超级管理员发放该验证码")
    if target.email:
        return _redirect_with_message("/admin", "该用户有邮箱，不需要管理员一次性验证码")

    code = f"{random.randint(100000, 999999)}"
    row = OneTimeLoginCode(
        user_id=target.id,
        issued_by_admin_id=current_user.id,
        code=code,
        expires_at=datetime.utcnow() + timedelta(minutes=10),
        is_used=False,
    )
    db.add(row)
    db.commit()
    return _redirect_with_message("/admin", f"给 {target.username} 的一次性验证码：{code}（10分钟内有效）", "success")


@router.post("/admin/users/{user_id}/grant-admin")
def admin_grant_admin(
    user_id: int,
    request: Request,
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message("/admin", "请求校验失败，请刷新页面后重试")
    if not current_user.is_super_admin:
        return _redirect_with_message("/admin", "仅超级管理员可任命管理员")

    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        return _redirect_with_message("/admin", "用户不存在")
    if target.is_super_admin:
        return _redirect_with_message("/admin", "超级管理员无需任命")
    if not target.email:
        return _redirect_with_message("/admin", "空邮箱账户在绑定邮箱前不能任命为管理员")
    if not target.email_verified:
        return _redirect_with_message("/admin", "该账户邮箱未验证，不能任命为管理员")

    target.is_admin = True
    db.commit()
    return _redirect_with_message("/admin", f"已任命 {target.username} 为管理员", "success")


@router.post("/admin/users/{user_id}/revoke-admin")
def admin_revoke_admin(
    user_id: int,
    request: Request,
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message("/admin", "请求校验失败，请刷新页面后重试")
    if not current_user.is_super_admin:
        return _redirect_with_message("/admin", "仅超级管理员可撤销管理员")

    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        return _redirect_with_message("/admin", "用户不存在")
    if target.is_super_admin:
        return _redirect_with_message("/admin", "不能撤销超级管理员权限")

    target.is_admin = False
    db.commit()
    return _redirect_with_message("/admin", f"已撤销 {target.username} 的管理员权限", "success")


@router.get("/account")
def account_page(request: Request, db: Session = Depends(get_db)):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    return _render(request, "account.html", db)


@router.post("/account/send-email-code")
def account_send_email_code(
    request: Request,
    email: str = Form(...),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message("/account", "请求校验失败，请刷新页面后重试")

    if not EMAIL_PATTERN.match(email):
        return _redirect_with_message("/account", "邮箱格式不正确")

    existed = db.query(User).filter(User.email == email, User.id != current_user.id).first()
    if existed:
        return _redirect_with_message("/account", "该邮箱已被占用")

    latest = (
        db.query(EmailVerification)
        .filter(EmailVerification.email == email)
        .order_by(EmailVerification.id.desc())
        .first()
    )
    latest_created = _normalize_utc_naive(latest.created_at) if latest else None
    if latest_created:
        wait_seconds = EMAIL_CODE_INTERVAL_SECONDS - int((_utcnow() - latest_created).total_seconds())
        if wait_seconds > 0:
            return _redirect_with_message("/account", f"发送过于频繁，请 {wait_seconds} 秒后再试")

    code = f"{random.randint(100000, 999999)}"
    row = EmailVerification(
        email=email,
        code=code,
        expires_at=datetime.utcnow() + timedelta(minutes=10),
        is_used=False,
    )
    db.add(row)
    db.commit()

    ok, msg = send_verification_email(email, code)
    if ok:
        return _redirect_with_message("/account", msg, "success")
    return _redirect_with_message("/account", f"{msg}，当前验证码：{code}（开发模式提示）")


@router.post("/account")
def account_update(
    request: Request,
    username: str = Form(...),
    email: str = Form(...),
    current_password: str = Form(...),
    csrf_token: str = Form(""),
    new_password: str = Form(""),
    email_code: str = Form(""),
    db: Session = Depends(get_db),
):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message("/account", "请求校验失败，请刷新页面后重试")

    if not verify_password(current_password, current_user.password_hash):
        return _redirect_with_message("/account", "当前密码错误")

    if len(username) < 3:
        return _redirect_with_message("/account", "用户名至少3位")
    if not EMAIL_PATTERN.match(email):
        return _redirect_with_message("/account", "邮箱格式不正确")

    existed_name = (
        db.query(User)
        .filter(User.username == username, User.id != current_user.id)
        .first()
    )
    if existed_name:
        return _redirect_with_message("/account", "用户名已被占用")

    existed_email = (
        db.query(User)
        .filter(User.email == email, User.id != current_user.id)
        .first()
    )
    if existed_email:
        return _redirect_with_message("/account", "邮箱已被占用")

    email_changed = (current_user.email or "") != email
    if email_changed:
        code = email_code.strip()
        if not code:
            return _redirect_with_message("/account", "修改邮箱必须填写邮箱验证码")

        latest_code = (
            db.query(EmailVerification)
            .filter(EmailVerification.email == email)
            .order_by(EmailVerification.id.desc())
            .first()
        )
        if (
            not latest_code
            or latest_code.is_used
            or (_normalize_utc_naive(latest_code.expires_at) or _utcnow()) < _utcnow()
            or latest_code.code != code
        ):
            return _redirect_with_message("/account", "邮箱验证码错误或已过期")

        latest_code.is_used = True

    current_user.username = username
    current_user.email = email
    if email_changed:
        current_user.email_verified = True
    if new_password:
        if len(new_password) < 6:
            return _redirect_with_message("/account", "新密码至少6位")
        current_user.password_hash = hash_password(new_password)

    db.commit()
    return _redirect_with_message("/account", "账户信息已更新", "success")


@router.post("/admin/categories")
def admin_create_category(
    request: Request,
    name: str = Form(...),
    description: str = Form(""),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message("/admin", "请求校验失败，请刷新页面后重试")
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="仅管理员可访问")
    safe_name = clean_user_text(name, max_len=80)
    safe_description = clean_user_text(description, max_len=500)
    if len(safe_name) < 2:
        return _redirect_with_message("/admin", "分类名称至少2位")

    existing = db.query(Category).filter(Category.name == safe_name).first()
    if existing:
        raise HTTPException(status_code=400, detail="分类已存在")

    category = Category(name=safe_name, description=safe_description)
    db.add(category)
    db.commit()
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/categories/{category_id}/delete")
def admin_delete_category(
    category_id: int,
    request: Request,
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message("/admin", "请求校验失败，请刷新页面后重试")
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="仅管理员可访问")
    category = db.query(Category).filter(Category.id == category_id).first()
    if not category:
        raise HTTPException(status_code=404, detail="分类不存在")

    db.delete(category)
    db.commit()
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/threads/{thread_id}/delete")
def admin_delete_thread(
    thread_id: int,
    request: Request,
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message("/admin", "请求校验失败，请刷新页面后重试")
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="仅管理员可访问")
    thread = db.query(Thread).filter(Thread.id == thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="主题不存在")

    db.delete(thread)
    db.commit()
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/forbidden-words")
def admin_create_forbidden_word(
    request: Request,
    word: str = Form(...),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message("/admin", "请求校验失败，请刷新页面后重试")
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="仅管理员可访问")

    cleaned = clean_user_text(word, max_len=64)
    if len(cleaned) < 1 or len(cleaned) > 64:
        raise HTTPException(status_code=400, detail="违禁词长度需在1-64之间")

    existing = db.query(ForbiddenWord).filter(ForbiddenWord.word == cleaned).first()
    if existing:
        raise HTTPException(status_code=400, detail="违禁词已存在")

    db.add(ForbiddenWord(word=cleaned))
    db.commit()
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/forbidden-words/{word_id}/delete")
def admin_delete_forbidden_word(
    word_id: int,
    request: Request,
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    current_user = get_current_web_user(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    if not _is_csrf_valid(request, csrf_token):
        return _redirect_with_message("/admin", "请求校验失败，请刷新页面后重试")
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="仅管理员可访问")

    row = db.query(ForbiddenWord).filter(ForbiddenWord.id == word_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="违禁词不存在")

    db.delete(row)
    db.commit()
    return RedirectResponse(url="/admin", status_code=303)
