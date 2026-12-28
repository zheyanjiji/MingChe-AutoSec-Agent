import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

// 开发期通过同源代理访问本机 API，生产构建由 FastAPI 托管。
export default defineConfig({
  plugins: [vue()],
  server: { host: "127.0.0.1", proxy: { "/api": "http://127.0.0.1:8000" } },
});
