import unittest
from types import SimpleNamespace

from pydantic import ValidationError

from backend.routes.user_routes import ALLOWED_ROLES, UserCreate, UserUpdate, resolve_user_role
from backend.auth import require_roles


def valid_user(**overrides):
    data = {
        "name": "Test User",
        "department": "ICU",
        "role": "User",
        "email": "test@example.com",
        "phone": "9876543210",
        "username": "Test.User",
        "password": "a-secure-password",
    }
    data.update(overrides)
    return data


class UserValidationTests(unittest.TestCase):
    def test_ward_boy_is_a_supported_login_role(self):
        self.assertIn("WardBoy", ALLOWED_ROLES)

    def test_central_store_is_a_supported_login_role(self):
        self.assertIn("CentralStore", ALLOWED_ROLES)

    def test_engineering_hod_roles_are_supported(self):
        self.assertTrue({"BiomedicalHOD", "ElectricalHOD", "ITHOD"}.issubset(ALLOWED_ROLES))
        self.assertEqual(require_roles("BME")(current_user=SimpleNamespace(role="BiomedicalHOD")).role, "BiomedicalHOD")
        self.assertEqual(require_roles("Electrical")(current_user=SimpleNamespace(role="ElectricalHOD")).role, "ElectricalHOD")
        self.assertEqual(require_roles("IT")(current_user=SimpleNamespace(role="ITHOD")).role, "ITHOD")

    def test_hod_checkbox_resolves_department_access_without_a_dropdown_role(self):
        self.assertEqual(resolve_user_role("BME", "Biomedical Engineering", True), "BiomedicalHOD")
        self.assertEqual(resolve_user_role("Electrical", "Electrical Engineering", True), "ElectricalHOD")
        self.assertEqual(resolve_user_role("IT", "IT Department", True), "ITHOD")
        self.assertEqual(resolve_user_role("User", "Plumbing Department", True), "User")
        self.assertEqual(resolve_user_role("Business", "Finance Department", True), "Business")
        self.assertEqual(resolve_user_role("BiomedicalHOD", "Biomedical Engineering", False), "BME")

    def test_new_users_require_a_strong_initial_password(self):
        with self.assertRaises(ValidationError):
            UserCreate(**valid_user(password="short"))
        with self.assertRaises(ValidationError):
            UserCreate(**valid_user(password=" " * 12))

    def test_usernames_are_normalized(self):
        user = UserCreate(**valid_user())
        self.assertEqual(user.username, "test.user")

    def test_update_allows_no_password_but_rejects_a_short_replacement(self):
        without_password = valid_user(password="")
        self.assertEqual(UserUpdate(**without_password).password, "")

        with self.assertRaises(ValidationError):
            UserUpdate(**valid_user(password="replacement"))


if __name__ == "__main__":
    unittest.main()
