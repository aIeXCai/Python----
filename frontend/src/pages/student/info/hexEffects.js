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

// 繁简对照：用二元组列表避免重复键告警。
// 2026-12-01 重写：原表只有 80 多对，其中「控控」「静静」「境境」「理理」「量量」是
// 简繁同形的无效项，「这、来、过、给、让、将、经、还、见、没」等高频字全部缺失，
// 导致学生看到的是「互聯網的发展」这种只见两三个字变形的句子，等于没生效。
const TRADITIONAL_PAIRS = [
  // 通用高频
  '与與', '为為', '这這', '个個', '们們', '么麼', '样樣', '谁誰', '时時', '间間',
  '现現', '后後', '里裡', '内內', '边邊', '过過', '来來', '从從', '对對', '于於',
  '给給', '让讓', '将將', '经經', '还還', '说說', '问問', '题題', '选選', '择擇',
  '写寫', '读讀', '听聽', '删刪', '减減', '计計', '数數', '测測', '试試', '验驗',
  '证證', '断斷', '较較', '复復', '制製', '贴貼', '显顯', '隐隱', '设設', '开開',
  // 计算机与信息科技
  '关關', '启啟', '动動', '继繼', '续續', '结結', '败敗', '错錯', '误誤', '网網',
  '络絡', '电電', '脑腦', '软軟', '盘盤', '储儲', '输輸', '备備', '统統', '据據',
  '库庫', '夹夾', '图圖', '页頁', '链鏈', '点點', '击擊', '浏瀏', '览覽', '云雲',
  '声聲', '体體', '键鍵', '标標', '钮鈕', '双雙', '销銷', '术術', '学學', '识識',
  '课課', '练練', '习習', '业業', '绩績', '难難', '简簡', '单單', '杂雜', '际際',
  // 条件、规范与评价
  '应應', '该該', '须須', '当當', '稳穩', '质質', '准準', '规規', '则則', '范範',
  '围圍', '约約', '义義', '响響', '骤驟', '顺順', '宽寬', '浅淺', '细細', '轻輕',
  '旧舊', '坏壞', '无無', '满滿', '积積', '余餘', '负負', '众眾', '处處', '编編',
  '语語', '变變', '类類', '调調', '参參', '环環', '条條', '逻邏', '辑輯', '运運',
  '赋賦', '认認', '异異', '获獲', '抛拋', '创創', '询詢', '递遞', '归歸', '栈棧',
  // 结构与操作
  '队隊', '树樹', '节節', '线線', '层層', '协協', '议議', '传傳', '换換', '务務',
  '户戶', '码碼', '权權', '优優', '项項', '确確', '属屬', '实實', '构構', '装裝',
  '态態', '载載', '静靜', '块塊', '导導', '赖賴', '级級', '资資', '视視', '频頻',
  '压壓', '缩縮', '录錄', '长長', '总總', '见見', '觉覺', '观觀', '记記', '忆憶',
  '没沒', '离離', '头頭', '顶頂', '组組', '并並', '评評', '价價', '员員', '检檢',
  // 教学与日常
  '阅閱', '讲講', '讨討', '论論', '纳納', '绎繹', '维維', '档檔', '颜顏', '绘繪',
  '画畫', '丽麗', '农農', '车車', '马馬', '鸟鳥', '鱼魚', '龙龍', '龟龜', '门門',
  '闻聞', '闪閃', '闭閉', '闯闖', '阳陽', '阴陰', '阶階', '陆陸', '险險', '爱愛',
  '帮幫', '报報', '币幣', '别別', '宾賓', '产產', '场場', '称稱', '础礎', '词詞',
  '达達', '带帶', '党黨', '灯燈', '敌敵', '东東', '儿兒', '罚罰', '飞飛', '费費',
  // 常用补充
  '风風', '钢鋼', '广廣', '贵貴', '国國', '汉漢', '号號', '护護', '华華', '话話',
  '会會', '机機', '极極', '几幾', '进進', '举舉', '历歷', '连連', '两兩', '领領',
  '买買', '卖賣', '灭滅', '诺諾', '齐齊', '骑騎', '气氣', '迁遷', '签簽', '钱錢',
  '强強', '请請', '庆慶', '热熱', '荣榮', '赛賽', '扫掃', '胜勝', '势勢', '书書',
  '帅帥', '虽雖', '随隨', '谈談', '团團', '卫衛', '温溫', '虾蝦', '县縣', '乡鄉',
  '详詳', '谢謝', '兴興', '亚亞', '严嚴', '药藥', '邮郵', '预預', '园園', '远遠',
  '责責', '张張', '账賬', '针針', '织織', '职職', '执執', '纸紙', '终終', '种種',
  '转轉', '状狀', '钻鑽', '泽澤',
  // 教材与题干里的高频散字（缺一个就能让整句看着没变）
  '发發', '仅僅', '尽盡', '万萬', '许許', '养養', '医醫', '亿億', '营營', '戏戲',
  '铁鐵', '烧燒', '伤傷', '弯彎', '台臺', '苏蘇', '寻尋', '献獻', '雾霧', '宁寧',
  '欧歐', '骗騙', '扰擾', '润潤', '湿濕', '兽獸', '摊攤', '汤湯', '铜銅', '叶葉',
  '愿願', '钟鐘', '昼晝', '猪豬', '诸諸', '综綜', '纵縱', '赠贈', '赵趙', '爷爺',
]

// 只收「简繁确实不同」的两字对，写错长度或写成同形字时自动跳过，不会污染映射。
const TRADITIONAL_MAP = TRADITIONAL_PAIRS.reduce((map, pair) => {
  if (typeof pair === 'string' && pair.length === 2 && pair[0] !== pair[1]) {
    map[pair[0]] = pair[1]
  }
  return map
}, {})

/** 只替换字符，不改结构；用于"鬼画符"卡。 */
export function toTraditional(text) {
  if (!text) return text
  let out = ''
  for (const char of text) {
    out += TRADITIONAL_MAP[char] || char
  }
  return out
}

/** 稳定的字符串散列，用来把「哪一半题目变繁体」定死（刷新后不变）。 */
function stableHash(text) {
  let hash = 2166136261
  for (let i = 0; i < text.length; i += 1) {
    hash ^= text.charCodeAt(i)
    hash = Math.imul(hash, 16777619) >>> 0
  }
  return hash
}

/** 每题随机决定是否变繁体，保证同一场里约一半题目被影响。 */
export function pickTraditionalItems(questions) {
  const result = {}
  questions.forEach(item => {
    const key = item.item_id || item.id
    result[key] = stableHash(String(key)) % 2 === 0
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

// ── 2026-12-01 新增灰卡的表现层工具 ─────────────────────────────────────────
// 全部是纯函数：给定随机源就能算出结果，方便单测。

/** 「墨点遮字」：随机一团墨迹的位置（百分比），宽度上限默认 25%，永不出右边界。 */
export function pickInkSpot(seed = Math.random, maxWidthRatio = 0.25) {
  const ceiling = Math.max(0.12, Math.min(0.25, maxWidthRatio))
  const width = 0.10 + seed() * (ceiling - 0.10)
  const left = seed() * (1 - width)
  const top = 0.04 + seed() * 0.58
  return {
    left: Number((left * 100).toFixed(1)),
    top: Number((top * 100).toFixed(1)),
    width: Number((width * 100).toFixed(1)),
  }
}

/** 「题号迷雾」：生成一批 0–99 的假题号，长度对应题号栏按钮数。 */
export function fakeQuestionNumbers(count, seed = Math.random, min = 0, max = 99) {
  const span = Math.max(1, max - min + 1)
  return Array.from({ length: Math.max(0, count) }, () => min + Math.floor(seed() * span))
}

/** 「字迹脱落」：从当前页的选项里随机挑一个，返回 {itemId, letter}；没选项返回 null。 */
export function pickShedTarget(items, seed = Math.random) {
  const candidates = (items || [])
    .filter(item => item && item.options && Object.keys(item.options).length)
    .map(item => ({ item, letters: Object.keys(item.options) }))
  if (!candidates.length) return null
  const picked = candidates[Math.floor(seed() * candidates.length)]
  const letter = picked.letters[Math.floor(seed() * picked.letters.length)]
  return { itemId: picked.item.id, letter }
}

/** 「进度迷雾」：在假进度上随机前进或倒退 10–25 个百分点，钳在 5–100。 */
export function driftProgress(current, seed = Math.random, stepMin = 10, stepMax = 25) {
  const base = Number.isFinite(current) ? current : 30
  const step = stepMin + seed() * Math.max(0, stepMax - stepMin)
  const signed = seed() < 0.5 ? -step : step
  return Math.max(5, Math.min(100, Math.round(base + signed)))
}

/** 把一段文字拆成字符数组，供「字迹脱落」逐字加过渡。 */
export function splitChars(text) {
  return Array.from(String(text ?? ''))
}
