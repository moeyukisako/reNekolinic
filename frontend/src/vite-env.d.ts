/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
  readonly VITE_APP_BACKGROUND_IMAGE?: string;
  readonly VITE_APP_BACKGROUND_BLUR?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
