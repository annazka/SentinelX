import os
from uuid import UUID


def autopilot_application_ids() -> tuple[str, ...]:
    raw = os.getenv("SENTINELX_AUTOPILOT_APPLICATION_IDS", "")
    return tuple(dict.fromkeys(str(UUID(item.strip())) for item in raw.split(",") if item.strip()))
