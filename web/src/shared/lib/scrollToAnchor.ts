/**
 * 消息区里「跳到某一轮」的滚动。
 *
 * 为什么单独抽出来：
 *   对话、出行、客服三个页面都要用同一套逻辑，写在各自组件里会三份漂移。
 *
 * 为什么不用 scrollIntoView：
 *   消息区自己就是一个滚动容器，scrollIntoView 会连带滚动外层页面，
 *   在 Safari 上尤其不稳。这里只算相对偏移，只动消息区自己。
 *
 * TOP_PAD 为什么是 16：
 *   滚过去之后第一眼要看的是「我问了什么」，贴着顶边会压得太紧。
 */

const TOP_PAD = 16

export function scrollToAnchor(
  container: HTMLElement | null,
  uid: number,
  behavior: ScrollBehavior = 'smooth',
): boolean {
  if (!container) return false

  const target = container.querySelector<HTMLElement>(`[data-anchor="${uid}"]`)
  if (!target) return false

  // 相对滚动容器的偏移，不受外层页面滚动位置影响
  const top =
    target.getBoundingClientRect().top -
    container.getBoundingClientRect().top +
    container.scrollTop

  container.scrollTo({ top: Math.max(top - TOP_PAD, 0), behavior })
  return true
}
