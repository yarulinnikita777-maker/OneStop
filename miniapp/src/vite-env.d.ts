/// <reference types="vite/client" />
interface ImportMetaEnv {
  readonly VITE_API_URL: string;
  readonly VITE_TON_MANIFEST_URL: string;
  readonly VITE_POSTHOG_PROJECT_TOKEN?: string;
  readonly VITE_POSTHOG_HOST?: string;
  readonly VITE_APP_RELEASE?: string;
}
interface ImportMeta { readonly env: ImportMetaEnv }
