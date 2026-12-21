import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

function healthEndpointPlugin(): Plugin {
  return {
    name: "avilasuite-condo-panel-health",
    configureServer(server) {
      server.middlewares.use("/health", (req, res, next) => {
        if (req.method !== "GET" && req.method !== "HEAD") {
          next();
          return;
        }
        res.statusCode = 200;
        res.setHeader("Content-Type", "text/plain; charset=utf-8");
        res.end("ok\n");
      });
    }
  };
}

export default defineConfig({
  plugins: [react(), healthEndpointPlugin()],
  server: {
    host: "0.0.0.0",
    port: 3003,
    strictPort: true,
    watch: {
      usePolling: process.env.CHOKIDAR_USEPOLLING === "true"
    }
  }
});
