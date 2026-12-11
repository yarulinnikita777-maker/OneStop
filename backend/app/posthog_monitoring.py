"""Best-effort PostHog exception reporting without blocking auction requests."""
import os
import traceback
import uuid

import httpx


async def capture_exception(exc: BaseException, *, path: str = "", method: str = "") -> None:
    """Send a sanitized exception event to PostHog; monitoring must never break the API."""
    token = os.getenv("POSTHOG_PROJECT_TOKEN", "").strip()
    host = os.getenv("POSTHOG_HOST", "").strip().rstrip("/")
    if not token or not host:
        if os.getenv("ENVIRONMENT", "production").lower() != "production":
            print("POSTHOG_PROJECT_TOKEN and POSTHOG_HOST are required to capture API errors")
        return

    frames = []
    for frame in traceback.extract_tb(exc.__traceback__)[-20:]:
        frames.append({
            "filename": frame.filename[-240:],
            "lineno": frame.lineno,
            "function": frame.name[:120],
        })

    payload = {
        "api_key": token,
        "event": "$exception",
        "distinct_id": str(uuid.uuid4()),
        "properties": {
            "$exception_list": [{
                "type": type(exc).__name__[:120],
                "value": "Unhandled API exception",
                "mechanism": {"type": "generic", "handled": False},
                "stacktrace": {"type": "raw", "frames": frames},
            }],
            "$exception_handled": False,
            "$lib": "onestop-fastapi",
            "$lib_version": "1",
            "app_component": "api",
            "http_method": method[:12],
            "http_route": path[:240],
            "app_release": os.getenv("RAILWAY_GIT_COMMIT_SHA", "unknown")[:64],
        },
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(1.0, connect=0.5)) as client:
            await client.post(f"{host}/capture/", json=payload)
    except Exception as capture_error:
        # Do not include request data, exception text, or credentials in local logs.
        print(f"PostHog exception capture failed: {type(capture_error).__name__}")
