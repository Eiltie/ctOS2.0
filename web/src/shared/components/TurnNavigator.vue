<script setup lang="ts">
/**
 * 消息区右侧的「跳转到某一轮」导航条。
 *
 * 聊到十几轮之后，想回到第 2 轮那句「我要去杭州」只能一路往上滚。
 * 这条竖着的刻度就是为了解决这个：一条代表一轮，点一下直接滚过去。
 *
 * 为什么不依赖具体模块的数据类型：
 *   对话、出行、客服的消息结构各不相同（出行的「一轮」= 提问 + 回答，
 *   对话的「一轮」= 只有提问那一条）。所以这里只要三样东西：
 *     uid   用来找回对应的 DOM 和做高亮
 *     text  悬停提示显示的原话
 *   锚点 DOM 上挂 data-anchor="<uid>"，由各页面自己保证挂对地方。
 */
import { ref } from "vue";

export interface NavItem {
  uid: number;
  /** 悬停提示里的原话；太长会截断 */
  text: string;
}

defineProps<{
  items: NavItem[];
}>();

const emit = defineEmits<{
  (e: "jump", uid: number): void;
}>();

/** 点过的那条：加粗显示，方便知道「上次跳到哪」 */
const activeUid = ref<number | null>(null);

function onItemClick(uid: number, event: MouseEvent) {
  event.stopPropagation();
  activeUid.value = uid;
  emit("jump", uid);
}

function hint(item: NavItem, index: number): string {
  const text = (item.text || "").replace(/\s+/g, " ").trim();
  const brief = text.length > 40 ? `${text.slice(0, 40)}…` : text;
  return `第 ${index + 1} 轮 · ${brief || "（这张图）"}`;
}
</script>

<template>
  <div v-if="items.length > 1" class="nav">
    <div class="nav-rail">
      <button
        v-for="(item, index) in items"
        :key="item.uid"
        type="button"
        class="nav-tick"
        :class="{ 'nav-tick--active': item.uid === activeUid }"
        :aria-label="hint(item, index)"
        :title="hint(item, index)"
        @click="onItemClick(item.uid, $event)"
      >
        <span class="nav-tick-line" />
        <!-- 窄屏上刻度太细分不清，直接标序号 -->
        <span class="nav-index">{{ index + 1 }}</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
/*
 * 独立的一列，不跟消息一起滚。
 *
 * 之前的问题是把它 absolute 定位在滚动容器（.chat-feed 之类）里面，
 * 容器的 top:0/bottom:0 指的是「内容区」而不是「可见区」，
 * 内容一往下滚，它就被带出屏幕了。
 *
 * 现在它是滚动容器的**兄弟节点**，参与父级 flex 布局：
 * 固定在右侧，占一列固定宽度，高度跟着页面走，和内容滚不滚无关。
 */
.nav {
  position: relative;
  flex-shrink: 0;
  width: 44px;
  display: flex;
  align-items: center;
  justify-content: center;
  /* 和输入区的留白对齐，别让刻度顶到最上面 */
  padding-bottom: var(--s-6);
  z-index: 4;
}

.nav-rail {
  display: flex;
  flex-direction: column;
  gap: 6px;
  align-items: center;
  padding: 10px 0;
  max-height: 70%;
  overflow-y: auto;
  /* 这一列很窄，出现滚动条会挤掉刻度 */
  scrollbar-width: none;
}

.nav-rail::-webkit-scrollbar {
  display: none;
}

/*
 * 一条刻度。
 * 高度 10px、可见线 14x4，圆角 2px —— 短横线堆叠，不是圆点。
 * 外层 padding 把可点区域撑到整行，比看得见的线宽得多。
 */
.nav-tick {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 10px;
  background: transparent;
  cursor: pointer;
}

.nav-tick-line {
  display: block;
  width: 14px;
  height: 4px;
  border-radius: 2px;
  background: var(--c-line-strong);
  transition:
    background var(--t-fast) var(--ease-soft),
    width var(--t-fast) var(--ease-soft);
}

.nav-tick:hover .nav-tick-line {
  width: 20px;
  background: var(--c-text-3);
}

.nav-tick--active .nav-tick-line {
  width: 20px;
  background: var(--c-brand);
}

/* 序号：桌面端隐藏（用 title 悬停提示），窄屏才显示 */
.nav-index {
  display: none;
}

/*
 * 宽屏：导航条改成浮在内容右侧的覆盖层。
 *
 * 为什么不在布局里单独占一列：
 *   它占着右边 44px 时，消息区的滚动条只能停在这一列左边，
 *   看起来像「滚动条没贴到窗口最右边」。
 *   浮起来之后消息区铺满整个宽度，滚动条就回到最右边了；
 *   导航条自己往左让 12px，正好落在滚动条左侧。
 *
 * 为什么用容器查询而不是窗口宽度：
 *   内容区还要减去左侧栏的宽度，窗口 1400px 时内容区可能只剩 1100px。
 *   按内容区自己的宽度判断，才不会在窄内容区里让导航条压到文字。
 *
 * 1180 这个阈值是按「内容列最宽 1050px + 两侧留白 + 12px 视觉右移」算的：
 *   低于它时导航条继续占一列，避免压到消息和输入框的发送按钮。
 */
@container conversation (min-width: 1180px) {
  .nav {
    position: absolute;
    top: 0;
    right: 12px;
    bottom: 0;
    width: 44px;
  }
}

/* ---------- 窄屏 ----------
   没有 hover，刻度太细也认不出是第几轮，换成序号。 */
@media (max-width: 768px) {
  .nav {
    width: 28px;
  }

  .nav-rail {
    gap: 2px;
  }

  .nav-tick {
    height: 18px;
  }

  .nav-tick-line {
    display: none;
  }

  .nav-index {
    display: block;
    min-width: 16px;
    padding: 1px 3px;
    border-radius: var(--r-sm);
    font-size: 10px;
    line-height: 1.3;
    text-align: center;
    color: var(--c-text-3);
    background: var(--c-bg);
  }

  .nav-tick--active .nav-index {
    color: var(--c-text-inverse);
    background: var(--c-brand);
  }
}
</style>
