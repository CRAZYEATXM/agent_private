"""小房間像素素材產生器：2.5D（等角視角）版（原創；風格跟 make_ghost.py 一致）
執行：python sprites/room/make_room.py（不載入模型、不開視窗）

- 每件家具各存一張「透明背景、原尺寸」的 PNG，放大由之後的房間視窗負責。
- anchors.json 記每張圖的對齊點和占地大小：把對齊點放到家具在 room.json 的位置，就會剛好擺對。
- 基本顏色讀 make_ghost.py 的調色盤；房間多出來的顏色、尺寸、位置在專案根目錄的 room.json。
- 座標換算和前後遮擋在 room_geometry.py。
- 光從左上來：頂面最亮、左面中間、右面最暗；家具描邊用 out，房間外殼用柔和的 edge。
"""
import ast, copy, json, math, os, sys
import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path: sys.path.insert(0, ROOT)
from app.body import room_geometry as geo
from app.body.room_config import DEFAULTS, load_config

TIMES = ("dawn", "day", "dusk", "night")
SHELF_ROWS, BOOKS_PER_ROW = 3, 8          # 書架造型決定的容量：3 層 × 8 本
GHOST_SIZE = (10, 10, 28)                 # 幽靈在房間裡占的空間（算遮擋用）


# ───────── 設定與調色盤 ─────────
def ghost_palette(path):
  """只把 make_ghost.py 裡「C = {...}」那段讀成字典，不執行它（一執行就會輸出整套幽靈圖）"""
  with open(path, encoding="utf-8") as f:
    tree = ast.parse(f.read())
  for node in tree.body:
    if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "C":
      return ast.literal_eval(node.value)
  raise SystemExit(f"在 {path} 找不到調色盤 C")


# ───────── 畫布 ─────────
class Canvas:
  colors = {}                             # 顏色名稱 → (r, g, b)，main() 會填好

  def __init__(self, w, h):
    self.w, self.h = w, h
    self.a = np.zeros((h, w, 4), np.uint8)

  def px(self, x, y, k, alpha=255):
    """k 可以是顏色名稱，也可以直接給 (r, g, b)"""
    if 0 <= x < self.w and 0 <= y < self.h:
      self.a[y, x] = tuple(self.colors[k] if isinstance(k, str) else k) + (alpha,)

  def rect(self, x, y, w, h, k, alpha=255):
    for j in range(y, y + h):
      for i in range(x, x + w): self.px(i, j, k, alpha)

  def ellipse(self, cx, cy, rx, ry, k, alpha=255):
    for y in range(self.h):
      for x in range(self.w):
        if ((x + .5 - cx) / rx) ** 2 + ((y + .5 - cy) / ry) ** 2 <= 1: self.px(x, y, k, alpha)

  def block(self, x, y, w, h, fill, shade, light=None, round_=False):
    """基本積木：外圈描邊，右側和底部一排暗面，可加上緣亮面；round_ 會去掉四個角"""
    self.rect(x, y, w, h, "out")
    self.rect(x + 1, y + 1, w - 2, h - 2, fill)
    if light: self.rect(x + 1, y + 1, w - 2, 1, light)
    self.rect(x + w - 2, y + 1, 1, h - 2, shade)
    self.rect(x + 1, y + h - 2, w - 2, 1, shade)
    if round_:
      for cx, cy in ((x, y), (x + w - 1, y), (x, y + h - 1), (x + w - 1, y + h - 1)):
        self.a[cy, cx] = 0
      for cx, cy in ((x + 1, y + 1), (x + w - 2, y + 1), (x + 1, y + h - 2), (x + w - 2, y + h - 2)):
        self.px(cx, cy, "out")

  def outline(self):
    """把畫好的形狀最外圈改成描邊（跟幽靈身體同一種做法），用在葉子這種不規則的形狀"""
    m = np.pad(self.a[:, :, 3] > 0, 1)
    inner = m[1:-1, 1:-1] & m[:-2, 1:-1] & m[2:, 1:-1] & m[1:-1, :-2] & m[1:-1, 2:]
    self.a[(self.a[:, :, 3] > 0) & ~inner] = tuple(self.colors["out"]) + (255,)

  def paste(self, other, x, y):
    """把另一張圖疊上來（支援半透明）；超出邊界的部分會裁掉"""
    x0, y0, x1, y1 = max(0, x), max(0, y), min(self.w, x + other.w), min(self.h, y + other.h)
    if x0 >= x1 or y0 >= y1: return
    src = other.a[y0 - y:y1 - y, x0 - x:x1 - x].astype(float)
    dst = self.a[y0:y1, x0:x1].astype(float)
    sa, da = src[:, :, 3:] / 255, dst[:, :, 3:] / 255
    oa = sa + da * (1 - sa)
    rgb = (src[:, :, :3] * sa + dst[:, :, :3] * da * (1 - sa)) / np.maximum(oa, 1e-6)
    self.a[y0:y1, x0:x1] = np.concatenate([rgb, oa * 255], 2).round().astype(np.uint8)

  def scaled(self, n):
    c = Canvas(self.w * n, self.h * n)
    c.a = self.a.repeat(n, 0).repeat(n, 1)
    return c

  def save(self, path):
    data = self.a.tobytes()
    if not QImage(data, self.w, self.h, self.w * 4, QImage.Format.Format_RGBA8888).save(path):
      raise SystemExit(f"存檔失敗：{path}")

def load_png(path, w, h):
  """讀 PNG 並縮回 w×h（最近點取樣，像素圖不會糊）；讀不到回傳 None"""
  im = QImage(path)
  if im.isNull(): return None
  im = im.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
  im = im.convertToFormat(QImage.Format.Format_RGBA8888)
  c = Canvas(w, h)
  bits = im.constBits(); bits.setsize(im.sizeInBytes())
  c.a = np.frombuffer(bytes(bits), np.uint8).reshape(h, w, 4).copy()
  return c


# ───────── 立體的畫法 ─────────
class IsoCanvas(Canvas):
  """多了「立體面」畫法的畫布；(ox, oy) 是地板座標 (0, 0, 0) 在畫布上的位置"""

  def __init__(self, w, h, ox, oy):
    super().__init__(w, h)
    self.ox, self.oy = ox, oy
    yy, xx = np.mgrid[0:h, 0:w]
    self.sx, self.sy = xx + .5 - ox, yy + .5 - oy

  def plane(self, kind, at):
    """反過來算：每個畫面像素落在這個面的哪裡。
    top 頂面 (u=x, v=y)；left 朝左前方的面 (u=x, v=z)；right 朝右前方的面 (u=y, v=z)"""
    if kind == "top":
      s = self.sy + at
      return s + self.sx / 2, s - self.sx / 2
    u = self.sx + at if kind == "left" else at - self.sx
    return u, (u + at) / 2 - self.sy

  def face(self, kind, at, u, v, k, where=None, alpha=255):
    uu, vv = self.plane(kind, at)
    m = (uu >= u[0]) & (uu < u[1]) & (vv >= v[0]) & (vv < v[1])
    if where: m &= where(uu, vv)
    self.a[m] = tuple(self.colors[k] if isinstance(k, str) else k) + (alpha,)

  def box(self, x, y, z, top, left, right):
    """立體積木：三個面不同深淺＋描邊"""
    t = IsoCanvas(self.w, self.h, self.ox, self.oy)
    t.face("right", x[1], y, z, right)
    t.face("left", y[1], x, z, left)
    t.face("top", z[1], x, y, top)
    t.outline()
    self.paste(t, 0, 0)

  def decal(self, kind, at, u0, v0, pic):
    """把平面圖斜斜地貼到牆面或家具正面；(u0, v0) 是圖的角落，v0 是底部高度"""
    uu, vv = self.plane(kind, at)
    col = np.floor(uu - u0 if kind == "left" else u0 + pic.w - uu).astype(int)     # right 面的 y 往畫面左邊增加，要反過來
    row = np.floor(v0 + pic.h - vv).astype(int)
    m = (col >= 0) & (col < pic.w) & (row >= 0) & (row < pic.h)
    m[m] &= pic.a[row[m], col[m], 3] > 0
    self.a[m] = pic.a[row[m], col[m]]

  def stand(self, pic, x, y, z=0):
    """立一張永遠面向鏡頭的圖（盆栽、檯燈這種圓的東西），底部中間對準 (x, y, z)"""
    px, py = geo.to_screen(x, y, z)
    self.paste(pic, self.ox + px - pic.w // 2, self.oy + py - pic.h)

class Item:
  """一張素材：裁掉空白後的圖、對齊點、占的空間 (寬 x, 深 y, 高 z)"""
  def __init__(self, c, size):
    ys, xs = np.nonzero(c.a[:, :, 3])
    x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
    self.img = Canvas(int(x1 - x0), int(y1 - y0))
    self.img.a = c.a[y0:y1, x0:x1].copy()
    self.anchor, self.size = (int(c.ox - x0), int(c.oy - y0)), size

def paper(): return IsoCanvas(170, 150, 85, 75)     # 畫家具用的空白大畫布，畫完由 Item 裁掉多餘的


# ───────── 房間外殼 ─────────
def room(cfg):
  w, h, ox, oy = geo.layout(cfg)
  n, wall, slab = cfg["floor_size"], cfg["wall_h"], cfg["slab_h"]
  F = (0, n)
  normal = Canvas.colors
  Canvas.colors = {**normal, "out": normal["edge"]}                     # 外殼用柔和描邊，貼在桌面上才不突兀
  c = IsoCanvas(w, h, ox, oy)
  for kind, k in (("right", "wall2"), ("left", "wall")):
    c.face(kind, 0, F, (0, wall), k)
    for i in range(0, n, 10): c.face(kind, 0, (i, i + 5), (0, wall), k + "_d")      # 直條壁紙
    c.face(kind, 0, F, (0, 4), "skirting"); c.face(kind, 0, F, (4, 5), "out")
    c.face(kind, 0, F, (wall - 3, wall), "trim")                        # 牆頂木條
  c.face("right", n, F, (-slab, 0), "wood_d"); c.face("left", n, F, (-slab, 0), "wood")
  c.face("top", 0, F, F, "floor")
  for i, y in enumerate(range(0, n, 8)):                                # 木地板
    c.face("top", 0, F, (y, y + 1), "floor_d")
    for x in range(10 + (i % 2) * 16, n, 32): c.face("top", 0, (x, x + 1), (y, y + 8), "floor_d")
  rug = cfg["rug"]
  for d, k in ((0, "out"), (1, "rug_d"), (3, "rug_l"), (4.5, "rug")):
    c.face("top", 0, F, F, k, lambda u, v: (u - rug["x"]) ** 2 + (v - rug["y"]) ** 2 <= max(0, rug["r"] - d) ** 2)
  c.rect(ox - 1, oy - wall, 1, wall, "out")                             # 牆角線
  c.outline()
  out = Canvas(w, h)
  for e, alpha in ((5, 22), (3, 30), (1, 40)):                          # 底下的柔和影子，像放在桌面上
    t = IsoCanvas(w, h, ox, oy)
    t.face("top", -slab - 2, (-e, n + e), (-e, n + e), "shadow", alpha=alpha)
    out.paste(t, 0, 0)
  out.paste(c, 0, 0)
  Canvas.colors = normal
  return out

def ghost_shadow():
  c = paper()
  c.face("top", 0, (0, 12), (0, 12), "out", lambda u, v: (u - 6) ** 2 + (v - 6) ** 2 <= 36, alpha=80)
  return Item(c, (12, 12, 0))


# ───────── 靠牆的東西 ─────────
GLYPHS = {  # 7×7 的小字
  "外": (".#...#.", ".###.#.", "#..#.#.", "##.#.##", "..#..#.", ".#...#.", "#....#."),
  "出": ("...#...", ".#.#.#.", ".#####.", "...#...", "#..#..#", "#..#..#", "#######"),
  "中": ("...#...", "#######", "#..#..#", "#..#..#", "#######", "...#...", "...#..."),
}

def door(out):
  p = Canvas(18, 36)
  p.block(0, 0, 18, 36, "wood_d", "wood_d")                             # 門框
  p.block(2, 2, 14, 34, "wood", "wood_d", "wood_l")
  for y, h in ((5, 11), (19, 13)):                                      # 兩塊門板
    p.rect(4, y, 10, h, "wood_d"); p.rect(5, y + 1, 9, h - 1, "wood_l"); p.rect(5, y + 1, 8, h - 2, "wood")
  p.rect(13, 17, 2, 2, "folder"); p.px(14, 18, "folder_d")              # 門把
  c = paper()
  c.decal("left", 0, 0, 0, p)
  if out:                                                               # 直式掛牌「外出中」
    q = Canvas(11, 30)                                                  # 牌子面向鏡頭：字太小，跟著牆傾斜會認不出來
    q.px(5, 0, "out"); q.px(4, 1, "out"); q.px(6, 1, "out")             # 掛繩
    q.block(0, 2, 11, 28, "paper", "shade")
    for n, ch in enumerate("外出中"):
      for j, row in enumerate(GLYPHS[ch]):
        for i, v in enumerate(row):
          if v == "#": q.px(2 + i, 4 + n * 8 + j, "eye")
    c.stand(q, 9, 0, 3)
  return Item(c, (18, 2, 36))

def window(t):
  p = Canvas(28, 24)
  p.block(0, 0, 28, 22, "wood", "wood_d", "wood_l")
  p.rect(2, 2, 24, 18, "out")
  sky = Canvas(22, 16)
  for i, k in enumerate(Canvas.colors["sky_" + t]): sky.rect(0, i * 4, 22, 4, k)
  if t == "dawn":
    sky.ellipse(6, 16, 5, 5, "sun"); sky.rect(13, 5, 7, 1, "white"); sky.rect(15, 4, 3, 1, "white")
  elif t == "day":
    sky.ellipse(17, 4, 3, 3, "sun")
    for x, y, w in ((2, 5, 7), (4, 4, 3), (13, 12, 6), (15, 11, 3)): sky.rect(x, y, w, 1, "white")
  elif t == "dusk":
    sky.ellipse(16, 13, 4, 4, "sun"); sky.rect(2, 7, 7, 1, "cheek"); sky.rect(12, 14, 8, 1, "cheek")
  else:
    moon = Canvas(22, 16); moon.ellipse(16, 5, 4, 4, "moon")
    cut = Canvas(22, 16); cut.ellipse(14.4, 4, 3.4, 3.4, "eye"); moon.a[cut.a[:, :, 3] > 0] = 0   # 挖掉一塊變彎月
    sky.paste(moon, 0, 0)
    for x, y in ((3, 2), (7, 6), (4, 12), (8, 13), (19, 13), (14, 12)): sky.px(x, y, "white")
  p.paste(sky, 3, 3)
  p.rect(13, 2, 2, 18, "wood"); p.rect(3, 10, 22, 1, "wood")            # 十字窗框
  c = paper()
  c.decal("right", 0, 0, 2, p)
  c.box((0, 3), (0, 28), (0, 4), "wood_l", "wood", "wood_d")            # 窗台
  return Item(c, (3, 28, 26))

def light(t):
  """窗戶照進來、落在地板上的光（半透明，貼在地板上）"""
  c = paper()
  alpha = {"dawn": 80, "day": 95, "dusk": 90, "night": 45}[t]
  for a in (0, 10):
    c.face("top", 0, (0, 16), (0, 26), "light_" + t, lambda u, v: (v - u * .35 >= a) & (v - u * .35 < a + 8), alpha=alpha)
  return Item(c, (16, 26, 0))

def bookshelf(n):
  p = Canvas(26, 39)
  p.block(0, 0, 26, 39, "wood", "wood_d", "wood_l")
  for r in range(SHELF_ROWS):
    p.rect(1, 2 + r * 12, 24, 11, "wood_d"); p.rect(1, 2 + r * 12, 24, 1, "out")
    p.rect(1, 13 + r * 12, 24, 1, "wood_l")
  books = Canvas.colors["books"]
  for i in range(n):                                                    # 從最上層左邊開始放
    r, k = divmod(i, BOOKS_PER_ROW)
    h = 7 + (i * 5 + r) % 3                                             # 高矮不一，但每次畫都一樣
    x, y = 1 + k * 3, 13 + r * 12 - h
    main = books[(i * 2 + r) % len(books)]
    dark = tuple(int(v * .68) for v in main)
    p.rect(x, y, 2, h, main); p.rect(x + 2, y, 1, h, dark)
    p.rect(x, y + 2, 2, 1, "paper")
  c = paper()
  c.box((0, 9), (0, 26), (0, 39), "wood_l", "wood", "wood_d")
  c.decal("right", 9, 0, 0, p)
  return Item(c, (9, 26, 39))


# ───────── 地上的家具 ─────────
def desk(laptop=True):
  """laptop=False：她在書桌前寫程式時用的，因為她的動作圖自己抱著一台"""
  c = paper()
  c.box((1, 4), (1, 15), (0, 12), "wood", "wood", "wood_d")
  c.box((17, 27), (1, 15), (0, 12), "wood", "wood", "wood_d")
  c.face("left", 15, (18, 26), (6, 7), "out")                           # 抽屜縫和把手
  for z in (9, 3): c.face("left", 15, (20, 23), (z, z + 1), "folder")
  c.box((0, 28), (0, 16), (12, 15), "wood_l", "wood", "wood_d")
  if laptop:                                                            # 筆電：底座、螢幕
    c.box((10, 24), (5, 13), (15, 16), "metal", "metal_d", "metal_d")
    c.box((10, 24), (4, 5), (16, 26), "metal", "metal", "metal_d")
    c.face("left", 5, (12, 22), (18, 24), "glow")
    for z, w in ((22, 6), (20, 4)): c.face("left", 5, (13, 13 + w), (z, z + 1), "metal")
  return Item(c, (28, 16, 15))            # 高度只算到桌面，檯燈才能「放在上面」

def lamp(on):
  c = paper()
  if on:                                                                # 一圈一圈的光暈，中間亮外面淡
    for r, alpha in ((15, 34), (11, 44), (7, 60)):
      g = Canvas(32, 32); g.ellipse(16, 16, r, r, "sun", alpha)
      c.stand(g, 4, 4, -6)
  p = Canvas(12, 15)
  p.rect(5, 5, 2, 7, "metal_d")
  p.ellipse(6, 13, 4, 2, "out"); p.ellipse(6, 12.5, 3, 1, "metal")
  for y, half in enumerate((2, 3, 4, 5, 5, 5)):                         # 燈罩
    p.rect(6 - half, y, half * 2, 1, "out")
    if 0 < y < 5: p.rect(7 - half, y, half * 2 - 2, 1, "sun" if on else "folder"); p.px(4 + half, y, "folder" if on else "folder_d")
  if on: p.rect(3, 4, 6, 1, "white")
  c.stand(p, 4, 4, -1)
  return Item(c, (8, 8, 15))

def mailbox(lit):
  c = paper()
  c.box((2, 5), (2, 5), (0, 11), "wood", "wood", "wood_d")              # 柱子
  if lit:
    letter = Canvas(8, 9)
    letter.block(0, 0, 8, 9, "paper", "shade")                          # 露出來的信
    for x, y in ((1, 1), (2, 2), (3, 3), (4, 3), (5, 2), (6, 1)): letter.px(x, y, "ink")
    c.decal("left", 4, 0, 17, letter)
  t = paper()
  t.box((-1, 8), (0, 7), (10, 20), "cheek", "book", "book_d")
  if lit:                                                               # 信從上面的開口露出來：後半的頂面讓開
    t.face("top", 20, (0, 7), (3, 4), "out")
    keep = c.a[:, :, 3] > 0
    uu, vv = t.plane("left", 4)
    keep &= (uu >= 0) & (uu < 8) & (vv >= 20)
    t.a[keep] = 0
  c.paste(t, 0, 0)
  c.face("left", 7, (1, 6), (16, 17), "out")                            # 投信口
  c.face("left", 7, (1, 6), (12, 15), "sun" if lit else "book_d")       # 小燈
  if lit: c.face("left", 7, (2, 5), (13, 14), "white")
  return Item(c, (8, 7, 26 if lit else 20))

def bed():
  c = paper()
  x = (0, 24)
  c.box(x, (0, 3), (0, 20), "wood_l", "wood", "wood_d")                 # 床頭板（靠裡面）
  c.box(x, (3, 40), (2, 7), "wood_l", "wood", "wood_d")
  c.box((1, 23), (3, 39), (6, 10), "body", "shade", "shade2")           # 床墊
  c.box((4, 20), (4, 12), (10, 13), "body", "shade", "shade2")          # 枕頭
  c.box(x, (15, 40), (6, 12), "blanket", "blanket", "blanket_d")
  c.face("top", 12, (1, 23), (16, 20), "blanket_l")                     # 反摺的被頭
  for u, v in ((6, 25), (15, 25), (10, 31), (19, 31), (6, 37), (15, 37)): c.face("top", 12, (u, u + 1.5), (v, v + 1.5), "blanket_l")
  c.box(x, (40, 42), (0, 12), "wood_l", "wood", "wood_d")               # 床尾板
  return Item(c, (24, 42, 12))            # 高度只算到棉被，她才能「躺在上面」

def blanket():
  """遮臉棉被：疊在幽靈前面，兩隻小手抓著被緣，只露出頭頂"""
  p = Canvas(28, 25)
  for y in range(2, 25):                                                # 上窄下寬的一坨
    half = min(13.5, 9.5 + (y - 2) * .6) - max(0, y - 21) * 1.5
    for x in range(28):
      d = x + .5 - 14
      if abs(d) <= half: p.px(x, y, "blanket_l" if y < 5 else "blanket_d" if d > half * .6 or y > 21 or y == 5 else "blanket")
  p.outline()
  for x, y in ((8, 9), (15, 9), (11, 13), (18, 13), (8, 17), (15, 17)): p.px(x, y, "blanket_l")
  for x0 in (8, 18):                                                    # 小手跟 make_ghost.hand 同造型
    for i, j in ((0, 0), (1, 0), (0, 1), (1, 1)): p.px(x0 + i, 2 + j, "body")
    for i, j in ((0, -1), (1, -1), (-1, 0), (2, 0), (-1, 1), (2, 1), (0, 2), (1, 2)): p.px(x0 + i, 2 + j, "out")
  c = paper()
  c.stand(p, 1, 1)
  return Item(c, (2, 2, 20))

# 躺著的臉：(顏色, 部位中心相對於頭部圓心的位置, 這個部位的像素)。造型照抄 make_ghost 正面閉眼那格，
# 整張往頭頂移 2 格才不會被棉被蓋住。傾斜時只移動每個部位的中心，部位本身不轉，像素才不會碎掉
LYING_FACE = (("eye", (-3, -1), ((-1, 0), (0, 0))), ("eye", (4, -1), ((-1, 0), (0, 0))),
              ("eye", (0, 2), ((-2, -1), (-1, 0), (0, 0), (1, -1))),
              ("cheek", (-5, 0), ((-1, 0), (0, 0))), ("cheek", (6, 0), ((-1, 0), (0, 0))))

def sleep(step, steps, tilt):
  """躺著睡：頭只旋轉 tilt 度（不拉伸也不壓扁），從棉被的直斜邊後面露出來；脖子以下順著床滑進棉被，棉被隨呼吸起伏。
  疊在床上面用，桌面上的 sleep 動作不受影響"""
  c = paper()
  breath = (1 - math.cos(step / steps * 2 * math.pi)) / 2               # 0 吐氣 → 1 吸氣 → 0
  hx, hy = geo.to_screen(8, 4, 1)
  hx, hy = c.ox + hx, c.oy + hy - 3                                     # 頭部圓心
  co, si = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
  half = 9.5                                                            # 跟 make_ghost.body 的半寬相同
  ghost = Canvas(c.w, c.h)
  for y in range(c.h):
    for x in range(c.w):
      dx, dy = x + .5 - hx, y + .5 - hy
      u, v = dx * co + dy * si, dy * co - dx * si                       # 轉回她自己的方向：u 往右、v 往下
      u += max(0, v - 5) * 1.6                                          # 脖子以下往床尾的方向斜過去
      if (u * u + v * v <= half * half) if v < 0 else (abs(u) <= half and v < 12):
        ghost.px(x, y, "shade" if u > half * .55 else "body")
  ghost.outline()
  for k, (u, v), dots in LYING_FACE:
    cx, cy = hx + round(u * co - v * si), hy + round(u * si + v * co)
    for x, y in dots: ghost.px(cx + x, cy + y, k)
  c.paste(ghost, 0, 0)
  bump = Canvas(c.w, c.h)                                               # 棉被：中間平、兩側收圓，所以靠頭的那條邊是直斜線
  high, wide, edge = 5.5 + breath * 1.5, 11, 13
  dots = [(x / 2, y / 2) for x in range(-6, 39) for y in range(edge * 2, 69)]
  for x, y in sorted(dots, key=lambda d: d[0] + d[1]):
    side = 1 - abs((x - 8) / wide) ** 6
    if side <= 0: continue
    foot = min(1, (34.5 - y) / 7)                                       # 往腳的方向慢慢變低
    z = high * math.sqrt(side) * math.sqrt(max(0, foot))
    sx, sy = geo.to_screen(x, y, z)
    k = "blanket_l" if y < edge + 3 else "blanket_d" if x > 16 or y == edge + 3 else "blanket"
    for n in range(int(z) + 1): bump.px(c.ox + sx, c.oy + sy + n, k)
  m = bump.a[:, :, 3] > 0                                               # 補掉換算取整數留下的小洞，描邊才不會斷斷續續
  hole = ~m
  hole[1:-1, 1:-1] &= (m[1:-1, :-2] & m[1:-1, 2:]) | (m[:-2, 1:-1] & m[2:, 1:-1])
  hole[[0, -1]] = hole[:, [0, -1]] = False
  bump.a[hole] = tuple(c.colors["blanket"]) + (255,)
  bump.outline()
  c.paste(bump, 0, 0)
  for n, (x, y) in enumerate(((8, -11), (12, -17))):                    # Z Z：造型同 make_ghost.letter_z，慢慢往上飄
    if step < n * steps // 2: continue
    y -= step
    for i in range(3): c.px(hx + x + i, hy + y, "z"); c.px(hx + x + i, hy + y + 2, "z"); c.px(hx + x + 2 - i, hy + y + i, "z")
  return Item(c, (16, 34, 12))

def table():
  c = paper()
  for x, y in ((1, 1), (16, 1), (1, 10), (16, 10)): c.box((x, x + 3), (y, y + 3), (0, 7), "wood", "wood", "wood_d")
  c.box((0, 20), (0, 14), (6, 9), "wood_l", "wood", "wood_d")
  return Item(c, (20, 14, 9))

def diary(stage):
  """闔起來平放的日記本；每階段厚 1 格"""
  c = paper()
  h = 4 + stage
  c.box((0, 11), (0, 9), (0, h), "book", "paper", "book_d")
  for z in range(2, h - 1, 2): c.face("left", 9, (1, 10), (z, z + 1), "ink")      # 紙頁
  c.face("top", h, (7, 9), (1, 8), "folder")                            # 書籤帶
  c.face("top", h, (2, 5), (3, 6), "cheek")                             # 封面小標籤
  return Item(c, (11, 9, h))

LEAF = ("..ooo.", ".olllo", "ollddo", "olddo.", ".ooo..")   # 往右上長的葉子；o 描邊、l 亮面、d 暗面

def plant(stage, stages, droop):
  """stage 從 0 開始；莖的高度和葉子對數依「長到幾成」計算。下垂：葉子上下顛倒往下掛、顏色偏黃"""
  p = Canvas(16, 28)
  for y in range(19, 28):                                               # 花盆：盆身往下收、底是圓的
    half = 5.5 - (y - 19) * .2 - max(0, y - 25) * 1.2
    for x in range(16):
      if abs(x + .5 - 8) <= half: p.px(x, y, "book_d" if x > 9 else "book")
  p.outline()
  p.ellipse(8, 18.5, 7, 3.5, "out"); p.ellipse(8, 18.5, 6, 2.5, "cheek"); p.ellipse(8, 18.5, 4.5, 1.5, "wood_d")   # 盆口和土
  grow = stage / max(1, stages - 1)
  bloom = stages > 1 and stage == stages - 1                            # 最後一階段開花
  keys = {"o": "out", "l": "leaf_dry" if droop else "leaf", "d": "leaf_dry_d" if droop else "leaf_d"}
  top = 17 - (3 + round(grow * 9)) + (1 if droop else 0)
  p.rect(7, top, 2, 19 - top, keys["d"])
  p.rect(6, top, 1, 18 - top, "out"); p.rect(9, top, 1, 18 - top, "out"); p.rect(7, top - 1, 2, 1, "out")
  pattern = LEAF[::-1] if droop else LEAF
  first = top + (3 if bloom else 1)
  for i in reversed(range(1 + round(grow * 2))):                        # 由下往上畫，上面的葉子蓋住下面的
    y = first + i * 4 - (0 if droop else 3)
    for j, line in enumerate(pattern):
      for k, v in enumerate(line):
        if v != ".": p.px(9 + k, y + j, keys[v]); p.px(6 - k, y + j, keys[v])
  if bloom:
    fx, fy = (10, top + 1) if droop else (8, top - 1)                   # 下垂時花頭歪一邊
    p.ellipse(fx, fy, 3.4, 3.4, "out"); p.ellipse(fx, fy, 2.4, 2.4, "cheek"); p.rect(fx - 1, fy - 1, 2, 2, "folder")
  c = paper()
  c.stand(p, 5, 5, -3)
  return Item(c, (10, 10, 26))


# ───────── 組合 ─────────
def build(cfg):
  """回傳 (房間外殼, {檔名: Item})；檔名開頭（底線前）就是 room.json 裡的家具名稱"""
  out = {"door_home": door(False), "door_out": door(True), "mailbox_off": mailbox(False), "mailbox_on": mailbox(True)}
  for i in range(cfg["max_books"] + 1): out[f"bookshelf_{i}"] = bookshelf(i)
  for t in TIMES: out[f"window_{t}"] = window(t)
  for t in TIMES: out[f"light_{t}"] = light(t)
  out["desk"], out["table"], out["bed"], out["blanket"] = desk(), table(), bed(), blanket()
  for i in range(len(cfg["sleep_ms"])): out[f"sleep_{i}"] = sleep(i, len(cfg["sleep_ms"]), cfg["sleep_tilt_deg"])
  out["desk_empty"] = desk(laptop=False)
  out["lamp_off"], out["lamp_on"] = lamp(False), lamp(True)
  for i in range(cfg["plant_stages"]):
    out[f"plant_{i}"] = plant(i, cfg["plant_stages"], False)
    out[f"plant_{i}_droop"] = plant(i, cfg["plant_stages"], True)
  for i in range(cfg["diary_stages"]): out[f"diary_{i}"] = diary(i)
  return room(cfg), out

def base(name): return name.split("_")[0]

def limit_counts(cfg):
  """階段數量超過造型畫得出來的範圍時，縮回範圍內並說明（不然會出現重複的圖）"""
  for key, lo, hi in (("max_books", 0, SHELF_ROWS * BOOKS_PER_ROW), ("diary_stages", 1, 6), ("plant_stages", 1, 6)):
    v = max(lo, min(hi, int(cfg[key])))
    if v != cfg[key]: print(f"注意：{key}={cfg[key]} 超出可畫的範圍 {lo}～{hi}，改用 {v}")
    cfg[key] = v

def item_box(cfg, name, item):
  p = cfg["furniture"][base(name)]
  return geo.make_box(p["x"], p["y"], p["z"], item.size)

def check_sleep_ms(cfg):
  """sleep_ms 有幾個數字就畫幾格，每個是那一格停留的毫秒；填錯就用預設值"""
  v = cfg["sleep_ms"]
  if not (isinstance(v, list) and 1 <= len(v) <= 8 and all(type(n) in (int, float) and n > 0 for n in v)):
    print(f"注意：sleep_ms={v} 要是 1～8 個大於 0 的數字，改用預設值")
    cfg["sleep_ms"] = list(DEFAULTS["sleep_ms"])

def check_sleep_tilt(cfg):
  """躺著睡時頭往右傾斜幾度：0 是正的，27 左右跟床的斜度一樣"""
  v = cfg["sleep_tilt_deg"]
  if type(v) not in (int, float) or not 0 <= v <= 30:
    print(f"注意：sleep_tilt_deg={v} 要是 0～30 的數字，改用預設值")
    cfg["sleep_tilt_deg"] = DEFAULTS["sleep_tilt_deg"]

def check_positions(cfg, art):
  """回傳 (超出地板的家具, 互相重疊的家具)。棉被本來就要疊在床上、光貼在地板上，不算重疊"""
  boxes = {}
  for name, item in art.items():          # 同一件家具有很多階段，取占最大的那張
    b, k = item_box(cfg, name, item), base(name)
    boxes[k] = max(boxes.get(k, b), b, key=lambda t: t[5])
  n = cfg["floor_size"]
  outside = [k for k, b in boxes.items() if b[0] < 0 or b[1] < 0 or b[3] > n or b[4] > n or b[2] < 0]
  solid = [k for k in boxes if k not in ("blanket", "light")]
  overlap = [(a, b) for i, a in enumerate(solid) for b in solid[i + 1:] if geo.intersects(boxes[a], boxes[b])]
  return outside, overlap

def scene(cfg, shell, art, names, ghost=None):
  """疊出一個房間。ghost = (圖, x, y, z)，x, y 是她腳下的中心點"""
  _, _, ox, oy = geo.layout(cfg)
  c = Canvas(shell.w, shell.h)
  c.paste(shell, 0, 0)
  def put(item, x, y, z):
    sx, sy = geo.to_screen(x, y, z)
    c.paste(item.img, ox + sx - item.anchor[0], oy + sy - item.anchor[1])
  jobs = []
  for n in names:
    p = cfg["furniture"][base(n)]
    pos = (p["x"], p["y"], p["z"])
    if art[n].size[2] == 0: put(art[n], *pos)                           # 沒有高度的東西貼在地板上，最先畫
    else: jobs.append((geo.make_box(*pos, art[n].size), art[n], pos))
  if ghost and ghost[0]:
    pic, gx, gy, gz = ghost
    if gz == 0: put(ghost_shadow(), gx - 6, gy - 6, 0)
    w, d, _ = GHOST_SIZE
    g = Item(IsoCanvasFrom(pic), GHOST_SIZE)
    jobs.append((geo.make_box(gx - w / 2, gy - d / 2, gz, GHOST_SIZE), g, (gx, gy, gz)))
  for i in geo.draw_order([j[0] for j in jobs]): put(jobs[i][1], *jobs[i][2])
  return c

def IsoCanvasFrom(pic):
  """把 32×32 的幽靈圖變成對齊點在腳下的素材；去掉原圖自帶的一條平的影子（最後一列）"""
  c = IsoCanvas(pic.w, pic.h, 16, 31)
  c.a = pic.a.copy(); c.a[31] = 0
  return c

def dimmed(item, k):
  d = copy.copy(item)
  d.img = Canvas(item.img.w, item.img.h); d.img.a = item.img.a.copy()
  d.img.a[:, :, :3] = (d.img.a[:, :, :3] * np.array(k)).astype(np.uint8)
  return d

def previews(cfg, shell, art):
  """preview.png：四個時段、睡覺、寫程式各一間；stages.png：所有素材攤開"""
  def ghost(anim, i=0): return load_png(os.path.join(ROOT, cfg["ghost_dir"], anim, f"{anim}_{i}.png"), 32, 32)
  B, D, P = cfg["max_books"], cfg["diary_stages"] - 1, cfg["plant_stages"] - 1
  f = cfg["furniture"]
  shots = (
    ("dawn", 0, 0, "plant_0", "door_home", "mailbox_on", (ghost("idle"), f["table"]["x"] + 6, f["table"]["y"] + 26, 0), False),
    ("day", B // 3, D // 3, f"plant_{P // 3}", "door_home", "mailbox_off", (ghost("work_learn"), f["bookshelf"]["x"] + 15, f["bookshelf"]["y"] + 20, 0), False),
    ("dusk", B * 2 // 3, D * 2 // 3, f"plant_{P}_droop", "door_out", "mailbox_off", None, False),
    ("night", B, D, f"plant_{P}", "door_home", "mailbox_on", (ghost("idle", 6), f["blanket"]["x"] - 5, f["blanket"]["y"] - 5, f["blanket"]["z"]), True),
    ("night", B // 2, D, f"plant_{P}", "door_home", "mailbox_off", "sleep", False),
    ("day", B // 2, D, f"plant_{P}", "door_home", "mailbox_off", (ghost("work_code"), f["desk"]["x"] + 14, f["desk"]["y"] + 22, 0), False))
  n, gap = cfg["scale"], 8
  W, H = shell.w * n, shell.h * n
  lines = (len(shots) + 1) // 2
  sheet = Canvas(W * 2 + gap * 3, H * lines + gap * (lines + 1))
  sheet.rect(0, 0, sheet.w, sheet.h, (214, 222, 232))
  for i, (t, books, d, pl, dr, mail, g, hide) in enumerate(shots):
    names = [f"light_{t}", f"window_{t}", dr, mail, f"bookshelf_{books}", "desk", "lamp_on" if t == "night" and g != "sleep" else "lamp_off",
             pl, "bed", "table", f"diary_{d}"] + (["blanket"] if hide else []) + (["sleep_" + str(len(cfg["sleep_ms"]) - 1)] if g == "sleep" else [])
    sh, items = shell, art
    if t == "night":                      # 只是示意；真正的夜晚變暗在第 5 步做
      k = (.62, .58, .72)
      sh = Canvas(shell.w, shell.h); sh.a = shell.a.copy(); sh.a[:, :, :3] = (sh.a[:, :, :3] * np.array(k)).astype(np.uint8)
      items = {m: v if base(m) in ("window", "lamp", "light") else dimmed(v, k) for m, v in art.items()}
      if g != "sleep" and g[0]: g[0].a[:, :, :3] = (g[0].a[:, :, :3] * np.array([.8, .78, .88])).astype(np.uint8)
    s = scene(cfg, sh, items, names, None if g == "sleep" else g)
    sheet.paste(s.scaled(n), gap + (i % 2) * (W + gap), gap + (i // 2) * (H + gap))

  groups = {}
  for name, item in art.items(): groups.setdefault(base(name), []).append(item.img)
  rows, row, x = [], [], 4                # 一列放不下就換行
  for imgs in groups.values():
    for img in imgs:
      if x + img.w + 4 > 400: rows.append(row); row, x = [], 4
      row.append((img, x)); x += img.w + 4
    x += 6
  rows.append(row)
  heights = [max(i.h for i, _ in r) + 6 for r in rows]
  st = Canvas(400, sum(heights) + 6)
  st.rect(0, 0, st.w, st.h, (176, 160, 160))
  y = 6
  for r, h in zip(rows, heights):
    for img, x in r: st.paste(img, x, y + h - 6 - img.h)
    y += h
  return {"preview": sheet, "stages": st.scaled(n)}

def main():
  cfg = load_config(os.path.join(ROOT, "room.json"))
  limit_counts(cfg)
  check_sleep_ms(cfg)
  check_sleep_tilt(cfg)
  Canvas.colors = {**ghost_palette(os.path.join(ROOT, cfg["ghost_script"])), **{k: tuple(v) for k, v in cfg["palette"].items()}}
  shell, art = build(cfg)
  outside, overlap = check_positions(cfg, art)
  for k in outside: print(f"注意：{k} 超出地板範圍，請調整 room.json 的位置")
  for a, b in overlap: print(f"注意：{a} 和 {b} 重疊了，請調整 room.json 的位置")
  folder = os.path.join(ROOT, cfg["sprite_dir"])
  os.makedirs(folder, exist_ok=True)
  images = {"room": shell, **{n: i.img for n, i in art.items()}, "ghost_shadow": ghost_shadow().img, **previews(cfg, shell, art)}
  for name, img in images.items(): img.save(os.path.join(folder, name + ".png"))
  anchors = {n: {"anchor": i.anchor, "size": i.size} for n, i in {**art, "ghost_shadow": ghost_shadow()}.items()}
  with open(os.path.join(folder, "anchors.json"), "w", encoding="utf-8") as f:
    f.write("{\n" + ",\n".join(f' "{n}": {json.dumps(v)}' for n, v in anchors.items()) + "\n}\n")
  old = sorted(f for f in os.listdir(folder) if f.endswith(".png") and f[:-4] not in images)
  if old: print("這些是以前產生、現在用不到的圖（沒有自動刪除）：", ", ".join(old))
  print(f"完成：{len(images) - 2} 張素材＋2 張預覽 → {folder}")

if __name__ == "__main__":
  main()
