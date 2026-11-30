import { FullScreenReveal } from './HexDrawOverlay.jsx'
import './hex.css'

/** 上升光粒的数量。纯装饰，全部是 CSS transform 合成层。 */
const MOTE_COUNT = 12

/**
 * 首次作答前的「是否注入海克斯能量」选择框。
 *
 * 视觉是「深空里悬着一枚裂开的能量核心」，背景用一张静态插画
 * （src/assets/hex/hex-optin-bg.webp，120KB），动效全部由 CSS 叠加：
 * 镜头缓推、星点明灭、旋涡自转、能量上浮。图片本身不动、也不换视频，
 * 所以学生端的下载量和「静态版」完全一样，只多几行 CSS。
 * 文字与按钮仍是真实 DOM：能聚焦、能禁用，也不会因图片缩放而糊字。
 *
 * 每场只问一次：选了「注入」才进抽卡流程，选「老实答题」本场就没有海克斯；
 * 两种情况重做时都不会再出现这个选择。服务端也会拦重复调用，这里只做呈现。
 */
export default function HexOptInDialog({ busy = false, error = '', onChoose }) {
  return (
    <FullScreenReveal label="是否注入海克斯能量">
      <div className="hex-optin-stage">
        <span className="hex-optin-bg" aria-hidden="true" />
        <span className="hex-optin-aura" aria-hidden="true" />
        <span className="hex-optin-stars" aria-hidden="true" />
        <span className="hex-optin-flash" aria-hidden="true" />
        <span className="hex-optin-motes" aria-hidden="true">
          {Array.from({ length: MOTE_COUNT }, (_, index) => (
            <i key={index} style={{ '--mote': index }} />
          ))}
        </span>
        <span className="hex-optin-glow" aria-hidden="true" />

        <div className="hex-optin-copy">
          <p className="hex-optin-kicker">本场仅此一次</p>
          <h2 className="hex-optin-title">注入海克斯能量？</h2>
          <p className="hex-optin-desc">
            <span>可能抽到强力增益，也可能抽到干扰，全凭运气。</span>
            <strong>选完不能反悔，重做也不会再出现。</strong>
          </p>
        </div>

        <div className="hex-optin-footer">
          <div className="hex-optin-actions">
            <button
              type="button"
              className="hex-optin-inject"
              onClick={() => onChoose?.(true)}
              disabled={busy}
            >
              {busy ? '正在注入…' : '注入！赌一把！'}
            </button>
            <button
              type="button"
              className="hex-optin-decline"
              onClick={() => onChoose?.(false)}
              disabled={busy}
            >
              不了，老实答题
            </button>
          </div>

          {error && <div className="hex-error">{error}</div>}
        </div>
      </div>
    </FullScreenReveal>
  )
}
