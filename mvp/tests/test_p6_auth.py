"""P6 tests — password hashing, JWT, authentication, RBAC permissions (pure)."""
import unittest

from app.core.auth import ROLE_PERMISSIONS, User, authenticate, has_permission
from app.core.security import (
    create_access_token,
    decode_token,
    hash_password,
    verify_password,
)


class TestPasswordHash(unittest.TestCase):
    def test_hash_then_verify(self):
        h = hash_password("s3cret")
        self.assertTrue(verify_password("s3cret", h))
        self.assertFalse(verify_password("wrong", h))

    def test_random_salt(self):
        self.assertNotEqual(hash_password("x"), hash_password("x"))

    def test_corrupt_hash_is_false(self):
        self.assertFalse(verify_password("x", "garbage"))


class TestJWT(unittest.TestCase):
    def test_roundtrip(self):
        token = create_access_token("alice", "auditor")
        payload = decode_token(token)
        self.assertEqual(payload["sub"], "alice")
        self.assertEqual(payload["role"], "auditor")

    def test_garbage_token_returns_none(self):
        self.assertIsNone(decode_token("not.a.jwt"))


class TestAuthenticate(unittest.TestCase):
    def test_default_admin(self):
        u = authenticate("admin", "admin123")
        self.assertIsNotNone(u)
        self.assertEqual(u.role, "admin")

    def test_wrong_password(self):
        self.assertIsNone(authenticate("admin", "nope"))

    def test_unknown_user(self):
        self.assertIsNone(authenticate("ghost", "x"))


class TestRBAC(unittest.TestCase):
    def test_admin_has_all(self):
        self.assertTrue(has_permission(User("a", "admin"), "admin"))
        self.assertTrue(has_permission(User("a", "admin"), "audit"))

    def test_analyst_read_only(self):
        self.assertTrue(has_permission(User("a", "analyst"), "read"))
        self.assertFalse(has_permission(User("a", "analyst"), "audit"))

    def test_auditor_can_audit_not_admin(self):
        self.assertTrue(has_permission(User("a", "auditor"), "audit"))
        self.assertFalse(has_permission(User("a", "auditor"), "admin"))

    def test_all_roles_defined(self):
        self.assertEqual(
            set(ROLE_PERMISSIONS), {"admin", "auditor", "inspector", "analyst"}
        )


if __name__ == "__main__":
    unittest.main()
