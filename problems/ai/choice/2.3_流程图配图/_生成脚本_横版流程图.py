"""生成 2.3 小测三张流程图配图的横版版本（1424x400, 3.56:1）。

用法（在本目录下）：
    python3 _生成脚本_横版流程图.py        # 产出 _out/figA|B|C.html
    # 再用 Chrome 无头截图，得到 2136x600 的 PNG：
    for n in A B C; do
      "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless --no-sandbox \
        --disable-gpu --hide-scrollbars --force-device-scale-factor=1.5 \
        --window-size=1424,400 --screenshot=_out/fig$n.png file://$PWD/_out/fig$n.html
    done

改题目文案时只动下面 fig_a / fig_b / fig_c 里的坐标与文字即可；比例固定 3.56:1，
与前端答题页的题图画框（宽 1000 / 高 240）一致，显示时能铺满且不与选项抢屏。
"""

W, H = 1424, 400
FONT = '"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif'

BG = '#fdf8ea'
INK = '#3f4a5a'
LINE = '#3f4a5a'


def head(title, sub):
    return f'''
  <text x="42" y="54" font-size="27" font-weight="700" fill="#4b4132">{title}</text>
  <text x="42" y="88" font-size="17.5" fill="#7c7261">{sub}</text>'''


def para(x, y, w, h, fill, stroke, lines, fs=20, bold=False):
    sk = 20
    pts = f'{x+sk},{y} {x+w},{y} {x+w-sk},{y+h} {x},{y+h}'
    cy = y + h / 2
    n = len(lines)
    if n == 1:
        text = f'<text x="{x+w/2}" y="{cy+fs*0.35}" font-size="{fs}" fill="{INK}" text-anchor="middle"{" font-weight=\"700\"" if bold else ""}>{lines[0]}</text>'
    else:
        first = cy - (n - 1) * fs * 0.62 + fs * 0.35
        spans = ''.join(
            f'<tspan x="{x+w/2}" y="{first + i*fs*1.24}">{t}</tspan>' for i, t in enumerate(lines))
        text = f'<text font-size="{fs}" fill="{INK}" text-anchor="middle"{" font-weight=\"700\"" if bold else ""}>{spans}</text>'
    return f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="2.4" stroke-linejoin="round"/>{text}'


def diamond(cx, cy, rx, ry, lines, fs=19):
    pts = f'{cx},{cy-ry} {cx+rx},{cy} {cx},{cy+ry} {cx-rx},{cy}'
    n = len(lines)
    if n == 1:
        text = f'<text x="{cx}" y="{cy+fs*0.35}" font-size="{fs}" fill="#4a3a12" text-anchor="middle">{lines[0]}</text>'
    else:
        first = cy - (n - 1) * fs * 0.62 + fs * 0.35
        spans = ''.join(f'<tspan x="{cx}" y="{first + i*fs*1.2}">{t}</tspan>' for i, t in enumerate(lines))
        text = f'<text font-size="{fs}" fill="#4a3a12" text-anchor="middle">{spans}</text>'
    return f'<polygon points="{pts}" fill="#f5c96a" stroke="#a5761e" stroke-width="2.4" stroke-linejoin="round"/>{text}'


def oval(cx, cy, rx, ry, label, fs=20):
    return (f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="#dceef0" stroke="#4a5a6a" stroke-width="2.4"/>'
            f'<text x="{cx}" y="{cy+fs*0.35}" font-size="{fs}" fill="#2f4657" text-anchor="middle">{label}</text>')


def arrow(x1, y1, x2, y2, color=None):
    c = color or LINE
    marker = 'arrowRed' if color else 'arrow'
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{c}" stroke-width="2.6" marker-end="url(#{marker})"/>'


def line(x1, y1, x2, y2, color=None):
    c = color or LINE
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{c}" stroke-width="2.6"/>'


def path(d, color=None):
    c = color or LINE
    marker = 'arrowRed' if color else 'arrow'
    return f'<path d="{d}" fill="none" stroke="{c}" stroke-width="2.6" marker-end="url(#{marker})"/>'


def label(x, y, text, color=None, fs=17):
    return f'<text x="{x}" y="{y}" font-size="{fs}" fill="{color or "#4a5568"}" text-anchor="middle">{text}</text>'


def note(x, y, text, fs=18, anchor='middle'):
    return f'<text x="{x}" y="{y}" font-size="{fs}" fill="#6b6252" text-anchor="{anchor}">{text}</text>'


DEFS = '''<defs>
    <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#3f4a5a"/>
    </marker>
    <marker id="arrowRed" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#c0392b"/>
    </marker>
  </defs>'''


def wrap(body):
    return f'''<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>
  *{{margin:0;padding:0;box-sizing:border-box}} html,body{{width:{W}px;height:{H}px;background:{BG}}}
  svg{{display:block;font-family:{FONT}}}
</style></head><body>
<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg">
  <rect width="{W}" height="{H}" fill="{BG}"/>
  {DEFS}
  {body}
</svg></body></html>'''


# ---------------- 图 A ----------------
def fig_a():
    b = [head('图 A：一位同学的签到流程', '报名名单：01、02、03、04、05、06')]
    CY = 214
    b.append(oval(108, CY, 54, 31, '开始'))
    b.append(arrow(162, CY, 208, CY))
    b.append(para(210, 176, 208, 76, '#cfe4f7', '#3b5b7a', ['读取学号']))
    b.append(arrow(418, CY, 474, CY))
    b.append(diamond(590, CY, 116, 82, ['学号在', '名单中吗？'], fs=17.5))
    b.append(arrow(706, CY, 742, 150))
    b.append(label(718, 174, '是', fs=16))
    b.append(para(744, 112, 236, 74, '#d5ecec', '#2f6f6f', ['输出“已报名”']))
    b.append(arrow(706, CY, 742, 282))
    b.append(label(718, 268, '否', fs=16))
    b.append(para(744, 250, 236, 74, '#fbdcdc', '#b06a6a', ['输出“未报名”']))
    # 汇合
    b.append(line(978, 149, 1042, 149))
    b.append(line(978, 287, 1042, 287))
    b.append(line(1042, 149, 1042, 287))
    b.append(arrow(1042, CY, 1186, CY))
    b.append(oval(1250, CY, 58, 32, '结束'))
    b.append(note(712, 376, '每次判断只沿一条输出路线走；两条路线随后汇合。'))
    return wrap('\n  '.join(b))


# ---------------- 图 B ----------------
def fig_b():
    b = [head('图 B：连续处理多位同学', '报名名单：01、02、03、04、05、06。每人输出一次结果。')]
    CY = 206
    b.append(oval(84, CY, 48, 30, '开始'))
    b.append(arrow(132, CY, 160, CY))
    b.append(para(162, 168, 174, 76, '#cfe4f7', '#3b5b7a', ['读取下一位', '学号'], fs=19))
    b.append(arrow(336, CY, 364, CY))
    b.append(diamond(456, CY, 94, 76, ['学号在', '名单中吗？'], fs=17.5))
    b.append(arrow(550, CY, 594, 152))
    b.append(label(568, 174, '是', fs=16))
    b.append(para(596, 118, 206, 68, '#d5ecec', '#2f6f6f', ['输出', '“已报名”'], fs=19))
    b.append(arrow(550, CY, 594, 262))
    b.append(label(568, 248, '否', fs=16))
    b.append(para(596, 246, 206, 68, '#fbdcdc', '#b06a6a', ['输出', '“未报名”'], fs=19))
    # 汇合到菱形 2
    b.append(line(802, 152, 848, 152))
    b.append(line(802, 280, 848, 280))
    b.append(line(848, 152, 848, 280))
    b.append(arrow(848, CY, 890, CY))
    b.append(diamond(990, CY, 100, 76, ['还有', '下一位吗？'], fs=17.5))
    b.append(arrow(1090, CY, 1146, CY))
    b.append(label(1114, 194, '否', fs=16))
    b.append(oval(1218, CY, 56, 31, '结束'))
    # 是：返回
    b.append(path('M 990 282 L 990 352 L 249 352 L 249 250', '#3f4a5a'))
    b.append(note(700, 338, '是：返回“读取下一位学号”'))
    return wrap('\n  '.join(b))


# ---------------- 图 C ----------------
def fig_c():
    b = [head('图 C：返回箭头接错了的签到流程',
              '红色返回箭头直接接到“输出已报名”；其他步骤按图中箭头执行。')]
    CY = 206
    b.append(para(150, 168, 190, 76, '#cfe4f7', '#3b5b7a', ['读取下一位', '学号'], fs=19))
    b.append(arrow(340, CY, 368, CY))
    b.append(diamond(462, CY, 94, 76, ['学号在', '名单中吗？'], fs=17.5))
    b.append(arrow(556, CY, 598, 152))
    b.append(label(574, 174, '是', fs=16))
    b.append(para(600, 118, 206, 68, '#d5ecec', '#2f6f6f', ['输出', '“已报名”'], fs=19))
    b.append(arrow(556, CY, 598, 262))
    b.append(label(574, 248, '否', fs=16))
    b.append(para(600, 246, 206, 68, '#fbdcdc', '#b06a6a', ['输出', '“未报名”'], fs=19))
    b.append(line(806, 152, 852, 152))
    b.append(line(806, 280, 852, 280))
    b.append(line(852, 152, 852, 280))
    b.append(arrow(852, CY, 892, CY))
    b.append(diamond(992, CY, 100, 76, ['还有', '下一位吗？'], fs=17.5))
    b.append(arrow(1092, CY, 1140, CY))
    b.append(label(1114, 194, '否', fs=16))
    b.append(oval(1206, CY, 56, 31, '结束'))
    # 红色错误返回：菱形2 底 → 下 → 右 → 上 → 左 → 下箭头进「输出已报名」顶部
    b.append(path('M 992 282 L 992 352 L 1382 352 L 1382 74 L 703 74 L 703 114', '#c0392b'))
    b.append(note(990, 384, '是：错误返回到“输出已报名”', fs=17.5))
    return wrap('\n  '.join(b))


import os
HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, '_out')
os.makedirs(OUT_DIR, exist_ok=True)
for name, fn in (('A', fig_a), ('B', fig_b), ('C', fig_c)):
    with open(os.path.join(OUT_DIR, f'fig{name}.html'), 'w', encoding='utf-8') as fh:
        fh.write(fn())
    print('written', os.path.join(OUT_DIR, f'fig{name}.html'))
