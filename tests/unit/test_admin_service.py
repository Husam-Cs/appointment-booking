"""EP tests for REQ-017/018/019 (admin-only guards)."""
from app.services.admin_service import can_manage_accounts, can_oversee_catalog


def test_ep_admin_can_manage_accounts():
    assert can_manage_accounts("ADMIN") is True


def test_ep_customer_cannot_manage_accounts():
    assert can_manage_accounts("CUSTOMER") is False


def test_ep_provider_cannot_manage_accounts():
    assert can_manage_accounts("PROVIDER") is False


def test_ep_admin_can_oversee_catalog():
    assert can_oversee_catalog("ADMIN") is True


def test_ep_provider_cannot_oversee_catalog():
    assert can_oversee_catalog("PROVIDER") is False
