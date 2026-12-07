<script setup lang="ts">
/**
 * 顶栏：品牌 + 模块 + 右侧（账号、客服）。
 *
 * 顶栏只放「模块」，不放玩法。
 * 玩法在对话页内部那条玩法条上 —— 玩法再多也不会挤爆顶栏。
 *
 * 客服为什么在右侧而不是模块 tab：
 *   它没有自己的页面，是一个随时能开的浮层（见 CustomerPanel.vue）。
 *   放在 tab 里会让人以为要切换页面；放右侧更适合「随手打开」的东西。
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { CUSTOMER_ICON, MODULES, moduleOfRoute } from '@/shared/lib/navigation'
import { authStore } from '@/shared/auth/authStore'
import AccountMenu from '@/shared/auth/AccountMenu.vue'
import AuthDialog from '@/shared/auth/AuthDialog.vue'
import FeedbackDialog from '@/shared/components/FeedbackDialog.vue'
import { drawer } from '@/shared/lib/drawer'
import { sidebar } from '@/shared/lib/sidebar'
import { customerPanel } from '@/shared/lib/customerPanel'

const route = useRoute()
const router = useRouter()

const currentModule = computed(() => moduleOfRoute(route.name))

/** 只有带左侧列表的模块才显示收起按钮（客服没有侧栏） */
const hasSidebar = computed(() => currentModule.value.hasSidebar)

/** 桌面端是否已收起侧栏 */
const collapsed = computed(() => sidebar.collapsed.value)

/** 当前视口是不是手机尺寸（按钮的文案和点击行为要跟着变） */
const isMobile = ref(drawer.isMobile())

function onResize() {
  isMobile.value = drawer.isMobile()
}

onMounted(() => window.addEventListener('resize', onResize))
onBeforeUnmount(() => window.removeEventListener('resize', onResize))

/** 按钮文案：手机端永远说「打开侧栏」，桌面端才是收起/展开 */
const sidebarAction = computed(() => {
  if (isMobile.value) return '打开侧栏'
  return collapsed.value ? '展开侧栏' : '收起侧栏'
})

/** 登录/注册弹层、反馈弹层 */
const authOpen = ref(false)
const feedbackOpen = ref(false)

/**
 * 顶栏左侧的侧栏按钮：
 *   手机端 → 打开抽屉
 *   桌面端 → 收起 / 展开常驻侧栏
 */
function toggleSidebar() {
  if (isMobile.value) {
    drawer.toggle()
    return
  }
  sidebar.toggle()
}

function go(path: string) {
  void router.push(path)
}
</script>

<template>
  <header class="topbar">
    <!--
      侧栏按钮。
      手机端：打开侧栏抽屉（汉堡图标）。
      桌面端：收起 / 展开常驻侧栏（面板图标，箭头跟着状态转）。
    -->
    <button
      v-if="hasSidebar"
      type="button"
      class="drawer-btn"
      :aria-label="sidebarAction"
      :title="sidebarAction"
      @click="toggleSidebar"
    >
      <!-- 手机端：汉堡 -->
      <svg
        class="icon-drawer"
        width="19"
        height="19"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        aria-hidden="true"
      >
        <path d="M4 7h16M4 12h16M4 17h16" />
      </svg>

      <!-- 桌面端：面板 + 收起/展开方向 -->
      <svg
        class="icon-collapse"
        width="19"
        height="19"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="1.9"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true"
      >
        <rect x="3" y="4" width="18" height="16" rx="2" />
        <path d="M9 4v16" />
        <path :d="collapsed ? 'M14 9l3 3-3 3' : 'M17 9l-3 3 3 3'" />
      </svg>
    </button>

    <div class="brand">
      <span class="brand-mark">ct</span>
      <span class="brand-name">ctOS 2.0</span>
    </div>

    <nav class="tabs">
      <button
        v-for="mod in MODULES"
        :key="mod.path"
        class="tab"
        :class="{ 'tab--active': mod.path === currentModule.path }"
        type="button"
        @click="go(mod.path)"
      >
        <svg
          class="tab-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.9"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path :d="String(mod.icon)" />
        </svg>
        <span>{{ mod.label }}</span>
      </button>
    </nav>

    <div class="topbar-right">
      <!-- 客服：随时能开的浮层，不是页面切换 -->
      <button
        type="button"
        class="customer-btn"
        :class="{ 'customer-btn--active': customerPanel.open.value }"
        title="智能客服"
        aria-label="智能客服"
        @click="customerPanel.toggle()"
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.9"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path :d="CUSTOMER_ICON" />
        </svg>
        <span class="customer-btn-text">客服</span>
      </button>

      <!-- 账号：访客显示「访客」，点开能登录/注册/反馈 -->
      <AccountMenu
        v-if="!authStore.state.booting"
        @open-auth="authOpen = true"
        @open-feedback="feedbackOpen = true"
      />
      <span v-else class="who">连接中…</span>

      <slot name="right" />
    </div>

    <!-- 登录 / 注册弹层 -->
    <AuthDialog :open="authOpen" @close="authOpen = false" />

    <!-- 意见反馈 -->
    <FeedbackDialog :open="feedbackOpen" @close="feedbackOpen = false" />
  </header>
</template>

<style scoped>
.topbar {
  height: var(--h-topbar);
  display: flex;
  align-items: center;
  gap: var(--s-6);
  padding: 0 var(--s-6);
  background: var(--c-bg);
  border-bottom: 1px solid var(--c-line);
  flex-shrink: 0;
}

/* ---------- 品牌 ---------- */
.brand {
  display: flex;
  align-items: center;
  gap: var(--s-2);
}

.brand-mark {
  width: 30px;
  height: 30px;
  border-radius: var(--r-md);
  background: linear-gradient(140deg, #4a5058, var(--c-text));
  color: #fff;
  display: grid;
  place-items: center;
  font-size: var(--f-sm);
  font-weight: 700;
}

.brand-name {
  font-size: var(--f-lg);
  font-weight: 700;
  color: var(--c-coffee);
  letter-spacing: 0.2px;
}

/* ---------- 模块标签 ---------- */
.tabs {
  display: flex;
  gap: 2px;
  align-self: stretch;
}

.tab {
  position: relative;
  display: flex;
  align-items: center;
  gap: var(--s-2);
  padding: 0 var(--s-4);
  margin: 12px 2px;
  border-radius: var(--r-md);
  font-size: var(--f-base);
  color: var(--c-text-2);
  transition:
    color var(--t-fast) var(--ease-soft),
    background var(--t-fast) var(--ease-soft);
}

.tab:hover {
  color: var(--c-text);
  background: var(--c-bg-soft);
}

.tab--active {
  color: var(--c-coffee);
  font-weight: 600;
}

/* 选中时的下划线：压在顶栏底边线上 */
.tab--active::after {
  content: '';
  position: absolute;
  left: var(--s-4);
  right: var(--s-4);
  bottom: -1px;
  height: 2px;
  background: var(--c-brand);
  border-radius: 2px 2px 0 0;
}

.tab-icon {
  width: 16px;
  height: 16px;
  opacity: 0.75;
}

.tab--active .tab-icon {
  opacity: 1;
  color: var(--c-brand);
}

.topbar-right {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: var(--s-2);
}

.who {
  font-size: var(--f-sm);
  color: var(--c-text-2);
  max-width: 120px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* ---------- 客服按钮（右侧，不是 tab） ---------- */
.customer-btn {
  display: flex;
  align-items: center;
  gap: var(--s-2);
  height: 34px;
  padding: 0 var(--s-3);
  border-radius: var(--r-md);
  color: var(--c-text-2);
  font-size: var(--f-base);
  transition:
    color var(--t-fast) var(--ease-soft),
    background var(--t-fast) var(--ease-soft);
}

.customer-btn:hover {
  color: var(--c-text);
  background: var(--c-bg-soft);
}

/* 浮层开着时按钮保持「按下」的样子，告诉用户再点一下就关 */
.customer-btn--active {
  color: var(--c-coffee);
  background: var(--c-bg-hover);
}

.customer-btn svg {
  width: 17px;
  height: 17px;
  opacity: 0.8;
}

.customer-btn--active svg {
  opacity: 1;
}

.avatar {
  width: 30px;
  height: 30px;
  border-radius: 50%;
  background: var(--c-coffee-soft);
  color: var(--c-text-2);
  display: grid;
  place-items: center;
  font-size: var(--f-sm);
  font-weight: 600;
}

/* ============================================================================
   移动端（≤ 768px）
   ============================================================================ */

/* 侧栏按钮：桌面端用来收起/展开侧栏，手机端打开抽屉 */
.drawer-btn {
  display: grid;
  width: 34px;
  height: 34px;
  border-radius: var(--r-md);
  color: var(--c-text-2);
  place-items: center;
  flex-shrink: 0;
}

.drawer-btn:hover {
  background: var(--c-bg-soft);
}

/* 桌面端显示面板图标；手机端换成汉堡（见下方 @media） */
.icon-drawer {
  display: none;
}

.icon-collapse {
  display: block;
}

@media (max-width: 768px) {
  .topbar {
    gap: var(--s-2);
    padding: 0 var(--m-pad);
    height: var(--m-head);
  }

  .drawer-btn {
    display: grid;
  }

  /* 手机上侧栏是抽屉，按钮图标换回汉堡 */
  .icon-drawer {
    display: block;
  }

  .icon-collapse {
    display: none;
  }

  /* 手机上品牌只留图标，省地方 */
  .brand-name {
    display: none;
  }

  .brand-mark {
    width: 28px;
    height: 28px;
    font-size: var(--f-xs);
  }

  /* 标签页：缩小、禁止换行。
     关键：white-space: nowrap —— 不然「对话」两个字会被拆成两行竖排 */
  .tabs {
    gap: 0;
    margin-left: auto;
    min-width: 0;
  }

  .tab {
    padding: 0 var(--s-2);
    margin: 0;
    gap: 0;
    font-size: var(--f-sm);
    white-space: nowrap;
    min-height: 34px;
  }

  /* 手机上标签只留文字，图标省掉 */
  .tab-icon {
    display: none;
  }

  .topbar-right {
    gap: 0;
    flex-shrink: 0;
  }

  /* 手机上客服按钮只留图标（和顶栏标签同一个逻辑） */
  .customer-btn-text {
    display: none;
  }

  .customer-btn {
    gap: 0;
    padding: 0 var(--s-2);
  }

  /* 账号名占地方，手机上只留头像（点开菜单里能看到全名） */
  .topbar-right :deep(.who) {
    display: none;
  }
}</style>



