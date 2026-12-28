<script setup lang="ts">
import { ref, onMounted } from "vue";
import {
  LayoutDashboard,
  Files,
  Settings2,
  ShieldCheck,
  Terminal,
  BookOpen,
} from "lucide-vue-next";
import { settings } from "./api/client";
const online = ref(false);
const links = [
  ["/", LayoutDashboard, "项目概览"],
  ["/reports", Files, "报告中心"],
  ["/settings", Settings2, "环境配置"],
] as const;
/** 从真实配置接口确认服务可达。 */
async function connect() {
  try {
    await settings();
    online.value = true;
  } catch {
    online.value = false;
  }
}
onMounted(connect);
</script>
<template>
  <aside>
    <div class="brand">
      <ShieldCheck :size="34" />
      <div>澄明 <small>SECURITY LAB</small></div>
    </div>
    <nav>
      <RouterLink
        v-for="[path, icon, text] in links"
        :key="path"
        :to="path"
        :class="{
          chosen:
            path === '/'
              ? $route.path === '/' || $route.path.startsWith('/runs')
              : $route.path.startsWith(path),
        }"
      >
        <component :is="icon" :size="18" />{{ text }}</RouterLink
      >
    </nav>
    <footer>
      <a href="/docs" target="_blank"><BookOpen :size="16" /> API 文档</a
      ><span>v0.3 · 本地工作区</span>
    </footer>
  </aside>
  <main>
    <header>
      <span><Terminal :size="17" /> 工程安全评估平台</span>
      <span :class="online ? 'green' : 'amber'"
        >●　{{ online ? "接口已连接" : "接口未连接" }}</span
      >
    </header>
    <div class="page"><RouterView :key="$route.path" /></div>
  </main>
</template>
