"""Verify that the database rules recognize the local agent's health-check logs."""

from app.database import supabase


def main() -> None:
    scenarios = {
        "auth": "authentication_failure",
        "database": "database_failure",
        "external_api": "external_api_failure",
    }
    for source, expected in scenarios.items():
        messages = (
            f"Health check {source} returned HTTP 503; latency 20ms",
            f"Health check {source} returned HTTP 500; latency 20ms",
            f"Health check {source} timeout",
            f"Health check {source} unavailable: ConnectError",
        )
        for message in messages:
            actual = supabase.rpc("classify_failure_event", {
                "p_level": "ERROR", "p_source": source, "p_message": message,
            }).execute().data
            if actual != expected:
                raise SystemExit(f"Rule mismatch for {message}: expected {expected}, got {actual}.")
        print(f"{expected} health-check rules: OK")

    healthy = supabase.rpc("classify_failure_event", {
        "p_level": "INFO", "p_source": "database", "p_message": "Health check database passed with HTTP 200; latency 20ms",
    }).execute().data
    invalid_login = supabase.rpc("classify_failure_event", {
        "p_level": "WARNING", "p_source": "auth", "p_message": "Invalid credentials; HTTP 401",
    }).execute().data
    if healthy is not None or invalid_login is not None:
        raise SystemExit("A healthy check or ordinary invalid login incorrectly triggered a failure rule.")

    print("Local agent detection contract: PASS")


if __name__ == "__main__":
    main()
