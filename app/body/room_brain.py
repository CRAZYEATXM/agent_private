"""幽靈在房間裡的行為（純 Python，不用 Qt）

RoomBrain 只做決定：每一格告訴它「過了多久、她在做什麼、游標在哪」，
它回答「她在哪個位置、播哪個動作、面向哪邊」。畫面由房間視窗負責（第 4 步）。

單獨執行，印出一段模擬過程：
  python -m app.body.room_brain
"""
import json
import math
import os
import random
from collections import deque

from app.body import room_config as rc
from app.body import room_geometry as geo

GHOST_W, GHOST_H = 10, 28                 # 她占的地板邊長、身高（跟算遮擋時用的一樣）


class FloorMap:
  """地板地圖：哪裡能站、怎麼繞過家具。她的位置是腳下的中心點。

  做法：把家具往外放大「她的半個身體」，她就能當成一個點來算，不必每次檢查整個身體。"""

  def __init__(self, size, boxes):
    self.size, r = size, GHOST_W / 2
    self.lo, self.hi = r, size - r
    self.walls = [(b[0] - r, b[1] - r, b[3] + r, b[4] + r) for b in boxes if b[2] < GHOST_H]   # 比她高的地方不擋路
    span = range(math.ceil(self.lo), math.floor(self.hi) + 1)
    self.cells = {(x, y) for x in span for y in span if self.is_free(x, y)}      # 能站的格子，先算好

  def is_free(self, x, y):
    if not (self.lo <= x <= self.hi and self.lo <= y <= self.hi): return False
    return not any(x0 < x < x1 and y0 < y < y1 for x0, y0, x1, y1 in self.walls)

  def is_clear(self, a, b):
    """從 a 直直走到 b 會不會撞到家具：算出線段在每個方塊裡的那一段，長度大於 0 就是撞到"""
    for x0, y0, x1, y1 in self.walls:
      t0, t1 = 0.0, 1.0
      for p, d, lo, hi in ((a[0], b[0] - a[0], x0, x1), (a[1], b[1] - a[1], y0, y1)):
        if abs(d) < 1e-9:
          if not lo < p < hi: t0, t1 = 1.0, 0.0
        else:
          u, v = sorted(((lo - p) / d, (hi - p) / d))
          t0, t1 = max(t0, u), min(t1, v)
      if t1 - t0 > 1e-9: return False
    return True

  def flood(self, start):
    """廣度優先搜尋：從 start 一圈一圈往外走，回傳 {走得到的格子: 上一格}"""
    came = {start: None}
    queue = deque([start])
    while queue:
      x, y = cell = queue.popleft()
      for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
        if n in self.cells and n not in came:
          came[n] = cell
          queue.append(n)
    return came

  def nearest_free(self, x, y, cells=None):
    """離 (x, y) 最近、能站的格子；cells 有給就只在裡面找。都沒有就回傳 None"""
    cells = self.cells if cells is None else cells
    return min(cells, key=lambda c: ((c[0] - x) ** 2 + (c[1] - y) ** 2, c), default=None)

  def route(self, start, target):
    """回傳要依序走過的點（不含起點）。目的地被擋住就走到最近、走得到的地方；完全沒路就回傳 []"""
    if self.is_free(*start) and self.is_free(*target) and self.is_clear(start, target): return [tuple(target)]
    if not self.cells: return []
    near = [c for c in self.cells if math.dist(c, start) <= 1.5 and self.is_clear(start, c)]
    first = self.nearest_free(*start, near or None)
    came = self.flood(first)
    cell = self.nearest_free(*target, came)
    path = []
    while cell is not None:
      path.append(cell)
      cell = came[cell]
    path.reverse()
    points, i, here = [], 0, tuple(start)   # 拉直：每次直接走到「中間沒有家具」的最遠一格，才不會走成鋸齒
    if not self.is_clear(here, path[0]): points.append(path[0]); here = path[0]
    while i < len(path) - 1:
      j = next((k for k in range(len(path) - 1, i, -1) if self.is_clear(here, path[k])), i + 1)
      points.append(path[j])
      i, here = j, path[j]
    return points or [path[0]]


class RoomBrain:
  """狀態：
  idle 發呆、walk 走路、gaze 看窗外、work 做事、sleep 睡覺、happy 被點了很開心
  gone 出門了，不在房間裡
  shy 嚇一跳 → flee 逃跑 → hide 躲在家具後面，或 blanket 拉棉被遮住自己
  """
  IN_BED = ("sleep", "blanket")

  def __init__(self, cfg, boxes, anim_ms=None, rng=None):
    self.cfg = rc.brain_options(cfg)
    self.anim_ms = anim_ms or {}
    self.rng = rng or random.Random()
    self.map = FloorMap(cfg["floor_size"], boxes.values())
    self.notes = []                       # 設定有問題時的提醒
    self.spots = {k: self._usable(k, p) for k, p in self.cfg["spots"].items()}
    self.hides = [self._usable("hide_spots", p) for p in self.cfg["hide_spots"]]
    self.door = self._usable("door_spot", self.cfg["door_spot"])
    self.centers = {k: ((b[0] + b[3]) / 2, (b[1] + b[4]) / 2) for k, b in boxes.items()}
    self.pos = tuple(map(float, self._spot(self.cfg["start"])))
    self.facing = 1                       # 1 面向畫面右邊、-1 左邊
    self.state, self.state_ms = "idle", 0
    self.path, self.goal = [], None       # goal：走到之後要做什麼 (狀態, 地點名稱)
    self.at = self.cfg["start"]           # 現在站在哪個地點；走到一半是 None
    self.job = None                       # 正在做、或正要去做的事
    self.idle_ms = 0                      # 多久沒人理她
    self.late = False                     # 現在是不是深夜（由房間視窗告訴她），深夜比較快睡著
    self.cooldown_ms = 0                  # 還要多久才會再被嚇到
    self.away_ms = 0                      # 躲著的時候，游標已經離開多久
    self.wait_ms = self._pick("wander_every_sec")
    self._cursor, self._still_ms = None, 99999

  def _usable(self, name, p):
    if self.map.is_free(*p): return tuple(p)
    q = self.map.nearest_free(*p)
    self.notes.append(f"{name} 的站立點 {tuple(p)} 被家具擋住，改用 {q}")
    return q or tuple(p)

  def _spot(self, name):
    return self.spots.get(name) or next(iter(self.spots.values()), (self.map.size / 2, self.map.size / 2))

  def _pick(self, key):
    return self.rng.uniform(*self.cfg[key]) * 1000

  def _set(self, state):
    self.state, self.state_ms = state, 0

  # ── 外部事件 ──
  def on_interact(self):
    """有人理她（例如打開聊天）：重算多久沒人理，睡著就起床"""
    self.idle_ms = 0
    if self.state == "sleep": self._set("idle")

  def on_click(self):
    self.idle_ms = 0
    self.path, self.goal = [], None
    self._set("happy")

  def go_out(self, called=False):
    """走到門口出門，到了之後狀態變成 gone；路上有事或被嚇到就不出門了
    called：使用者叫她出來的。那時游標就在旁邊，所以先不怕"""
    self.job = None
    if called: self.cooldown_ms = self.cfg["shy_cooldown_sec"] * 1000
    self._go(self.door, "gone")

  @property
  def is_leaving(self):
    return self.goal is not None and self.goal[0] == "gone"

  def vanish(self):
    """直接不在房間裡（不走到門口）"""
    self.path, self.goal, self.at, self.job = [], None, None, None
    self.pos = tuple(map(float, self.door))
    self._set("gone")

  def come_in(self):
    """回家：從門口走進來"""
    self.pos, self.job, self.idle_ms = tuple(map(float, self.door)), None, 0
    self.cooldown_ms = self.cfg["shy_cooldown_sec"] * 1000                  # 剛進門先不怕，游標常常就在旁邊
    self._go(self.cfg["start"], "idle")

  def cheer(self):
    """盆栽被澆水：有空就開心一下；在做事、睡覺或躲起來時不打斷"""
    if self.job or self.state not in ("idle", "walk", "gaze"): return
    self.on_click()

  # ── 每一格 ──
  def tick(self, dt, activity=None, cursor=None, paused=False):
    """推進 dt 毫秒，回傳 view()。
    cursor：游標的位置（底圖像素，以房間最裡面的牆角地面為原點）；不在房間裡就給 None
    paused：聊天視窗開著，她要乖乖待著"""
    self.state_ms += dt
    self.idle_ms += dt
    self.cooldown_ms = max(0, self.cooldown_ms - dt)
    self._watch_cursor(dt, cursor)
    if self.state == "gone": return self.view()

    if self.state == "happy":
      if self.state_ms >= self.anim_ms.get("happy", 0): self._set("idle")
    elif activity or self._must_finish():
      self._work(activity)
    elif self.job:                        # 事情做完了，或還沒走到就取消了
      self._stop_job()
    elif self.state in ("shy", "flee", "hide", "blanket"):
      self._hide(dt, cursor)
    elif paused:
      if self.state != "idle": self._stay()
    elif self._scared(cursor):
      self.path, self.goal = [], None
      self._set("blanket" if self.state == "sleep" else "shy")             # 在床上就直接拉棉被
      self.away_ms = 0
    else:
      self._free_time()

    if self.path: self._step(dt)
    return self.view()

  def view(self):
    """給畫面用的：位置、面向、動作；在床上時 show 是 sleep 或 blanket，改畫床上的圖；gone 就不畫她"""
    anims = self.cfg["state_anims"]
    if self.state == "work": anim = self.cfg["activity_anims"].get(self.job, self.cfg["default_anim"])
    else: anim = anims.get(self.state, "idle")
    return {"state": self.state, "pos": self.pos, "facing": self.facing, "anim": anim,
            "show": self.state if self.state in self.IN_BED + ("gone",) else "ghost", "at": self.at, "job": self.job}

  # ── 做事 ──
  def _must_finish(self):
    return self.state == "work" and self.state_ms < self.cfg["work_min_sec"] * 1000

  def _work(self, activity):
    if activity and activity != self.job:
      self.job = activity
      spot = self.cfg["activity_spot"].get(activity, self.cfg["default_spot"])
      self._go(spot, "work")
    elif self.state not in ("work", "walk"):                                # 被點了一下，回去繼續做
      self._go(self.cfg["activity_spot"].get(self.job, self.cfg["default_spot"]), "work")

  def _stop_job(self):
    self.job = None
    self._stay()

  def _stay(self):
    self.path, self.goal = [], None
    self.wait_ms = self._pick("wander_every_sec")
    self._set("idle")

  # ── 沒事的時候 ──
  def _free_time(self):
    if self.state == "sleep" or self.state == "walk": return
    if self.state_ms < self.wait_ms: return                                 # 先待一下再決定
    if self.idle_ms >= self.cfg["late_sleep_after_min" if self.late else "sleep_after_min"] * 60000: self._go("bed", "sleep")
    elif self.state == "gaze": self._stay()
    else:
      if self.rng.random() < self.cfg["gaze_chance"]: self._go("window", "gaze")
      else:
        others = [k for k in self.spots if k != self.at]
        self._go(self.rng.choice(others) if others else self.cfg["start"], "idle")

  # ── 社恐 ──
  def _watch_cursor(self, dt, cursor):
    moved = cursor is not None and self._cursor is not None and math.dist(cursor, self._cursor) > .5
    entered = cursor is not None and self._cursor is None
    self._still_ms = 0 if moved or entered else self._still_ms + dt
    self._cursor = cursor

  def _screen(self, p, up=0):
    return (p[0] - p[1], (p[0] + p[1]) / 2 - up)

  def _cursor_gap(self, cursor):
    """游標離她多近。在床上時，床和床邊（起床後站的地方）都要算，取比較近的，才不會一起床又被嚇到"""
    if cursor is None: return math.inf
    places = [self.pos]
    if self.state in self.IN_BED: places.append(self.centers.get("bed", self.pos))
    return min(math.dist(cursor, self._screen(p, GHOST_H / 2)) for p in places)

  def _scared(self, cursor):
    return (self.cfg["shy"] and self.cooldown_ms == 0 and self._still_ms < 400
            and self._cursor_gap(cursor) < self.cfg["near_px"])

  def _hide(self, dt, cursor):
    if self.state == "shy":                                                 # 嚇一跳的動作播完才跑
      if self.state_ms >= self.anim_ms.get("shy", 0): self._flee(cursor)
    elif self.state in ("hide", "blanket"):
      self.away_ms = self.away_ms + dt if self._cursor_gap(cursor) > self.cfg["far_px"] else 0
      if self.away_ms >= self.cfg["recover_sec"] * 1000:
        self.cooldown_ms = self.cfg["shy_cooldown_sec"] * 1000
        self._stay()

  def _flee(self, cursor):
    """離床近就拉棉被；不然躲到離游標最遠的家具後面（太遠的扣一點分，不要橫越整個房間）"""
    def length(path):
      return sum(math.dist(a, b) for a, b in zip([self.pos] + path, path))
    if "bed" in self.spots and length(self.map.route(self.pos, self.spots["bed"])) <= self.cfg["blanket_steps"]:
      return self._go("bed", "blanket", "flee")
    if not self.hides: return self._set("hide")                             # 沒有地方躲：原地縮起來
    away = self._screen(self.pos) if cursor is None else cursor
    best = max(self.hides, key=lambda h: math.dist(self._screen(h, GHOST_H / 2), away) - .3 * length(self.map.route(self.pos, h)))
    self._go(best, "hide", "flee")

  # ── 走路 ──
  def _go(self, where, then, moving="walk"):
    """走到 where（地點名稱或座標），到了之後變成 then 狀態"""
    name = where if isinstance(where, str) else None
    self.goal = (then, name)
    self.path = self.map.route(self.pos, self._spot(name) if name else where)
    self.at = None
    self._set(moving)
    if not self.path or math.dist(self.pos, self.path[-1]) < .01: self._arrive()

  def _step(self, dt):
    left = self.cfg["scared_speed" if self.state == "flee" else "speed"] * dt / 1000
    while self.path and left > 0:
      tx, ty = self.path[0]
      d = math.dist(self.pos, (tx, ty))
      side = (tx - ty) - (self.pos[0] - self.pos[1])                        # 畫面上往左還是往右
      if abs(side) > .5: self.facing = 1 if side > 0 else -1
      if d <= left:
        self.pos = (float(tx), float(ty))
        self.path.pop(0)
        left -= d
      else:
        self.pos = (self.pos[0] + (tx - self.pos[0]) * left / d, self.pos[1] + (ty - self.pos[1]) * left / d)
        left = 0
    if not self.path: self._arrive()

  def _arrive(self):
    then, name = self.goal or ("idle", None)
    self.path, self.goal, self.at, self.away_ms = [], None, name, 0
    c = self.centers.get(name)
    if c:                                                                   # 面向那件家具
      side = (c[0] - c[1]) - (self.pos[0] - self.pos[1])
      if abs(side) > .5: self.facing = 1 if side > 0 else -1
    self.wait_ms = self._pick("gaze_sec" if then == "gaze" else "wander_every_sec")
    self._set(then)


def load_brain(cfg=None, rng=None):
  """讀素材資料夾裡的 anchors.json（家具大小）和幽靈的 anims.json（動作長度），建立 RoomBrain"""
  cfg = cfg or rc.load_config(rc.CONFIG_PATH)
  def read(*parts):
    try:
      with open(os.path.join(rc.ROOT, *parts), encoding="utf-8") as f: return json.load(f)
    except (OSError, ValueError) as e:
      print(f"[ROOM] 讀不到 {parts[-1]}：{e}", flush=True)
      return {}
  anchors, anims = read(cfg["sprite_dir"], "anchors.json"), read(cfg["ghost_dir"], "anims.json")
  brain = RoomBrain(cfg, rc.solid_boxes(cfg, anchors), {k: sum(v) for k, v in anims.items()}, rng)
  for n in brain.notes: print("注意：" + n, flush=True)
  return brain


if __name__ == "__main__":
  STATE = {"idle": "發呆", "walk": "走路", "gaze": "看窗外", "work": "做事", "sleep": "上床睡覺", "happy": "開心揮手",
           "shy": "嚇一跳", "flee": "逃跑", "hide": "躲在家具後面", "blanket": "拉棉被遮住自己"}
  brain = load_brain(rng=random.Random(7))
  # (從第幾秒開始, 發生什麼, 在做的事, 游標)；游標用函式，因為要追著她
  near = lambda t: (brain.pos[0] - brain.pos[1] + 5 + t % 2, sum(brain.pos) / 2 - 10)
  story = [(0, "沒事", None, None), (40, "你交辦寫程式", "task", None), (60, "改成寫日記", "diary", None),
           (80, "做完了", None, None), (90, "游標靠近她", None, near), (94, "游標離開", None, None),
           (120, "很久沒人理（快轉）", None, None), (150, "要整理簡報", "briefing", None), (175, "做完了", None, None)]
  last, now = None, None
  for ms in range(0, 190_000, 33):
    t = ms / 1000
    scene = [s for s in story if s[0] <= t][-1]
    if scene is not now:
      now = scene
      print(f"\n── {t:5.1f} 秒：{now[1]}")
      if "快轉" in now[1]: brain.idle_ms = brain.cfg["sleep_after_min"] * 60000
    v = brain.tick(33, now[2], now[3](int(t * 30)) if now[3] else None)
    if (v["state"], v["job"], v["at"]) != last:
      last = (v["state"], v["job"], v["at"])
      print(f"   {t:5.1f} 秒  {STATE[v['state']]:<8}\t位置 ({v['pos'][0]:.0f}, {v['pos'][1]:.0f})  地點 {v['at'] or '—'}  動作 {v['anim']}")
