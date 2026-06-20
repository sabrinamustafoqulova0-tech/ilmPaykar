#!/usr/bin/env python3
"""
Test script to verify role system works correctly.
Run: python -m scripts.test_roles
"""

import sys
sys.path.insert(0, '.')

from app.models.role import SystemRoles, Permissions, ROLE_PERMISSIONS, get_user_permissions
from app.models.user import VALID_SYSTEM_ROLES
from app.core.security import (
    is_admin, is_system_admin, is_learning_admin, is_hr_admin, can_view_analytics
)


class MockUser:
    """Mock user for testing."""
    def __init__(self, system_role: str):
        self.system_role = system_role


def test_valid_system_roles():
    """Test that all SystemRoles constants are in VALID_SYSTEM_ROLES."""
    print("\n=== Testing VALID_SYSTEM_ROLES ===")

    roles_to_check = [
        SystemRoles.SYS_ADMIN,
        SystemRoles.LD_ADMIN,
        SystemRoles.HR_ADMIN,
        SystemRoles.STORE_ADMIN,
        SystemRoles.DIRECTOR,
        SystemRoles.LEARNER,
        SystemRoles.CASHIER,
        SystemRoles.SELLER,
        SystemRoles.SENIOR_SELLER,
    ]

    all_valid = True
    for role in roles_to_check:
        is_valid = role in VALID_SYSTEM_ROLES
        status = "✓" if is_valid else "✗"
        print(f"  {status} {role}: {'valid' if is_valid else 'MISSING!'}")
        if not is_valid:
            all_valid = False

    return all_valid


def test_role_permissions():
    """Test that all roles have permissions defined."""
    print("\n=== Testing ROLE_PERMISSIONS ===")

    all_have_perms = True
    for role in VALID_SYSTEM_ROLES:
        perms = ROLE_PERMISSIONS.get(role, [])
        has_perms = len(perms) > 0
        status = "✓" if has_perms else "✗"
        print(f"  {status} {role}: {len(perms)} permissions")
        if not has_perms:
            all_have_perms = False

    return all_have_perms


def test_admin_helpers():
    """Test admin helper functions."""
    print("\n=== Testing Admin Helpers ===")

    test_cases = [
        (SystemRoles.SYS_ADMIN, {
            "is_admin": True,
            "is_system_admin": True,
            "is_learning_admin": True,
            "is_hr_admin": True,
            "can_view_analytics": True,
        }),
        (SystemRoles.LD_ADMIN, {
            "is_admin": True,
            "is_system_admin": False,
            "is_learning_admin": True,
            "is_hr_admin": False,
            "can_view_analytics": True,
        }),
        (SystemRoles.HR_ADMIN, {
            "is_admin": True,
            "is_system_admin": False,
            "is_learning_admin": False,
            "is_hr_admin": True,
            "can_view_analytics": True,
        }),
        (SystemRoles.STORE_ADMIN, {
            "is_admin": True,
            "is_system_admin": False,
            "is_learning_admin": False,
            "is_hr_admin": False,
            "can_view_analytics": True,
        }),
        (SystemRoles.DIRECTOR, {
            "is_admin": False,
            "is_system_admin": False,
            "is_learning_admin": False,
            "is_hr_admin": False,
            "can_view_analytics": True,
        }),
        (SystemRoles.LEARNER, {
            "is_admin": False,
            "is_system_admin": False,
            "is_learning_admin": False,
            "is_hr_admin": False,
            "can_view_analytics": False,
        }),
    ]

    all_passed = True
    for role, expected in test_cases:
        user = MockUser(role)
        results = {
            "is_admin": is_admin(user),
            "is_system_admin": is_system_admin(user),
            "is_learning_admin": is_learning_admin(user),
            "is_hr_admin": is_hr_admin(user),
            "can_view_analytics": can_view_analytics(user),
        }

        passed = results == expected
        status = "✓" if passed else "✗"
        print(f"  {status} {role}:")

        for func_name, expected_val in expected.items():
            actual_val = results[func_name]
            match = "✓" if actual_val == expected_val else "✗"
            print(f"      {match} {func_name}: {actual_val} (expected {expected_val})")

        if not passed:
            all_passed = False

    return all_passed


def test_get_user_permissions():
    """Test get_user_permissions function."""
    print("\n=== Testing get_user_permissions ===")

    # Test sys_admin has full access
    sys_admin_perms = get_user_permissions(SystemRoles.SYS_ADMIN)
    has_full = "*" in sys_admin_perms
    print(f"  {'✓' if has_full else '✗'} sys_admin has '*' permission: {has_full}")

    # Test learner has limited access
    learner_perms = get_user_permissions(SystemRoles.LEARNER)
    has_courses_view = Permissions.COURSES_VIEW in learner_perms
    has_no_admin = "*" not in learner_perms
    print(f"  {'✓' if has_courses_view else '✗'} learner can view courses: {has_courses_view}")
    print(f"  {'✓' if has_no_admin else '✗'} learner has no admin rights: {has_no_admin}")

    # Test unknown role gets learner permissions
    unknown_perms = get_user_permissions("unknown_role")
    same_as_learner = unknown_perms == learner_perms
    print(f"  {'✓' if same_as_learner else '✗'} unknown role gets learner permissions: {same_as_learner}")

    return has_full and has_courses_view and has_no_admin and same_as_learner


def main():
    print("=" * 50)
    print("Role System Verification")
    print("=" * 50)

    results = []

    results.append(("VALID_SYSTEM_ROLES", test_valid_system_roles()))
    results.append(("ROLE_PERMISSIONS", test_role_permissions()))
    results.append(("Admin Helpers", test_admin_helpers()))
    results.append(("get_user_permissions", test_get_user_permissions()))

    print("\n" + "=" * 50)
    print("Summary")
    print("=" * 50)

    all_passed = True
    for name, passed in results:
        status = "✓ PASSED" if passed else "✗ FAILED"
        print(f"  {status}: {name}")
        if not passed:
            all_passed = False

    print()
    if all_passed:
        print("All tests passed! Role system is working correctly.")
        return 0
    else:
        print("Some tests failed! Please review the issues above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
