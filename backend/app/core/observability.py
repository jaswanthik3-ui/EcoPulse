"""Optional Langfuse tracing helper (gracefully disabled when unconfigured)."""

import logging
from typing import Any, Dict, Optional

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def trace_llm_event(
    name: str,
    user_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> None:
    """Record a non-blocking metadata trace if Langfuse is explicitly enabled."""
    settings = get_settings()
    if not (
        settings.langfuse_enabled
        and settings.langfuse_public_key.strip()
        and settings.langfuse_secret_key.strip()
    ):
        return

    try:
        from langfuse import Langfuse

        client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        )
        client.trace(
            name=name,
            user_id=user_id,
            metadata=metadata or {},
        )
        client.flush()
    except Exception as exc:
        logger.debug("Langfuse trace skipped: %s", type(exc).__name__)
