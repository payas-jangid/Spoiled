import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "");
  const backendTarget = env.VITE_BACKEND_URL || "http://127.0.0.1:8000";

  return {
    plugins: [react()],
    server: {
      host: "0.0.0.0",
      port: 5173,
      proxy: {
        "/api": {
          target: backendTarget,
          changeOrigin: true,
          ws: true,
        },
        "/health": {
          target: backendTarget,
          changeOrigin: true,
        },
        "/ready": {
          target: backendTarget,
          changeOrigin: true,
        },
        "/metrics": {
          target: backendTarget,
          changeOrigin: true,
        },
      },
    },
  };
});
