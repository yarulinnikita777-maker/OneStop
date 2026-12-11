import { Buffer } from 'buffer';

// TON SDK packages use Node's Buffer API. Telegram Mini Apps run in a browser
// WebView, so expose the browser-compatible buffer implementation before
// importing the app and TON Connect modules.
const runtime = globalThis as typeof globalThis & { Buffer?: typeof Buffer };
if (!runtime.Buffer) runtime.Buffer = Buffer;
