import os
import unittest
<<<<<<< HEAD
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.routers.auth import User, require_admin
from main import app


class AuthenticationTest(unittest.TestCase):
    def test_registration_login_and_access(self):
        engine = create_engine("sqlite://", poolclass=StaticPool,
                               connect_args={"check_same_thread": False})
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)

        def test_db():
            with Session(engine) as db:
                yield db

        app.dependency_overrides[get_db] = test_db
        self.addCleanup(app.dependency_overrides.pop, get_db)
        secret = "test-only-secret-" * 3
        data = {"username": "customer", "name": "Customer",
                "email": "customer@example.com", "password": "test-only-password",
                "phone_number": "+60 12-345 6789"}
        with patch.dict(os.environ, JWT_SECRET_KEY=secret, ADMIN_REGISTRATION_KEY=""), TestClient(app) as client:
            without_phone = {key: value for key, value in data.items() if key != "phone_number"}
            self.assertEqual(client.post("/api/auth/register", json=without_phone).status_code, 422)
            self.assertEqual(client.post("/api/auth/register", json={**data, "role": "admin"}).status_code, 422)
            self.assertEqual(client.post("/api/auth/register", json={**data, "phone_number": "invalid"}).status_code, 422)
            self.assertEqual(client.post("/api/auth/register", json={**data, "phone_number": "+44 7700 900123"}).status_code, 422)
            self.assertEqual(client.post("/api/auth/register", json={**data, "phone_number": ""}).status_code, 422)
            response = client.post("/api/auth/register", json=data)
            self.assertEqual(response.status_code, 201)
            profile = response.json()
            self.assertEqual(profile["role"], "customer")
            self.assertEqual(profile["phone_number"], "+60123456789")
            with Session(engine) as db:
                self.assertTrue(db.get(User, profile["id"]).password_hash.startswith("$argon2id$"))
            self.assertEqual(client.post("/api/auth/register", json=data).status_code, 409)
            login = {"username": data["username"], "password": data["password"]}
            self.assertEqual(client.post("/api/auth/login", json={**login, "password": "wrong"}).status_code, 401)
            self.assertEqual(client.get("/regAdmin").status_code, 404)
            owner_key = "a" * 64
            with patch.dict(os.environ, ADMIN_REGISTRATION_KEY=owner_key):
                self.assertEqual(client.get("/regAdmin").status_code, 401)
                self.assertEqual(client.get("/regAdmin", auth=("owner", "wrong")).status_code, 401)
                self.assertEqual(client.get("/regAdmin", auth=("owner", owner_key)).status_code, 200)
                new_admin = {**data, "username": "workshop", "email": "workshop@example.com"}
                self.assertEqual(client.post("/api/auth/register-admin", json=new_admin).status_code, 401)
                self.assertEqual(client.post("/api/auth/register-admin", json=without_phone,
                                             auth=("owner", owner_key)).status_code, 422)
                response = client.post("/api/auth/register-admin", json=new_admin, auth=("owner", owner_key))
                self.assertEqual(response.status_code, 201)
                self.assertEqual(response.json()["role"], "admin")
                self.assertEqual(response.json()["phone_number"], "+60123456789")
                with Session(engine) as db:
                    self.assertTrue(db.get(User, response.json()["id"]).password_hash.startswith("$argon2id$"))
            email_login = client.post("/api/auth/login", json={**login, "username": data["email"]})
            self.assertEqual(email_login.status_code, 200)
            token = client.post("/api/auth/login", json=login).json()["access_token"]
            self.assertEqual(client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).json(), profile)
            headers = {"Authorization": f"Bearer {token}"}
            edits = {"name": " Updated Customer ", "username": "customer", "email": data["email"]}
            self.assertEqual(client.put("/api/auth/me", json={**edits, "current_password": data["password"]}).status_code, 401)
            self.assertEqual(client.put("/api/auth/me", headers=headers, json=edits).status_code, 422)
            self.assertEqual(client.put("/api/auth/me", headers=headers,
                                        json={**edits, "current_password": "incorrect"}).status_code, 403)
            edits["current_password"] = data["password"]
            response = client.put("/api/auth/me", headers=headers, json=edits)
            self.assertEqual(response.json(), {**profile, "name": "Updated Customer"})
            edits["email"] = "NEW@example.com"
            self.assertEqual(client.put("/api/auth/me", headers=headers,
                                        json={**edits, "username": "workshop"}).status_code, 409)
            self.assertEqual(client.put("/api/auth/me", headers=headers,
                                        json={**edits, "role": "admin"}).status_code, 422)
            response = client.put("/api/auth/me", headers=headers, json=edits)
            self.assertEqual(response.json(), {**profile, "name": "Updated Customer", "email": "new@example.com"})
            self.assertEqual(client.get("/api/auth/me", headers=headers).json(), response.json())
            response = client.put("/api/auth/me", headers=headers, json={**edits, "phone_number": "012-555 0123"})
            self.assertEqual(response.json()["phone_number"], "+60125550123")
            response = client.put("/api/auth/me", headers=headers, json={**edits, "phone_number": ""})
            self.assertEqual(response.status_code, 422)
            self.assertEqual(client.get("/api/auth/me", headers=headers).json()["phone_number"], "+60125550123")
            self.assertEqual(client.get("/customer/profile").status_code, 200)
            new_password = "updated-test-password"
            passwords = {"current_password": data["password"], "new_password": new_password,
                         "confirm_password": new_password}
            password_path = "/api/auth/me/password"
            self.assertEqual(client.post(password_path, json=passwords).status_code, 401)
            self.assertEqual(client.post(password_path, headers=headers,
                                         json={**passwords, "confirm_password": "different-password"}).status_code, 422)
            self.assertEqual(client.post(password_path, headers=headers,
                                         json={**passwords, "current_password": "incorrect"}).status_code, 403)
            self.assertEqual(client.post(password_path, headers=headers, json=passwords).status_code, 200)
            self.assertEqual(client.post("/api/auth/login", json=login).status_code, 401)
            self.assertEqual(client.post("/api/auth/login",
                                         json={**login, "password": new_password}).status_code, 200)
            self.assertEqual(client.get("/api/payments/admin/list", headers={"Authorization": f"Bearer {token}"}).status_code, 403)
            expired = jwt.encode(
                {"sub": str(profile["id"]), "iss": "fixhub",
                 "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
                secret, algorithm="HS256",
            )
            for invalid in ("invalid", expired):
                self.assertEqual(client.get("/api/auth/me", headers={"Authorization": f"Bearer {invalid}"}).status_code, 401)
            with Session(engine) as db:
                from fastapi import HTTPException

                user = db.get(User, profile["id"])
                with self.assertRaises(HTTPException) as error:
                    require_admin(user)
                self.assertEqual(error.exception.status_code, 403)
                user.role = "admin"
                self.assertEqual(require_admin(user).role, "admin")
=======

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from fixhub.controllers.auth import current_user, login, register
from fixhub.models import Base
from fixhub.models.user import User  # noqa: F401


class AuthTests(unittest.TestCase):
    def test_register_login_and_token(self):
        os.environ["JWT_SECRET_KEY"] = "test-secret-with-at-least-32-bytes-long"
        os.environ["JWT_ALGORITHM"] = "HS256"
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            user = register(db, "Test@Example.com", "password123")
            self.assertEqual(user.email, "test@example.com")
            self.assertEqual(current_user(db, login(db, "test@example.com", "password123")).id, user.id)
            with self.assertRaises(HTTPException) as error:
                register(db, "test@example.com", "password123")
            self.assertEqual(error.exception.status_code, 409)
            with self.assertRaises(HTTPException) as error:
                login(db, "test@example.com", "wrongpass")
            self.assertEqual(error.exception.status_code, 401)
            with self.assertRaises(HTTPException) as error:
                current_user(db, "bad-token")
            self.assertEqual(error.exception.status_code, 401)


if __name__ == "__main__":
    unittest.main()
>>>>>>> FixHub/main
