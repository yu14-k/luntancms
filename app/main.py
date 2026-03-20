from fastapi import FastAPI, Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from app.database import Base, SessionLocal, engine, migrate_sqlite_schema
from app.models.category import Category
from app.models.user import User
from app.core.security import hash_password
from app.models import category, email_verification, forbidden_word, one_time_login_code, post, thread, user  # noqa: F401
from app.routers import auth, categories, posts, threads, web

app = FastAPI(title="论坛 CMS", version="1.0.0")


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response: Response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    response.headers[
        "Content-Security-Policy"
    ] = "default-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.on_event("startup")
def startup_event():
    Base.metadata.create_all(bind=engine)
    migrate_sqlite_schema()
    db: Session = SessionLocal()
    try:
        default_category = db.query(Category).first()
        if not default_category:
            db.add(Category(name="默认分类", description="系统自动创建的默认分类"))
            db.commit()
    finally:
        db.close()
    # 确保存在默认管理员账号（仅当不存在时创建）
    db = SessionLocal()
    try:
        admin_user = db.query(User).filter(User.username == "admin").first()
        if not admin_user:
            # 默认管理员密码设为 admin123（至少6位，便于前端验证）
            admin_user = User(
                username="admin",
                email="admin@local.test",
                password_hash=hash_password("admin123"),
                is_admin=True,
                is_super_admin=True,
                is_internal_invited=False,
            )
            db.add(admin_user)
            db.commit()
        else:
            admin_user.is_admin = True
            admin_user.is_super_admin = True
            if not admin_user.email:
                admin_user.email = "admin@local.test"
            db.commit()
    finally:
        db.close()


app.include_router(auth.router)
app.include_router(threads.router)
app.include_router(posts.router)
app.include_router(categories.router)
app.include_router(web.router)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
