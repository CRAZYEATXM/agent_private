"""小房間的座標換算和前後遮擋（純 Python，不用 Qt，之後房間視窗和 RoomBrain 共用）

地板座標：x 往畫面右下、y 往畫面左下、z 往上，單位是底圖像素。
每樣東西占的空間用一個方塊表示：(x0, y0, z0, x1, y1, z1)
"""
import math

TOP_MARGIN = 4                            # 牆頂到底圖上緣留的空白


def layout(cfg):
  """回傳 (底圖寬, 底圖高, 原點 x, 原點 y)。原點＝最裡面那個牆角的地面"""
  f, m = cfg["floor_size"], cfg["margin"]
  return f * 2 + m * 2, f + cfg["wall_h"] + cfg["slab_h"] + m + TOP_MARGIN, f + m, cfg["wall_h"] + TOP_MARGIN

def to_screen(x, y, z=0):
  """地板座標 → 相對於原點的畫面位置"""
  return math.floor(x - y), math.floor((x + y) / 2 - z)

def make_box(x, y, z, size):
  w, d, h = size
  return (x, y, z, x + w, y + d, z + h)

def intersects(a, b):
  """兩個方塊有沒有重疊（只是貼著不算）"""
  return all(a[i] < b[i + 3] and b[i] < a[i + 3] for i in range(3))

def is_behind(a, b):
  """a 是否整個在 b 的後面：比較靠牆，或整個在 b 的下面"""
  return a[3] <= b[0] or a[4] <= b[1] or a[5] <= b[2]

def draw_order(boxes):
  """回傳畫的順序（索引），先畫的在後面。

  不能只比中心點：床很長，她站在床尾旁邊時，中心點的比較會出錯。
  所以兩兩比較「誰在誰後面」，每次挑一個「後面已經沒有別人」的來畫。
  兩個互相都算在後面時，它們在畫面上不會重疊，順序無所謂。"""
  n = len(boxes)
  behind = [{j for j in range(n) if j != i and is_behind(boxes[j], boxes[i]) and not is_behind(boxes[i], boxes[j])}
            for i in range(n)]            # behind[i]：必須比 i 先畫的
  def depth(i):
    b = boxes[i]
    return b[0] + b[1] + b[3] + b[4]
  left, order = set(range(n)), []
  while left:
    ready = [i for i in left if not behind[i] & left] or list(left)   # 萬一互相卡住就退回比中心點
    i = min(ready, key=lambda k: (depth(k), k))
    order.append(i); left.remove(i)
  return order
