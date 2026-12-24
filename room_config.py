"""小房間的設定、狀態和視窗位置（純 Python，不用 Qt；素材產生器和房間視窗共用）

- room.json：你自己改的設定，程式只讀不寫。
- room_state.json：程式記住的東西（視窗位置、倍率、置頂），壞掉或不存在就重新建立。
"""
import copy, json, math, os

import room_geometry as geo

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(ROOT, "room.json")
STATE_PATH = os.path.join(ROOT, "room_state.json")

# room.json 缺欄位（或整個檔案不見）時用這份補；furniture 的 x, y, z 是地板座標（見 room_geometry.py）
DEFAULTS = {
  "sprite_dir": "sprites/room",
  "ghost_script": "sprites/ghost/make_ghost.py",
  "ghost_dir": "sprites/ghost",
  "floor_size": 80,
  "wall_h": 42,
  "slab_h": 4,
  "margin": 10,
  "scale": 3,
  "window": {
    "scales": [2, 3, 4],
    "on_top": True,
    "corner_margin": 8,
    "min_visible": 60,
    "enabled": True,
    "tick_ms": 33,
    "bubble_sec": 6,
    "click_items": ["mailbox", "diary", "plant", "bookshelf"],
    "mail_check_sec": 5,
    "book_titles": 2,
    "book_title_chars": 18,
    "book_look_back_days": 14,
    "work_items": {"task": {"desk": "desk_empty"}, "diary": {"diary": ""}},
    "static_items": ["light_day", "window_day", "door_home", "mailbox_off", "bookshelf_8", "desk", "lamp_off", "bed", "table", "diary_1", "plant_2"]
  },
  "brain": {
    "speed": 18,
    "scared_speed": 48,
    "wander_every_sec": [6, 18],
    "gaze_sec": [6, 14],
    "gaze_chance": 0.3,
    "work_min_sec": 4,
    "sleep_after_min": 15,
    "late_sleep_after_min": 3,
    "shy": True,
    "near_px": 26,
    "far_px": 48,
    "recover_sec": 2.5,
    "shy_cooldown_sec": 6,
    "blanket_steps": 26,
    "start": "rug",
    "door_spot": [70, 8],
    "spots": {"desk": [36, 23], "bookshelf": [15, 20], "table": [56, 55], "mailbox": [57, 16], "window": [32, 56], "bed": [32, 46], "rug": [50, 62]},
    "hide_spots": [[15, 29], [17, 8], [41, 64]],
    "activity_spot": {"task": "desk", "learn": "bookshelf", "diary": "table", "briefing": "mailbox", "chat": "window", "autonomy": "window", "talk": "window"},
    "activity_anims": {"task": "work_code", "learn": "work_learn", "diary": "work_diary", "briefing": "work_report", "chat": "think", "autonomy": "think", "talk": "think"},
    "default_spot": "window",
    "default_anim": "think",
    "state_anims": {"idle": "idle", "walk": "float", "gaze": "idle", "shy": "shy", "flee": "float", "hide": "peek", "happy": "happy"}
  },
  "trip": {"check_every_min": 10, "chance": 0.25, "out_min": [5, 15], "fly_px_per_sec": 400},
  "life": {
    "periods": {"dawn": 5, "day": 8, "dusk": 17, "night": 19},
    "late_hours": [23, 5],
    "night_dim": [0.62, 0.58, 0.72],
    "night_dim_ghost": [0.8, 0.78, 0.88],
    "night_bright": ["window", "light", "lamp"],
    "articles_per_book": 20,
    "backfill_days": 90,
    "check_every_min": 10,
    "diary_days": [1, 7, 30],
    "water_counts": [3, 10, 25],
    "water_gap_hours": 8,
    "droop_days": 3
  },
  "max_books": 24,
  "diary_stages": 4,
  "plant_stages": 4,
  "sleep_ms": [700, 700, 900, 700],
  "sleep_tilt_deg": 10,
  "rug": {"x": 52, "y": 46, "r": 19},
  "furniture": {
    "bookshelf": {"x": 0,  "y": 2,  "z": 0},
    "bed":       {"x": 2,  "y": 34, "z": 0},
    "window":    {"x": 0,  "y": 42, "z": 13},
    "light":     {"x": 28, "y": 42, "z": 0},
    "blanket":   {"x": 18, "y": 49, "z": 12},
    "sleep":     {"x": 6,  "y": 38, "z": 12},
    "desk":      {"x": 22, "y": 2,  "z": 0},
    "lamp":      {"x": 23, "y": 5,  "z": 15},
    "mailbox":   {"x": 53, "y": 3,  "z": 0},
    "door":      {"x": 61, "y": 0,  "z": 0},
    "table":     {"x": 46, "y": 34, "z": 0},
    "diary":     {"x": 50, "y": 36, "z": 9},
    "plant":     {"x": 40, "y": 69, "z": 0}
  },
  "palette": {
    "edge": [132, 88, 70],
    "wall": [246, 220, 190], "wall_d": [240, 210, 178],
    "wall2": [232, 200, 170], "wall2_d": [225, 190, 159],
    "skirting": [198, 146, 108], "trim": [214, 164, 120],
    "floor": [206, 156, 112], "floor_d": [186, 134, 92],
    "rug": [222, 146, 130], "rug_d": [198, 116, 104], "rug_l": [244, 200, 176],
    "wood_l": [200, 142, 86], "wood_d": [126, 78, 48],
    "blanket": [244, 204, 134], "blanket_d": [218, 168, 98], "blanket_l": [255, 232, 182],
    "leaf": [112, 180, 124], "leaf_d": [70, 132, 96], "leaf_dry": [160, 170, 104], "leaf_dry_d": [118, 128, 76],
    "sky_dawn": [[150, 150, 210], [214, 168, 206], [255, 196, 190], [255, 222, 176]],
    "sky_day": [[126, 190, 244], [150, 206, 250], [176, 220, 252], [204, 234, 255]],
    "sky_dusk": [[104, 88, 158], [180, 98, 150], [236, 130, 116], [250, 180, 100]],
    "sky_night": [[26, 28, 62], [32, 36, 78], [40, 46, 94], [50, 58, 112]],
    "light_dawn": [255, 206, 190], "light_day": [255, 236, 150], "light_dusk": [255, 160, 100], "light_night": [170, 190, 240],
    "sun": [255, 236, 150], "moon": [250, 244, 204], "shadow": [60, 40, 40],
    "books": [[214, 120, 140], [112, 160, 210], [240, 190, 70], [120, 180, 140], [160, 130, 200]]
  }
}


# ───────── 設定 ─────────
def merge(base, extra):
  """把 extra 蓋到 base 上；兩邊都是 dict 就一層一層往下補，所以只少一個欄位也沒關係"""
  out = copy.deepcopy(base)
  for k, v in extra.items():
    out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
  return out

def load_config(path):
  try:
    with open(path, encoding="utf-8") as f:
      data = json.load(f)
    if not isinstance(data, dict): raise ValueError("最外層要是 { }")
    return merge(DEFAULTS, data)
  except FileNotFoundError:
    print("找不到 room.json，全部用預設值")
  except ValueError as e:                 # JSON 格式錯誤也是 ValueError 的一種
    print(f"room.json 讀不懂（{e}），全部用預設值")
  return copy.deepcopy(DEFAULTS)


def window_options(cfg):
  """整理視窗設定，填錯的欄位用預設值。回傳 dict，欄位和 DEFAULTS["window"] 一樣，另外加上 scale"""
  w, d = cfg["window"] if isinstance(cfg["window"], dict) else {}, DEFAULTS["window"]
  def pick(key, ok):
    if key in w and ok(w[key]): return w[key]
    if key in w: print(f"注意：room.json 的 window.{key}={w[key]!r} 不能用，改用預設值")
    return copy.deepcopy(d[key])
  def whole(v, low): return type(v) is int and v >= low
  out = {
    "scales": pick("scales", lambda v: isinstance(v, list) and v and all(whole(n, 1) and n <= 8 for n in v)),
    "on_top": pick("on_top", lambda v: type(v) is bool),
    "corner_margin": pick("corner_margin", lambda v: whole(v, 0)),
    "min_visible": pick("min_visible", lambda v: whole(v, 1)),
    "enabled": pick("enabled", lambda v: type(v) is bool),
    "tick_ms": pick("tick_ms", lambda v: whole(v, 10)),
    "bubble_sec": pick("bubble_sec", lambda v: type(v) in (int, float) and 0 <= v < 3600),
    "click_items": pick("click_items", lambda v: isinstance(v, list) and all(isinstance(n, str) for n in v)),
    "mail_check_sec": pick("mail_check_sec", lambda v: type(v) in (int, float) and 1 <= v < 3600),
    "book_titles": pick("book_titles", lambda v: whole(v, 1) and v <= 5),
    "book_title_chars": pick("book_title_chars", lambda v: whole(v, 4) and v <= 60),
    "book_look_back_days": pick("book_look_back_days", lambda v: whole(v, 1) and v <= 90),
    # 做某件事時要換掉的家具圖：{活動: {家具: 圖名}}，圖名是空字串代表先收起來
    "work_items": pick("work_items", lambda v: isinstance(v, dict) and all(
        isinstance(m, dict) and all(isinstance(n, str) for n in m.values()) for m in v.values())),
    "static_items": pick("static_items", lambda v: isinstance(v, list) and all(isinstance(n, str) for n in v)),
  }
  out["scale"] = cfg["scale"] if cfg["scale"] in out["scales"] else out["scales"][0]
  return out


def brain_options(cfg):
  """整理行為設定，填錯的欄位用預設值（只檢查型別和範圍，照預設值長什麼樣子來比對）"""
  b, d = cfg["brain"] if isinstance(cfg["brain"], dict) else {}, DEFAULTS["brain"]
  def number(v): return type(v) in (int, float) and math.isfinite(v)
  def pair(v): return isinstance(v, list) and len(v) == 2 and all(map(number, v))
  def ok(key, v):
    if key in ("speed", "scared_speed"): return number(v) and v > 0
    if key in ("wander_every_sec", "gaze_sec"): return pair(v) and 0 <= v[0] <= v[1]
    if key == "door_spot": return pair(v)
    if key == "spots": return isinstance(v, dict) and v and all(map(pair, v.values()))
    if key == "hide_spots": return isinstance(v, list) and all(map(pair, v))
    if type(d[key]) is bool: return type(v) is bool
    if number(d[key]): return number(v) and v >= 0
    if isinstance(d[key], dict): return isinstance(v, dict) and all(isinstance(x, str) for x in v.values())
    return isinstance(v, str)
  out = {}
  for key in d:
    good = key in b and ok(key, b[key])
    if key in b and not good: print(f"注意：room.json 的 brain.{key}={b[key]!r} 不能用，改用預設值")
    out[key] = copy.deepcopy(b[key] if good else d[key])
  return out


def life_options(cfg):
  """整理時間與成長的設定，填錯的欄位用預設值"""
  s, d = cfg["life"] if isinstance(cfg["life"], dict) else {}, DEFAULTS["life"]
  def number(v, low=0, high=1e6): return type(v) in (int, float) and low <= v <= high     # NaN 的比較都是 False，也會被擋掉
  def hour(v): return number(v, 0, 24)
  def rising(v): return isinstance(v, list) and all(map(number, v)) and v == sorted(v)
  def rgb(v): return isinstance(v, list) and len(v) == 3 and all(number(x, 0, 1) for x in v)
  checks = {
    "periods": lambda v: isinstance(v, dict) and set(v) == set(d["periods"]) and all(map(hour, v.values())),
    "late_hours": lambda v: isinstance(v, list) and len(v) == 2 and all(map(hour, v)),
    "night_dim": rgb, "night_dim_ghost": rgb,
    "night_bright": lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
    "articles_per_book": lambda v: number(v, 1),
    "backfill_days": lambda v: type(v) is int and 0 <= v <= 3650,
    "check_every_min": lambda v: number(v, 0.1, 1440),
    "diary_days": rising, "water_counts": rising, "water_gap_hours": number, "droop_days": number,
  }
  out = {}
  for key, ok in checks.items():
    good = key in s and ok(s[key])
    if key in s and not good: print(f"注意：room.json 的 life.{key}={s[key]!r} 不能用，改用預設值")
    out[key] = copy.deepcopy(s[key] if good else d[key])
  return out


def trip_options(cfg):
  """整理出門的設定，填錯的欄位用預設值"""
  s, d = cfg["trip"] if isinstance(cfg["trip"], dict) else {}, DEFAULTS["trip"]
  def number(v, low, high): return type(v) in (int, float) and low <= v <= high
  checks = {
    "check_every_min": lambda v: number(v, 0.05, 1e5),
    "chance": lambda v: number(v, 0, 1),
    "out_min": lambda v: isinstance(v, list) and len(v) == 2 and all(number(x, 0, 1e5) for x in v) and v[0] <= v[1],
    "fly_px_per_sec": lambda v: number(v, 20, 1e4),
  }
  out = {}
  for key, ok in checks.items():
    good = key in s and ok(s[key])
    if key in s and not good: print(f"注意：room.json 的 trip.{key}={s[key]!r} 不能用，改用預設值")
    out[key] = copy.deepcopy(s[key] if good else d[key])
  return out


# ───────── 狀態檔 ─────────
def load_state(path=STATE_PATH):
  try:
    with open(path, encoding="utf-8") as f:
      data = json.load(f)
    if isinstance(data, dict): return data
    print("room_state.json 內容不對，重新建立")
  except FileNotFoundError:
    pass
  except (OSError, ValueError) as e:
    print(f"room_state.json 讀不了（{e}），重新建立")
  return {}

def save_state(state, path=STATE_PATH):
  """先寫到暫存檔再換過去，寫到一半當掉也不會留下壞檔。存不了只提醒，不讓視窗當掉"""
  tmp = path + ".tmp"
  try:
    with open(tmp, "w", encoding="utf-8") as f:
      json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return True
  except OSError as e:
    print(f"room_state.json 存不了：{e}")
    return False

def window_state(state, opts):
  """從狀態檔取出視窗的部分；不合理的值當作沒存過。回傳 {"pos": (x, y) 或 None, "scale", "on_top", "visible"}"""
  w = state.get("window")
  if not isinstance(w, dict): w = {}
  def number(v): return type(v) in (int, float) and math.isfinite(v) and abs(v) < 1e6
  scale, x, y = w.get("scale"), w.get("x"), w.get("y")
  return {
    "pos": (int(x), int(y)) if number(x) and number(y) else None,
    "scale": scale if type(scale) is int and scale in opts["scales"] else opts["scale"],
    "on_top": w["on_top"] if type(w.get("on_top")) is bool else opts["on_top"],
    "visible": w.get("visible") is not False,                             # 上次把房間隱藏了，這次就先待在桌面
  }


# ───────── 視窗位置 ─────────
# 螢幕可用範圍 area 一律是 (x, y, 寬, 高)，已經扣掉工作列
def corner_position(size, area, margin):
  """右下角、工作列上方；螢幕比房間小的話，至少讓左上角留在螢幕裡"""
  return (max(area[0], area[0] + area[2] - size[0] - margin), max(area[1], area[1] + area[3] - size[1] - margin))

def is_reachable(pos, size, areas, min_visible):
  """房間至少有 min_visible × min_visible 露在某個螢幕裡，才抓得到、拖得回來"""
  for ax, ay, aw, ah in areas:
    w = min(pos[0] + size[0], ax + aw) - max(pos[0], ax)
    h = min(pos[1] + size[1], ay + ah) - max(pos[1], ay)
    if w >= min(min_visible, size[0]) and h >= min(min_visible, size[1]): return True
  return False

def choose_position(saved, size, areas, primary, opts):
  """存過而且還看得到 → 用存的；不然（第一次開、外接螢幕拔掉）→ 主螢幕右下角"""
  if saved and is_reachable(saved, size, areas, opts["min_visible"]): return tuple(saved)
  return corner_position(size, primary, opts["corner_margin"])

def resized_position(pos, old, new):
  """換倍率時固定底邊中點，房間看起來像在原地變大變小"""
  return (round(pos[0] + (old[0] - new[0]) / 2), pos[1] + old[1] - new[1])


# ───────── 房間裡的障礙物 ─────────
def solid_boxes(cfg, anchors):
  """每件會擋路的家具占的方塊 {名稱: (x0, y0, z0, x1, y1, z1)}；同一件有很多階段時取最高的那張。
  光貼在地板上、棉被和睡覺圖疊在床上，都不算"""
  boxes = {}
  for name, info in anchors.items():
    k = name.split("_")[0]
    if k in ("light", "blanket", "sleep") or k not in cfg["furniture"]: continue
    p = cfg["furniture"][k]
    b = geo.make_box(p["x"], p["y"], p["z"], info["size"])
    if k not in boxes or b[5] > boxes[k][5]: boxes[k] = b
  return boxes


# ───────── 家具擺放 ─────────
GHOST = "@ghost"                          # placements 裡代表她的名字
GHOST_SIZE, GHOST_ANCHOR = (10, 10, 28), (16, 31)      # 她占的空間、腳下中心在 32×32 圖裡的位置

def placements(cfg, anchors, names, ghost=None):
  """回傳 [(圖名, 左上角 x, 左上角 y)]，已經照「先畫後面的」排好（底圖像素）。
  ghost = (x, y, z) 是她腳下的中心點，有給就一起排進去"""
  _, _, ox, oy = geo.layout(cfg)
  flat, solid = [], []
  for name in names:
    p, info = cfg["furniture"][name.split("_")[0]], anchors[name]
    sx, sy = geo.to_screen(p["x"], p["y"], p["z"])
    spot = (name, ox + sx - info["anchor"][0], oy + sy - info["anchor"][1])
    if info["size"][2] == 0: flat.append(spot)                          # 貼在地板上的（光）最先畫
    else: solid.append((geo.make_box(p["x"], p["y"], p["z"], info["size"]), spot))
  if ghost:
    x, y, z = ghost
    sx, sy = geo.to_screen(x, y, z)
    solid.append((geo.make_box(x - GHOST_SIZE[0] / 2, y - GHOST_SIZE[1] / 2, z, GHOST_SIZE),
                  (GHOST, ox + sx - GHOST_ANCHOR[0], oy + sy - GHOST_ANCHOR[1])))
    if z == 0 and "ghost_shadow" in anchors:                             # 腳下的影子貼在地板上
      a = anchors["ghost_shadow"]
      sx, sy = geo.to_screen(x - a["size"][0] / 2, y - a["size"][1] / 2)
      flat.append(("ghost_shadow", ox + sx - a["anchor"][0], oy + sy - a["anchor"][1]))
  return flat + [solid[i][1] for i in geo.draw_order([b for b, _ in solid])]
