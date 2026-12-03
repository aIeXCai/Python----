import sherpaArt from '../assets/achievements/baisheng-sherpa.webp'

/**
 * 永久成就「白省夏尔巴」的常量与判定。
 * 按本站惯例（见 titleIcons.js）把非组件导出放在独立文件，
 * 组件文件只导出组件，热更新才不会整页刷新。
 */
export const SHERPA_KEY = 'baisheng_sherpa'
export const SHERPA_NAME = '白省夏尔巴'
export const SHERPA_CONDITION = '在打字登山中登顶全部 14 座 8000 米雪山'
export const SHERPA_ART = sherpaArt

export function hasAchievement(achievements, key = SHERPA_KEY) {
  return Array.isArray(achievements) && achievements.some(item => item?.key === key)
}
