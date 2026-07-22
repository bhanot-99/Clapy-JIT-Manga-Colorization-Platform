"""src/utils/hashing.py

Purpose: derive_seed — deterministic per-(anime, chapter, page, panel)
         diffusion seed, per PRD F-2.8: ``manual_seed(md5(anime:ch:page:panel))``.
         Re-running the same page produces bit-identical output, which is
         essential for cache key stability (CLAUDE.md invariant #5,
         Determinism).
Phase: P4.8
"""

from __future__ import annotations

import hashlib

# torch.Generator.manual_seed accepts any Python int, but we mask to 63
# bits to stay a positive value on every platform/backend without relying
# on unsigned-integer wraparound semantics.
_SEED_MASK = (1 << 63) - 1


def derive_seed(anime_id: str, chapter: str, page: str, panel: int | str) -> int:
    """Derive a deterministic diffusion seed from a page/panel identity.

    Args:
        anime_id: Identifier of the anime series.
        chapter:  Chapter identifier.
        page:     Page identifier.
        panel:    Panel index (or identifier) within the page.

    Returns:
        A non-negative integer in [0, 2**63 - 1], suitable for
        ``torch.Generator.manual_seed``. The same inputs always produce
        the same output.
    """
    key = f"{anime_id}:{chapter}:{page}:{panel}"
    digest = hashlib.md5(
        key.encode("utf-8")
    ).hexdigest()  # noqa: S324 — non-cryptographic use, PRD-mandated
    return int(digest, 16) & _SEED_MASK
