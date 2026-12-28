<script setup lang="ts">
import { ref, onMounted } from "vue";
import {
  LayoutDashboard,
  Files,
  Folder,
  Settings2,
  ShieldCheck,
  Terminal,
  BookOpen,
} from "lucide-vue-next";
import { settings } from "./api/client";
const online = ref(false);
const links = [
  ["/", LayoutDashboard, "项目概览"],
  ["/projects", Folder, "项目管理"],
  ["/reports", Files, "报告中心"],
  ["/settings", Settings2, "环境配置"],
] as const;
import { account, request, type Account } from "./api/client";
const name = ref(""),
  password = ref(""),
  error = ref(""),
  ready = ref(false);
/** 读取会话或使用账户登录，不持久化密码。 */
async function connect(login = false) {
  try {
    account.value = await request<Account>(
      login ? "/sessions" : "/me",
      login
        ? {
            method: "POST",
            headers: {
              "X-Workbench": "local",
              "Content-Type": "application/json",
            },
            body: JSON.stringify({
              name: name.value,
              password: password.value,
            }),
          }
        : undefined,
    );
    online.value = true;
    error.value = "";
  } catch (e) {
    if (login) error.value = String(e);
  } finally {
    password.value = "";
    ready.value = true;
  }
}
/** 切换用户前销毁当前页面和订阅。 */
async function logout() {
  try {
    await request("/sessions/current", { method: "DELETE" });
  } finally {
    account.value = undefined;
    location.hash = "#/";
  }
}
onMounted(() => connect());
</script>
<template>
  <div class="overlay" v-if="!account && ready">
    <form class="panel dialog" @submit.prevent="connect(true)">
      <h1>澄明 · 登录工作区</h1>
      <p>首次使用请在本机终端运行 scripts/start.ps1 初始化管理员。</p>
      <div class="tools">
        <input
          required
          id="username"
          v-model="name"
          autocomplete="username"
          placeholder="用户名"
        />
        <input
          required
          id="password"
          v-model="password"
          type="password"
          autocomplete="current-password"
          placeholder="登录密码"
        />
        <button id="login" class="primary">登录</button>
      </div>
      <p class="red">{{ error }}</p>
    </form>
  </div>
  <template v-if="account">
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
        ><span>v0.8 · 本地工作区</span>
      </footer>
    </aside>
    <main>
      <header>
        <span><Terminal :size="17" /> 工程安全评估平台</span>
        <button @click="logout">{{ account.name }} · 退出</button
        ><span :class="online ? 'green' : 'amber'"
          >●　{{ online ? "接口已连接" : "接口未连接" }}</span
        >
      </header>
      <div class="page"><RouterView :key="$route.path" /></div>
    </main>
  </template>
</template>
