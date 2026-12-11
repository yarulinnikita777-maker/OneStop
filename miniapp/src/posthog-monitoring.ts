type PostHogException = Error | unknown;

function getDistinctId(): string {
  try {
    const key = 'onestop_posthog_distinct_id';
    const existing = window.sessionStorage.getItem(key);
    if (existing) return existing;
    const id = typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID()
      : `session-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    window.sessionStorage.setItem(key, id);
    return id;
  } catch {
    return `ephemeral-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  }
}

export function captureClientException(error: PostHogException, source = 'client'): void {
  const token = import.meta.env.VITE_POSTHOG_PROJECT_TOKEN?.trim();
  const host = import.meta.env.VITE_POSTHOG_HOST?.trim().replace(/\/$/, '');
  if (!token || !host) {
    if (import.meta.env.DEV) console.warn('VITE_POSTHOG_PROJECT_TOKEN and VITE_POSTHOG_HOST are required for error monitoring');
    return;
  }

  const normalized = error instanceof Error ? error : new Error(String(error));
  const frames = (normalized.stack || '').split('\n').slice(1, 21).map((line) => ({
    filename: line.trim().slice(0, 240),
    lineno: 0,
    function: 'javascript',
  }));
  const payload = {
    api_key: token,
    event: '$exception',
    distinct_id: getDistinctId(),
    properties: {
      $exception_list: [{
        type: normalized.name || 'Error',
        value: 'OneStop Mini App client exception',
        mechanism: { type: 'generic', handled: true },
        stacktrace: { type: 'raw', frames },
      }],
      $exception_handled: true,
      $lib: 'onestop-miniapp',
      $lib_version: '1',
      app_component: 'miniapp',
      error_source: source.slice(0, 80),
      app_release: import.meta.env.VITE_APP_RELEASE || 'unknown',
    },
  };

  void fetch(`${host}/capture/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    keepalive: true,
  }).catch(() => {
    // Telemetry failures must never affect the auction experience.
  });
}
