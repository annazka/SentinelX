from __future__ import annotations

import logging
import signal
import time
from pathlib import Path

from .api import AgentAPI, AgentAPIError
from .collectors import Collector
from .config import load_settings
from .executor import ActionExecutor


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("sentinelx.agent")
stopping = False


def _stop(_signum: int, _frame: object) -> None:
    global stopping
    stopping = True


def poll_action(api: AgentAPI, executor: ActionExecutor | None) -> None:
    if executor:
        executor.retry_pending()
    action = api.claim_action()
    if not action:
        return
    if executor:
        executor.process(action)
    else:
        api.action_result(action["action_id"], "rejected", [
            "This agent is configured for monitoring only. Application mitigation endpoints have not been configured."
        ])
        logger.warning("Mitigation refused: application integration is not configured")


def run(env_file: Path | None = None) -> None:
    global stopping
    settings = load_settings(env_file)
    api = AgentAPI(settings)
    collector = Collector(settings)
    executor = None
    if settings.application_integration:
        executor = ActionExecutor(settings, api)
        executor.recover_interrupted()
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    now = 0.0
    next_heartbeat = now
    next_telemetry = now
    next_action_poll = now
    agent_status = "healthy"
    logger.info("SentinelX agent started for configured application")
    try:
        while not stopping:
            now = time.monotonic()
            if now >= next_heartbeat:
                try:
                    api.heartbeat(agent_status)
                    logger.info("Heartbeat accepted")
                except AgentAPIError as error:
                    logger.warning("Heartbeat failed: %s", error)
                next_heartbeat = now + settings.heartbeat_interval

            if now >= next_telemetry:
                try:
                    events = collector.collect()
                except Exception as error:
                    logger.error("Collector failed: %s", type(error).__name__)
                    agent_status = "degraded"
                    events = []
                else:
                    delivery_failed = False
                    for event in events:
                        try:
                            api.telemetry(event.level, event.source, event.message)
                        except AgentAPIError as error:
                            logger.warning("Telemetry delivery failed for source %s: %s", event.source, error)
                            delivery_failed = True
                    agent_status = "degraded" if delivery_failed else "healthy"
                next_telemetry = now + settings.telemetry_interval

            if now >= next_action_poll:
                try:
                    poll_action(api, executor)
                except AgentAPIError as error:
                    # A 409 here means the heartbeat has not been accepted yet.
                    logger.debug("Action claim unavailable: %s", error)
                except Exception as error:
                    logger.error("Action processing failed: %s", type(error).__name__)
                next_action_poll = now + settings.action_poll_interval
            time.sleep(0.25)
    finally:
        collector.close()
        if executor:
            executor.close()
        api.close()
        logger.info("SentinelX agent stopped")


if __name__ == "__main__":
    run()

