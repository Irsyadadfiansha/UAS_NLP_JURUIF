"""
Seed script for initial admin account (and optional student test account).
Usage:
    python -m scripts.seed --admin-only
    python -m scripts.seed --create-student --student-email mhs@juruif.local --student-nim 12345678 --student-password Password123! --student-name "Mahasiswa Uji"
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import User


def ensure_admin() -> None:
    settings = get_settings()
    db = SessionLocal()
    try:
        existing = db.scalar(select(User).where(User.email == settings.admin_email))
        if existing is not None:
            print(f"[seed] Admin already exists: {existing.email}")
            return
        admin = User(
            email=settings.admin_email,
            nim=None,
            full_name="Administrator JuruIF",
            password_hash=hash_password(settings.admin_password),
            role="admin",
            is_active=True,
        )
        db.add(admin)
        db.commit()
        print(f"[seed] Admin account created: {admin.email}")
    finally:
        db.close()


def ensure_student(email: str, nim: str | None, password: str, full_name: str) -> None:
    db = SessionLocal()
    try:
        existing = db.scalar(select(User).where(User.email == email))
        if existing is not None:
            print(f"[seed] Student already exists: {existing.email}")
            return
        if nim:
            existing_nim = db.scalar(select(User).where(User.nim == nim))
            if existing_nim is not None:
                print(f"[seed] Student with NIM {nim} already exists.")
                return
        student = User(
            email=email,
            nim=nim,
            full_name=full_name,
            password_hash=hash_password(password),
            role="student",
            is_active=True,
        )
        db.add(student)
        db.commit()
        print(f"[seed] Student account created: {student.email} (NIM: {student.nim or '-'})")
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed JuruIF accounts")
    parser.add_argument("--admin-only", action="store_true", help="Only ensure admin account exists")
    parser.add_argument("--create-student", action="store_true", help="Create a student account")
    parser.add_argument("--student-email", default=None)
    parser.add_argument("--student-nim", default=None)
    parser.add_argument("--student-password", default=None)
    parser.add_argument("--student-name", default="Mahasiswa")
    args = parser.parse_args()

    ensure_admin()
    if args.create_student and not args.admin_only:
        if not args.student_email or not args.student_password:
            print("[seed] --student-email and --student-password are required with --create-student")
            return 1
        ensure_student(
            email=args.student_email,
            nim=args.student_nim,
            password=args.student_password,
            full_name=args.student_name,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
