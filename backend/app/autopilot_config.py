import os
from uuid import UUID


def autopilot_application_ids() -> tuple[str, ...]:
    raw = os.getenv("SENTINELX_AUTOPILOT_APPLICATION_IDS", "")
    retired = os.getenv("SENTINELX_RETIRED_APPLICATION_ID") or os.getenv("SENTINELX_SANDBOX_APPLICATION_ID")
    ids = dict.fromkeys(str(UUID(item.strip())) for item in raw.split(",") if item.strip())
    ids.pop(retired, None)
    return tuple(ids)
