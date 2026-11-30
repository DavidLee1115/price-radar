import { defineConfig } from "vite";

export default defineConfig({
  base: "./",
  server: {
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8789",
        changeOrigin: true,
        configure(proxy) {
          proxy.on("proxyReq", (request, original) => {
            if (original.headers.origin === "http://" + original.headers.host) {
              request.setHeader("Origin", "http://127.0.0.1:8789");
            }
          });
        },
      },
    },
  },
});
