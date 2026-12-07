/**
 * 路由表。
 *
 * 分两层：
 *   第一层  AppShell         —— 外框：顶栏 + 左侧列表 + 内容区
 *   第二层  各模块的页面      —— 只负责自己那块内容
 *
 * 这样布局只写一次，以后加模块只要在第一层下面挂一个新的页面。
 *
 * 模块与玩法：
 *   /chat           对话 · 闲聊（默认）
 *   /chat/roles     对话 · 角色扮演
 *   /trip           出行（没有玩法概念，整个模块就是一件事）
 *
 * 客服没有路由：它是壳层上的浮层（右下角按钮随时能开），
 * 旧的 /customer 会跳到 /chat?mode=customer，AppShell 看到这个参数就自动展开浮层。
 *
 * 为什么角色扮演是 /chat/roles 而不是 /roleplay：
 *   它不是一个独立模块，是对话下面的一个玩法。路由结构跟着这个从属关系走，
 *   以后加新玩法就是 /chat/xxx，不会和顶层模块混在一起。
 */
import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  /**
   * 基路径是 `/`，不是 `/static/`。
   *
   * 这两件事容易混：
   *   Vite 的 base（/static/）只决定**静态资源**从哪取
   *   — 那是由产物 index.html 里的 script 标签决定的
   *   浏览器的地址栏起始位置是 `/`，因为用户访问的是 http://站点/
   *   （后端 api/routes/system.py 的 index() 把 / 指向了产物里的 index.html）
   *
   * 所以页面内的路由是 /chat、/trip，不是 /static/chat。
   */
  history: createWebHistory('/'),

  routes: [
    {
      path: '/',
      component: () => import('@/AppShell.vue'),
      children: [
        { path: '', redirect: '/chat' },

        // ---------- 对话 ----------
        {
          path: 'chat',
          name: 'chat',
          component: () => import('@/features/chat/ChatView.vue'),
        },
        {
          path: 'chat/roles',
          name: 'chat-roles',
          component: () => import('@/features/chat/roleplay/RolePickerView.vue'),
        },

        // ---------- 出行 ----------
        {
          path: 'trip',
          name: 'trip',
          component: () => import('@/features/trip/TripView.vue'),
        },

        // ---------- 客服 ----------
        /*
         * 没有页面了，旧的 /customer 留一个跳转：落到对话页，并让客服浮层自动打开
         * （AppShell 看到 mode=customer 就把浮层展开）。
         *
         * 为什么用「window.location 整页跳转」而不是 router 的 redirect：
         *   实测这个版本的 vue-router 在「首次加载页面」这条导航上，
         *   redirect 的 query 会被弄丢 —— 直接打开 /customer 落在 /chat 却不带参数，
         *   浮层就不出来；站内用 push 跳反而正常。
         *   这是两条不同的代码路径，写起来都很别扭。
         *   干脆走整页跳转：服务器把 /chat 返回出来，路由从零开始算，
         *   和「用户手输 /chat?mode=customer」完全一样，行为没有第二种可能。
         *
         * 为什么带上原 query：
         *   地址上如果有别的参数（别人分享的链接），跳过去不应该被抹掉。
         *
         * 代价是整页刷新一次。这个地址只给旧书签用，日常入口是右下角按钮，
         * 所以这点代价可以接受。
         */
        {
          path: 'customer',
          redirect: (to) => {
            const query = { ...to.query, mode: 'customer' }
            const qs = new URLSearchParams(
              Object.entries(query).map(([key, value]) => [key, String(value)]),
            ).toString()

            if (typeof window !== 'undefined') {
              window.location.replace(`/chat?${qs}`)
            }

            // 整页跳转期间先停在对话页，避免闪一下空白
            return { path: '/chat', query }
          },
        },
      ],
    },

    // 未知路径回对话
    { path: '/:pathMatch(.*)*', redirect: '/chat' },
  ],
})

export default router
