"""Run the LangGraph workflow with synthetic evidence and a real Gemini key."""

from datetime import datetime, timezone
from uuid import uuid4

from google.genai.errors import APIError
from google.genai._interactions_errors import APIConnectionError, APITimeoutError, APIError as InteractionsAPIError

from app.ai.engine import analyze_incident
from app.schemas.incident import Incident
from app.schemas.telemetry import TelemetryEvent


def main() -> None:
    application_id, agent_id, incident_id = uuid4(), uuid4(), uuid4()
    timestamp = datetime.now(timezone.utc)
    evidence = [
        TelemetryEvent(
            event_id=uuid4(),
            application_id=application_id,
            agent_id=agent_id,
            timestamp=timestamp,
            level="ERROR",
            source="auth",
            message=message,
        )
        for message in (
            "Authentication service timed out after 5 seconds",
            "Authentication health check failed: HTTP 503",
            "Identity verification unavailable; private requests denied",
        )
    ]
    incident = Incident(
        incident_id=incident_id,
        application_id=application_id,
        agent_id=agent_id,
        scenario="authentication_failure",
        status="detected",
        detected_at=timestamp,
        risk="critical",
        evidence_event_ids=[event.event_id for event in evidence],
    )

    try:
        result = analyze_incident(incident, evidence)
    except APITimeoutError:
        raise SystemExit("Gemini timed out. Try again when the model is responsive.") from None
    except APIConnectionError:
        raise SystemExit("Could not connect to the Gemini API. Check your internet connection.") from None
    except (APIError, InteractionsAPIError) as error:
        code = getattr(error, "status_code", getattr(error, "code", "unknown"))
        raise SystemExit(f"Gemini request failed (HTTP {code}). Check the configured API key and model.") from None
    except ValueError as error:
        if str(error) == "GEMINI_API_KEY is required.":
            raise SystemExit("Set GEMINI_API_KEY in backend/.env first.") from None
        raise SystemExit("Gemini analysis failed the structured output or policy candidate validation.") from None

    print(result.model_dump_json(indent=2))
    print("Gemini LangGraph analysis: PASS")


if __name__ == "__main__":
    main()
