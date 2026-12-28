import Projects from "./views/Projects.vue";
import { createApp } from "vue";
import { createRouter, createWebHashHistory } from "vue-router";
import App from "./App.vue";
import Dashboard from "./views/Dashboard.vue";
import Workbench from "./views/Workbench.vue";
import Settings from "./views/Settings.vue";
import "./style.css";

// 哈希路由使工作台链接在本机静态部署时也能直接刷新。
const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: "/projects", component: Projects },
    { path: "/", component: Dashboard },
    { path: "/reports", component: Dashboard, props: { reports: true } },
    { path: "/runs/:id", component: Workbench },
    { path: "/reports/:id", component: Workbench, props: { report: true } },
    { path: "/settings", component: Settings },
    { path: "/:pathMatch(.*)*", redirect: "/" },
  ],
});
createApp(App).use(router).mount("#app");
