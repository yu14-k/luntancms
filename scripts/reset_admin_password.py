from app.core.security import hash_password
from app.database import SessionLocal
from app.models.user import User


def main() -> None:
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.username == "admin").first()
        if not admin:
            admin = User(username="admin", password_hash=hash_password("admin123"), is_admin=True)
            db.add(admin)
            db.commit()
            print("created admin/admin123")
            return

        admin.password_hash = hash_password("admin123")
        admin.is_admin = True
        db.commit()
        print("reset admin password to admin123")
    finally:
        db.close()


if __name__ == "__main__":
    main()
