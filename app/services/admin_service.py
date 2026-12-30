"""Admin-only authorization guards: REQ-017 (Manage User Accounts),
REQ-018 (Manage Provider Accounts), REQ-019 (Manage Service Catalog
oversight). The BR-009 deactivation rule itself is unchanged for admin
(reuses catalog_service.can_deactivate_service) -- this module only
decides whether the caller is allowed to invoke that action at all."""


def can_manage_accounts(role: str) -> bool:
    """REQ-017/REQ-018: only an admin may activate/deactivate a
    customer or provider account."""
    return role == "ADMIN"


def can_oversee_catalog(role: str) -> bool:
    """REQ-019: only an admin may deactivate a service system-wide for
    oversight reasons (the BR-009 future-appointment guard still
    applies on top of this check)."""
    return role == "ADMIN"
