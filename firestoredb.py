"""
Backwards-compatible database facade.
Delegates all synchronous operations to database.sqlite_db.
"""

from database.sqlite_db import *  # noqa: F401, F403
from database.sqlite_db import _get_current_timestamp  # noqa: F401
from database.sqlite_db import __dict__ as _db_dict

__all__ = [name for name in _db_dict if not name.startswith("_")] + ["_get_current_timestamp"]
