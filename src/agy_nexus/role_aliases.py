"""Single source of truth for the permanent 11-role subagent roster and legacy aliases.

Stdlib-only module with zero internal package imports so any layer can import
canonical role metadata and retroactive alias normalization without circularity.
"""

from __future__ import annotations

from typing import Any


def _spec(
    aliases: tuple[str, ...],
    target_model: str,
    effort: str,
    tool_class: str,
    pool: str,
    default_model_key: str,
    *,
    non_inherited: bool = False,
    is_subagent: bool = True,
    shell_free: bool = False,
) -> dict[str, Any]:
    """Build a normalized canonical role specification dictionary."""
    return {
        "aliases": aliases,
        "targetModel": target_model,
        "effort": effort,
        "tool_class": tool_class,
        "pool": pool,
        "default_model_key": default_model_key,
        "non_inherited": non_inherited,
        "is_subagent": is_subagent,
        "shell_free": shell_free,
    }


def _normalize_role_token(raw_role: str | None) -> str:
    """Normalize a raw role identifier to lowercase hyphenated form without .md."""
    if not raw_role:
        return ""
    normalized = raw_role.strip().lower().replace("_", "-")
    return normalized[:-3] if normalized.endswith(".md") else normalized


CANONICAL_ROLE_SPECS: dict[str, dict[str, Any]] = {
    "lead-architect": _spec(
        ("argon-architect",), "Gemini 4 Carbon", "High", "RO+Ex", "google", "carbon"
    ),
    "swarm-orchestrator": _spec(
        (), "Gemini 4 Carbon", "Medium", "RO", "google", "carbon", is_subagent=False
    ),
    "repo-scout": _spec(
        ("flash-scout",), "Gemini Helium", "Low", "RO+Ex", "google", "helium"
    ),
    "test-auditor": _spec(
        ("flash-auditor",), "Gemini Helium", "Low", "RO+Ex", "google", "helium"
    ),
    "gemini-surgeon": _spec(
        ("flash-surgeon", "hydrogen-surgeon"), "Gemini Helium", "High", "RW+Ex", "google", "helium"
    ),
    "gemini-specialist": _spec(
        ("neon-surgeon", "argon-surgeon"), "Gemini 4 Neon", "Medium", "RW+Ex", "google", "neon"
    ),
    "partner-specialist": _spec(
        ("claude-specialist",),
        "Claude Sonnet 5.5",
        "Medium",
        "RW+Ex",
        "claude",
        "claude_sonnet_5_5",
        non_inherited=True,
    ),
    "partner-backup": _spec(
        ("pool-failover",), "Claude Sonnet 5.5", "Medium", "RO+Ex", "claude", "claude_sonnet_5_5"
    ),
    "primary-sentinel": _spec(
        ("carbon-sentinel",),
        "Gemini 4 Carbon",
        "High",
        "RO",
        "google",
        "carbon",
        non_inherited=True,
        shell_free=True,
    ),
    "secondary-sentinel": _spec(
        ("argon-sentinel",), "Gemini 4 Neon", "High", "RO", "google", "neon", shell_free=True
    ),
    "partner-sentinel": _spec(
        ("claude-sentinel",),
        "Claude Sonnet 5.5",
        "High",
        "RO",
        "claude",
        "claude_sonnet_5_5",
        non_inherited=True,
        shell_free=True,
    ),
}

CANONICAL_11_ROLES: tuple[str, ...] = tuple(CANONICAL_ROLE_SPECS.keys())
SUBAGENT_10_ROLES: tuple[str, ...] = tuple(
    role for role, spec in CANONICAL_ROLE_SPECS.items() if spec["is_subagent"]
)

LEGACY_TO_CANONICAL: dict[str, str] = {
    _normalize_role_token(alias): canonical
    for canonical, spec in CANONICAL_ROLE_SPECS.items()
    for alias in spec["aliases"]
}

ROLE_ALIASES: dict[str, str] = {
    **{canonical: canonical for canonical in CANONICAL_11_ROLES},
    **LEGACY_TO_CANONICAL,
}

READONLY_CANONICAL_ROLES: frozenset[str] = frozenset(
    role for role, spec in CANONICAL_ROLE_SPECS.items() if str(spec["tool_class"]).startswith("RO")
)
PARTNER_CANONICAL_ROLES: frozenset[str] = frozenset(
    role for role, spec in CANONICAL_ROLE_SPECS.items() if spec["pool"] == "claude"
)
SHELL_FREE_SENTINEL_ROLES: frozenset[str] = frozenset(
    role for role, spec in CANONICAL_ROLE_SPECS.items() if spec["shell_free"]
)


def resolve_canonical_role(raw_role: str | None) -> str:
    """Resolve a raw or legacy role identifier to its canonical role name."""
    normalized = _normalize_role_token(raw_role)
    if not normalized:
        return ""
    return ROLE_ALIASES.get(normalized, normalized)


def is_known_role(raw_role: str | None) -> bool:
    """Return True if raw_role resolves to one of the 11 canonical roles."""
    return resolve_canonical_role(raw_role) in CANONICAL_ROLE_SPECS


def is_readonly_role(raw_role: str | None) -> bool:
    """Return True if raw_role resolves to a read-only canonical role."""
    return resolve_canonical_role(raw_role) in READONLY_CANONICAL_ROLES


def is_partner_role(raw_role: str | None) -> bool:
    """Return True if raw_role resolves to a partner (Claude pool) canonical role."""
    return resolve_canonical_role(raw_role) in PARTNER_CANONICAL_ROLES


def get_role_aliases(canonical_role: str) -> tuple[str, ...]:
    """Return legacy aliases for a canonical (or resolvable legacy) role."""
    resolved = resolve_canonical_role(canonical_role)
    spec = CANONICAL_ROLE_SPECS.get(resolved)
    return tuple(spec["aliases"]) if spec is not None else ()


def get_legacy_and_canonical_names(canonical_role: str) -> tuple[str, ...]:
    """Return the canonical role name followed by all legacy aliases."""
    resolved = resolve_canonical_role(canonical_role)
    spec = CANONICAL_ROLE_SPECS.get(resolved)
    return (resolved, *spec["aliases"]) if spec is not None else ()


__all__ = [
    "CANONICAL_11_ROLES",
    "CANONICAL_ROLE_SPECS",
    "LEGACY_TO_CANONICAL",
    "PARTNER_CANONICAL_ROLES",
    "READONLY_CANONICAL_ROLES",
    "ROLE_ALIASES",
    "SHELL_FREE_SENTINEL_ROLES",
    "SUBAGENT_10_ROLES",
    "get_legacy_and_canonical_names",
    "get_role_aliases",
    "is_known_role",
    "is_partner_role",
    "is_readonly_role",
    "resolve_canonical_role",
]
