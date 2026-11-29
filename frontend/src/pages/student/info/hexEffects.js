/**
 * 海克斯视觉与文案配置。
 *
 * 这里只放纯数据与工具函数，不含定时器逻辑（定时器在 HexEffects.jsx）。
 * 卡片本身的名称与文案由服务端下发，前端不重复维护一份卡池。
 */

export const RARITY_META = {
  prismatic: {
    label: '彩色',
    text: '#53388d',
    bg: '#f5eafa',
    border: '#b598f9',
    glow: 'rgba(169,126,255,0.45)',
  },
  gold: {
    label: '金色',
    text: '#854f0b',
    bg: '#faedda',
    border: '#ef9f27',
    glow: 'rgba(239,159,39,0.45)',
  },
  purple: {
    label: '紫色',
    text: '#3c3489',
    bg: '#eeedfe',
    border: '#7f77dd',
    glow: 'rgba(127,119,221,0.42)',
  },
  gray: {
    label: '灰色',
    text: '#444441',
    bg: '#f1efe8',
    border: '#b4b2a9',
    glow: 'rgba(136,135,128,0.32)',
  },
}

export function rarityMeta(rarity) {
  return RARITY_META[rarity] || RARITY_META.gray
}

// ── 视觉主题 ────────────────────────────────────────────────────────────────

export const NIGHT_THEME = {
  page: '#151a21',
  card: '#1f2630',
  text: '#e7eaee',
  muted: '#9aa3ad',
  accent: '#4fb0a5',
}

export const NEON_THEMES = [
  { page: '#101b2d', card: '#16263d', text: '#e8f3ff', muted: '#8fb2d9', accent: '#39d0ff' },
  { page: '#1d1026', card: '#2a1836', text: '#f4e9ff', muted: '#b79ed1', accent: '#c77dff' },
  { page: '#0f2318', card: '#173426', text: '#e6fff2', muted: '#8fc9a9', accent: '#3ee08f' },
  { page: '#2a1010', card: '#3a1a1a', text: '#ffecec', muted: '#d9a3a3', accent: '#ff7a7a' },
]

export const FONT_POOL = [
  '"KaiTi", "STKaiti", "楷体", serif',
  '"SimSun", "Songti SC", "宋体", serif',
  '"SimHei", "Heiti SC", "黑体", sans-serif',
  '"FangSong", "STFangsong", "仿宋", serif',
]

// ── 文案 ────────────────────────────────────────────────────────────────────

export const SOUP_LINES = [
  '你已经比上一题更接近正确答案了。',
  '错的题不是没学会，是还没学会。',
  '别急，机房的风扇也在陪你转。',
  '这道题看起来难，其实只是字多。',
  '稳住，你比这道题更熟悉你自己。',
  '答题如写代码，先跑通再优化。',
  '再想想，排除法也是能力。',
  '别慌，隔壁同学也在猜。',
  '这题不会也没关系，后面还有更不会的。',
  '深呼吸，然后继续。',
]

// 繁简对照：用二元组列表避免重复键告警，重复项以后出现者为准，不影响结果。
const TRADITIONAL_PAIRS = [
  '网網', '络絡', '电電', '脑腦', '软軟', '数數', '据據', '库庫', '编編', '语語',
  '变變', '类類', '对對', '调調', '参參', '环環', '条條', '断斷', '输輸', '逻邏',
  '辑輯', '运運', '较較', '赋賦', '义義', '声聲', '认認', '异異', '获獲', '抛拋',
  '创創', '删刪', '询詢', '递遞', '归歸', '栈棧', '队隊', '树樹', '图圖', '节節',
  '点點', '线線', '层層', '协協', '议議', '传傳', '控控', '换換', '务務', '户戶',
  '码碼', '权權', '储儲', '备備', '复復', '统統', '应應', '读讀', '写寫', '开開',
  '关關', '启啟', '动動', '优優', '问問', '题題', '选選', '项項', '确確', '错錯',
  '误誤', '说說', '属屬', '于於', '为為', '么麼', '样樣', '实實', '现現', '结結',
  '构構', '继繼', '装裝', '态態', '载載', '静静', '块塊', '导導', '赖賴', '境境',
  '级級', '资資', '内內', '盘盤', '视視', '频頻', '压壓', '缩縮', '载載', '录錄',
  '处處', '理理', '单單', '双雙', '个個', '们們', '时時', '间間', '长長', '总總',
  '计計', '统統', '量量', '质質', '标標', '准準', '规規', '则則', '范範', '围圍',
]

const TRADITIONAL_MAP = Object.fromEntries(
  TRADITIONAL_PAIRS.map(pair => [pair[0], pair[1]]),
)

/** 只替换字符，不改结构；用于"鬼画符"卡。 */
export function toTraditional(text) {
  if (!text) return text
  let out = ''
  for (const char of text) {
    out += TRADITIONAL_MAP[char] || char
  }
  return out
}

/** 每题随机决定是否变繁体，保证同一场里约一半题目被影响。 */
export function pickTraditionalItems(questions) {
  const result = {}
  questions.forEach((item, index) => {
    result[item.item_id] = index % 2 === 1
  })
  return result
}

/** "漂移"：把一个题的选项顺序打乱，保留原有文本与选项字母的对应关系。 */
export function shuffleOptions(options, seed = Math.random) {
  const entries = Object.entries(options || {})
  for (let i = entries.length - 1; i > 0; i -= 1) {
    const j = Math.floor(seed() * (i + 1))
    ;[entries[i], entries[j]] = [entries[j], entries[i]]
  }
  return entries.map(([letter, text]) => ({ letter, text }))
}

const OPERATORS = ['+', '-', '×']

/** "反向欧气"：生成 n 道 100 以内算术题。 */
export function makeArithmeticQuestions(count = 5) {
  return Array.from({ length: count }, () => {
    const op = OPERATORS[Math.floor(Math.random() * OPERATORS.length)]
    if (op === '×') {
      const a = Math.floor(Math.random() * 9) + 2
      const b = Math.floor(Math.random() * 9) + 2
      return { text: `${a} × ${b}`, answer: a * b }
    }
    if (op === '-') {
      const a = Math.floor(Math.random() * 60) + 40
      const b = Math.floor(Math.random() * 40) + 1
      return { text: `${a} - ${b}`, answer: a - b }
    }
    const a = Math.floor(Math.random() * 60) + 20
    const b = 100 - a
    return { text: `${a} + ${b}`, answer: a + b }
  })
}
