"""Config package — settings, database, redis, logging, security.

Phase 1 P1.1–P1.5.
"""

from src.config.database import close_db, get_db, init_db
from src.config.logging import get_logger, reset_logging, setup_logging
from src.config.redis import close_redis, get_redis, init_redis
from src.config.security import (
    create_access_token,
    decode_access_token,
    get_current_user_id,
    require_api_key,
    verify_api_key,
)
from src.config.settings import Settings, get_settings

__all__ = [
    # settings
    "Settings",
    "get_settings",
    # database
    "get_db",
    "init_db",
    "close_db",
    # redis
    "get_redis",
    "init_redis",
    "close_redis",
    # logging
    "setup_logging",
    "get_logger",
    "reset_logging",
    # security
    "create_access_token",
    "decode_access_token",
    "verify_api_key",
    "get_current_user_id",
    "require_api_key",
]
