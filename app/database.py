from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = "sqlite:///./forum.db"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def migrate_sqlite_schema():
    with engine.begin() as conn:
        tables = {
            row[0]
            for row in conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='table'")
            ).fetchall()
        }

        if "users" in tables:
            user_columns = {
                row[1] for row in conn.execute(text("PRAGMA table_info(users)")).fetchall()
            }
            if "is_admin" not in user_columns:
                conn.execute(text("ALTER TABLE users ADD COLUMN is_admin BOOLEAN DEFAULT 0"))
            if "email" not in user_columns:
                conn.execute(text("ALTER TABLE users ADD COLUMN email VARCHAR(128)"))
            if "email_verified" not in user_columns:
                conn.execute(text("ALTER TABLE users ADD COLUMN email_verified BOOLEAN DEFAULT 0"))
            if "is_super_admin" not in user_columns:
                conn.execute(text("ALTER TABLE users ADD COLUMN is_super_admin BOOLEAN DEFAULT 0"))
            if "is_internal_invited" not in user_columns:
                conn.execute(text("ALTER TABLE users ADD COLUMN is_internal_invited BOOLEAN DEFAULT 0"))
            if "created_at" not in user_columns:
                conn.execute(text("ALTER TABLE users ADD COLUMN created_at DATETIME"))
                conn.execute(
                    text(
                        "UPDATE users SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL"
                    )
                )
            if "last_login_at" not in user_columns:
                conn.execute(text("ALTER TABLE users ADD COLUMN last_login_at DATETIME"))
            if "empty_login_fail_count" not in user_columns:
                conn.execute(text("ALTER TABLE users ADD COLUMN empty_login_fail_count INTEGER DEFAULT 0"))
            if "empty_login_locked_until" not in user_columns:
                conn.execute(text("ALTER TABLE users ADD COLUMN empty_login_locked_until DATETIME"))
            if "empty_login_last_attempt_at" not in user_columns:
                conn.execute(text("ALTER TABLE users ADD COLUMN empty_login_last_attempt_at DATETIME"))

            conn.execute(
                text(
                    "UPDATE users SET is_super_admin = 1, is_admin = 1 WHERE username = 'admin'"
                )
            )
            conn.execute(
                text(
                    "UPDATE users SET is_internal_invited = 1 "
                    "WHERE email IS NULL AND is_super_admin = 0"
                )
            )
            conn.execute(
                text(
                    "UPDATE users SET is_admin = 0 "
                    "WHERE email IS NULL AND is_super_admin = 0"
                )
            )

        if "threads" in tables:
            thread_columns = {
                row[1] for row in conn.execute(text("PRAGMA table_info(threads)")).fetchall()
            }
            if "category_id" not in thread_columns:
                conn.execute(text("ALTER TABLE threads ADD COLUMN category_id INTEGER DEFAULT 1"))
            if "created_at" not in thread_columns:
                conn.execute(
                    text("ALTER TABLE threads ADD COLUMN created_at DATETIME DEFAULT CURRENT_TIMESTAMP")
                )
            if "updated_at" not in thread_columns:
                conn.execute(
                    text("ALTER TABLE threads ADD COLUMN updated_at DATETIME DEFAULT CURRENT_TIMESTAMP")
                )

        if "posts" in tables:
            post_columns = {
                row[1] for row in conn.execute(text("PRAGMA table_info(posts)")).fetchall()
            }
            if "created_at" not in post_columns:
                conn.execute(
                    text("ALTER TABLE posts ADD COLUMN created_at DATETIME DEFAULT CURRENT_TIMESTAMP")
                )


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
