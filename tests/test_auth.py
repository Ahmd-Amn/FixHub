import os
import unittest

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
