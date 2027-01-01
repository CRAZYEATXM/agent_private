"""幽靈的小房間：房間視窗（她住在裡面閒晃、做事、睡覺、躲游標）

桌寵開著時由 desktop_pet.py 建立；也能單獨執行（不載入模型）：
  python -m app.body.room_window
  - 左鍵拖曳移動房間，放開就記住位置；點她會開心揮手
  - 點盆栽澆水；點信箱、日記本、書架只顯示點到什麼（真的功能在桌寵裡）
  - 右鍵選單：隱藏、置頂、倍率、結束
  - 隱藏後，點工作列通知區的幽靈圖示叫回來
  - 先點一下房間，再按數字鍵假裝在做事：
    1 寫程式  2 簡報  3 學習  4 日記  5 聊天  6 自主時間  0 停止
  - S：很久沒人理（去睡覺）    G：出門，再按一次回家
  - 時間與成長（只是試看，不會存檔）：
    T 跳到下一個時段  D 過一天  B 多學一本書的份量  N 多寫幾天日記  W 澆水
"""
import copy
import json
import math
import os
import sys
from datetime import datetime, timedelta

import numpy as np
from PyQt6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QAction, QActionGroup, QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QIcon, QImage,
                         QPainter, QPen, QPixmap)
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from app.body import room_brain
from app.body import room_config as rc
from app.body import room_life

PLAY_ONCE = ("shy", "happy")               # 這些狀態的動作只播一次，停在最後一格


class RoomArtError(Exception):
  """缺了沒有就畫不出房間的素材"""


class RoomArt:
  """讀素材、疊出房間（原尺寸，放大由視窗負責）"""

  def __init__(self, cfg):
    self.cfg = cfg
    self.dir = os.path.join(rc.ROOT, cfg["sprite_dir"])
    self.shell = QImage(os.path.join(self.dir, "room.png"))
    if self.shell.isNull():
      raise RoomArtError(f"讀不到 {os.path.join(self.dir, 'room.png')}")
    self.shell = self.shell.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    try:
      with open(os.path.join(self.dir, "anchors.json"), encoding="utf-8") as f:
        self.anchors = json.load(f)
    except (OSError, ValueError) as e:
      raise RoomArtError(f"讀不到 anchors.json：{e}") from e
    self.cache = {}
    self.drawn = []                         # 上一張疊了哪些東西 [(種類, 圖, x, y)]，先畫的在前面

  def image(self, name):
    """讀過的留著；缺一兩件家具回傳 None，就少畫那幾件，房間照樣能開"""
    if name not in self.cache:
      img = QImage(os.path.join(self.dir, name + ".png"))
      ok = not img.isNull() and name in self.anchors and (name == "ghost_shadow" or name.split("_")[0] in self.cfg["furniture"])
      if not ok: print(f"[ROOM] 缺少素材，先不畫：{name}", flush=True)
      self.cache[name] = img if ok else None
    return self.cache[name]

  def dimmed(self, img, k):
    """調暗的版本：紅、綠、藍各乘上 k。算過的留著"""
    key = (img.cacheKey(), *k)
    if key not in self.cache:
      out = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
      bits = out.bits()
      bits.setsize(out.sizeInBytes())
      a = np.frombuffer(bits, np.uint8).reshape(out.height(), out.bytesPerLine())[:, :out.width() * 4].reshape(out.height(), out.width(), 4)
      a[:, :, :3] = a[:, :, :3] * np.array(k[::-1])                        # 記憶體裡的順序是藍、綠、紅、透明度
      self.cache[key] = out
    return self.cache[key]

  def compose(self, names, ghost=None, at=None, night=None):
    """回傳 (疊好的房間, 她的圖在底圖上的左上角)。ghost 是她的圖，at 是 (x, y, z)
    night：晚上才給，是 life 設定；會發光的東西（窗、檯燈）不調暗"""
    spots = rc.placements(self.cfg, self.anchors, [n for n in names if self.image(n)], at if ghost else None)
    out, where = (self.dimmed(self.shell, night["night_dim"]) if night else self.shell).copy(), None
    self.drawn = []
    p = QPainter(out)
    for n, x, y in spots:
      img = ghost if n == rc.GHOST else self.image(n)
      if n == rc.GHOST: where = (x, y)
      if img and night and n.split("_")[0] not in night["night_bright"]:
        img = self.dimmed(img, night["night_dim_ghost" if n == rc.GHOST else "night_dim"])
      if img:
        p.drawImage(x, y, img)
        self.drawn.append(("ghost" if n == rc.GHOST else n.split("_")[0], img, x, y))
    p.end()
    return out, where

  def hit(self, x, y):
    """底圖的 (x, y) 看到的是哪件東西：從最上面往下找第一個有顏色的。影子和光暈是半透明的，不算"""
    for kind, img, x0, y0 in reversed(self.drawn):
      px, py = math.floor(x) - x0, math.floor(y) - y0
      if img.rect().contains(px, py) and img.pixelColor(px, py).alpha() > (0 if kind == "ghost" else 127):
        return "ghost" if kind in ("sleep", "blanket") else kind             # 躺著、躲在棉被後面也算點到她
    return None


class GhostFrames:
  """她的動作圖，縮回 32×32 原尺寸：frames[動作] = [(朝右, 朝左), ...]、ms[動作] = [每格毫秒]"""

  def __init__(self, folder):
    try:
      with open(os.path.join(folder, "anims.json"), encoding="utf-8") as f:
        durations = json.load(f)
    except (OSError, ValueError) as e:
      raise RoomArtError(f"讀不到幽靈的 anims.json：{e}") from e
    self.frames, self.ms = {}, {}
    for name, ms in durations.items():
      pics = [self.load(os.path.join(folder, name, f"{name}_{i}.png")) for i in range(len(ms))]
      if ms and all(pics): self.frames[name], self.ms[name] = pics, ms
    if "idle" not in self.frames:
      raise RoomArtError("讀不到幽靈的 idle 動作")

  @staticmethod
  def load(path):
    img = QImage(path)
    if img.isNull(): return None
    img = img.scaled(32, 32, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
    img = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    for x in range(32): img.setPixelColor(x, 31, QColor(0, 0, 0, 0))       # 去掉自帶的平影子，房間另外畫地上的影子
    return img, img.mirrored(True, False)


class Player:
  """算現在播到第幾格"""

  def __init__(self): self.name, self.i, self.left = None, 0, 0

  def advance(self, name, ms, dt, once=False):
    if name != self.name: self.name, self.i, self.left = name, 0, 0
    else: self.left += dt
    while self.left >= ms[self.i % len(ms)]:
      self.left -= ms[self.i % len(ms)]
      if once and self.i >= len(ms) - 1: self.left = 0; break
      self.i = (self.i + 1) % len(ms)
    return self.i


class RoomWindow(QWidget):
  ghost_clicked = pyqtSignal()
  item_clicked = pyqtSignal(str)            # 哪件家具被點了：mailbox、diary、bookshelf（盆栽由房間自己澆水）
  left_room = pyqtSignal()                  # 她走到門口、剛離開房間
  closed_by_user = pyqtSignal()             # 使用者把房間隱藏或關掉

  def __init__(self, cfg=None, state_path=rc.STATE_PATH, activity=lambda: None, is_paused=lambda: False,
               status=lambda: "", open_menu=None, count_articles=None, count_diary=None, has_briefing=None):
    """activity()：她在做什麼；is_paused()：聊天視窗開著；status()：頭上氣泡的文字
    open_menu(pos)：桌寵提供的右鍵選單。沒給就是單獨執行，用自己的選單和通知區圖示
    count_articles(日期)：那天學了幾篇；count_diary()：寫過幾天日記。沒給就只看存檔，也不會存成長紀錄
    has_briefing(日期)：那天的簡報整理好了沒，信箱靠它決定要不要亮"""
    super().__init__()
    self.cfg = cfg or rc.load_config(rc.CONFIG_PATH)
    self.opts = rc.window_options(self.cfg)
    self.activity, self.is_paused, self.status, self.open_menu = activity, is_paused, status, open_menu
    self.state_path = state_path
    self.state = rc.load_state(state_path)
    w = rc.window_state(self.state, self.opts)
    self.scale, self.on_top, self.start_visible = w["scale"], w["on_top"], w["visible"]
    self.art = RoomArt(self.cfg)
    self.ghost = GhostFrames(os.path.join(rc.ROOT, self.cfg["ghost_dir"]))
    self.brain = room_brain.load_brain(self.cfg)
    self.count_articles, self.count_diary = count_articles, count_diary
    self.saves_life = count_articles is not None and count_diary is not None
    self.life = room_life.RoomLife(self.cfg, copy.deepcopy(self.state.get("life")))
    self.has_briefing, self.mail_ms = has_briefing, 0
    self.time_shift = timedelta()           # 測試鍵用：假裝時間過了多久
    self.player = Player()
    self.sleep_ms = self.cfg["sleep_ms"] if isinstance(self.cfg["sleep_ms"], list) else []
    self.was_gone = False
    self.drawn = None                       # 上次畫的內容；沒變就不重畫，省 CPU
    self.ghost_area = None                  # 她現在的圖和位置，判斷有沒有點到她
    self.bubble, self.bubble_ms, self.last_status = "", 0, None
    self.pixmap, self.ratio = QPixmap(), 1.0
    self.grab_at = None                     # 拖曳中：游標離視窗左上角多遠
    self.press_at = QPoint()
    self.moved = False

    self.setMouseTracking(True)             # 沒按著也要知道游標在哪，才能換成手指
    self.setWindowTitle("幽靈的小房間")
    self.setWindowFlags(self.flags())
    self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)   # 出現時不搶走正在打字的視窗
    self.advance(0)

    # 不同螢幕的縮放可能不同：先確定會出現在哪個螢幕，再照那個螢幕的縮放算大小
    screen = (QGuiApplication.screenAt(QPoint(*w["pos"])) if w["pos"] else None) or QGuiApplication.primaryScreen()
    self.rebuild(screen.devicePixelRatio())
    self.move(*self.pick_position(w["pos"]))
    self.winId()                            # 先建立視窗，才拿得到 windowHandle
    self.windowHandle().screenChanged.connect(lambda s: self.rebuild(s.devicePixelRatio()))
    self.tray = None
    if open_menu is None: self.make_tray()
    self.timer = QTimer(self)               # 只有看得到的時候才跑
    self.timer.setInterval(self.opts["tick_ms"])
    self.timer.timeout.connect(self.tick)
    if self.saves_life:                     # 房間藏起來時她照樣在學，所以這個一直跑
      self.life_timer = QTimer(self)
      self.life_timer.setInterval(int(self.life.opts["check_every_min"] * 60000))
      self.life_timer.timeout.connect(self.update_life)
      self.life_timer.start()
      QTimer.singleShot(0, self.update_life)

  # ── 時間與成長 ──
  def now(self):
    return datetime.now() + self.time_shift

  def update_life(self):
    """數一數又學了幾篇、寫了幾天日記；有變才存檔。讀不到就維持原樣，下次再試"""
    try:
      today = self.now().date()
      for day in self.life.days_to_check(today): self.life.note_articles(day, self.count_articles(day))
      self.life.note_diary(self.count_diary())
    except Exception as e:
      print(f"[ROOM] 這次數不了學過的文章或日記：{e!r}", flush=True)
    self.save_life()

  def save_life(self):
    if self.saves_life and self.state.get("life") != self.life.data:
      self.state["life"] = copy.deepcopy(self.life.data)
      rc.save_state(self.state, self.state_path)

  def check_mail(self, dt, today):
    """每隔幾秒看一次今天的簡報好了沒；看過了就不用再查"""
    self.mail_ms -= dt
    if self.has_briefing is None or self.mail_ms > 0 or self.life.is_briefing_seen(today): return
    self.mail_ms = self.opts["mail_check_sec"] * 1000
    try: self.life.briefing_day = today if self.has_briefing(today) else None
    except Exception as e: print(f"[ROOM] 看不了今天的簡報：{e!r}", flush=True)

  def mark_briefing_seen(self):
    self.life.see_briefing(self.now().date())
    self.save_life()

  def water_plant(self):
    if self.life.water(self.now()):
      self.brain.cheer()
      self.save_life()
      self.say(f"澆了 {self.life.data['waterings']} 次水")
    else:
      self.say("還不渴，晚點再澆")

  def on_item(self, kind):
    if kind == "plant": self.water_plant()
    elif self.open_menu is None: self.say(f"點到了：{ {'mailbox': '信箱', 'diary': '日記本', 'bookshelf': '書架'}.get(kind, kind) }")
    else: self.item_clicked.emit(kind)

  def say(self, text):
    self.bubble, self.bubble_ms = text, self.opts["bubble_sec"] * 1000
    self.update()

  # ── 每一格 ──
  def tick(self):
    if self.is_paused(): self.brain.on_interact()                          # 聊天視窗開著＝有人理她
    self.advance(self.timer.interval())

  def advance(self, dt):
    now = self.now()
    period = self.life.period(now)
    self.check_mail(dt, now.date())
    self.brain.late = self.life.is_late(now)
    v = self.brain.tick(dt, self.activity(), self.cursor_in_room(), bool(self.is_paused()))
    text = self.status() or ""
    if text != self.last_status:
      self.last_status = text
      if v["show"] != "gone": self.say(text)                               # 她在桌面時，文字由桌面上的她顯示
    elif self.bubble:
      self.bubble_ms -= dt
      if self.bubble_ms <= 0: self.bubble = ""; self.update()

    names, pic, at = self.layers(v, dt, now)
    just_left, self.was_gone = v["show"] == "gone" and not self.was_gone, v["show"] == "gone"
    key = (period, tuple(names), pic.cacheKey() if pic else 0, at and tuple(map(math.floor, (at[0] - at[1], (at[0] + at[1]) / 2, at[2]))))
    if key != self.drawn:
      self.drawn = key
      self.picture, where = self.art.compose(names, pic, at, self.life.opts if period == "night" else None)
      if pic: self.ghost_area = (pic, *where)
      self.rescale()
    if just_left: self.left_room.emit()

  def layers(self, v, dt, now):
    """這一格要畫哪些家具、她用哪張圖、站在哪裡"""
    swap = self.opts["work_items"].get(v["job"], {}) if v["state"] == "work" else {}
    names = [swap.get(n.split("_")[0], n) for n in self.life.items(self.opts["static_items"], now, v["state"] in ("sleep", "gone"))]
    names = [n for n in names if n]
    if v["show"] == "gone":
      names = ["door_out" if n.split("_")[0] == "door" else n for n in names]
      door = [(self.art.image(n), x, y) for n, x, y in rc.placements(self.cfg, self.art.anchors, ["door_out"])] if self.art.image("door_out") else []
      self.ghost_area = door[0] if door else None                           # 氣泡改放在門的上方
      return names, None, None
    if v["show"] == "sleep" and self.sleep_ms and self.art.image("sleep_0"):
      name = f"sleep_{self.player.advance('@bed', self.sleep_ms, dt)}"
      spots = {n: (x, y) for n, x, y in rc.placements(self.cfg, self.art.anchors, [name])}
      self.ghost_area = (self.art.image(name) or self.art.image("sleep_0"), *spots[name])
      return names + [name], None, None
    at = (*v["pos"], 0)
    if v["show"] == "blanket" and self.art.image("blanket"):
      b, size = self.cfg["furniture"]["blanket"], rc.GHOST_SIZE             # 她坐在棉被正後面
      names, at = names + ["blanket"], (b["x"] - size[0] / 2, b["y"] - size[1] / 2, b["z"])
    anim = v["anim"] if v["anim"] in self.ghost.frames else "idle"
    i = self.player.advance(anim, self.ghost.ms[anim], dt, once=v["state"] in PLAY_ONCE)
    return names, self.ghost.frames[anim][i][0 if v["facing"] > 0 else 1], at

  def base_point(self, p):
    """視窗座標 → 底圖像素"""
    return p.x() * self.ratio / self.scale, p.y() * self.ratio / self.scale

  def door_point(self):
    """她站在門口時，身體中心在螢幕上的位置"""
    _, _, ox, oy = rc.geo.layout(self.cfg)
    x, y = rc.geo.to_screen(*self.brain.door, room_brain.GHOST_H / 2)
    k = self.scale / self.ratio
    return self.mapToGlobal(QPoint(round((ox + x) * k), round((oy + y) * k)))

  def covers(self, point):
    """螢幕上的這一點是不是在房間裡（四周透明的地方和影子不算）"""
    p = self.mapFromGlobal(point)
    if not self.isVisible() or not self.rect().contains(p): return False
    x, y = map(int, self.base_point(p))
    return self.picture.rect().contains(x, y) and self.picture.pixelColor(x, y).alpha() > 127

  def cursor_in_room(self):
    """游標位置（以牆角地面為原點，給 RoomBrain 用）；不在房間視窗裡就是 None"""
    if not self.isVisible(): return None
    p = self.mapFromGlobal(QCursor.pos())
    if not self.rect().contains(p): return None
    x, y = self.base_point(p)
    _, _, ox, oy = rc.geo.layout(self.cfg)
    return x - ox, y - oy

  def target_at(self, p):
    """視窗座標 p 點下去會點到什麼："ghost"、能點的家具，或 None"""
    kind = self.art.hit(*self.base_point(p))
    return kind if kind == "ghost" or kind in self.opts["click_items"] else None

  # ── 畫面 ──
  def rebuild(self, ratio):
    """倍率算的是螢幕的實際像素，不是 Windows 縮放後的單位：
    縮放 125% 時若放大 3 倍，實際會變 3.75 倍，像素會粗細不一。"""
    self.ratio = ratio
    self.rescale()
    self.setFixedSize(math.ceil(self.picture.width() * self.scale / ratio), math.ceil(self.picture.height() * self.scale / ratio))

  def rescale(self):
    big = self.picture.scaled(self.picture.width() * self.scale, self.picture.height() * self.scale,
                              Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
    self.pixmap = QPixmap.fromImage(big)
    self.pixmap.setDevicePixelRatio(self.ratio)
    self.update()

  def paintEvent(self, e):
    p = QPainter(self)
    p.drawPixmap(0, 0, self.pixmap)
    if self.bubble: self.paint_bubble(p)

  def paint_bubble(self, p):
    """頭上的文字氣泡，樣子跟桌面上的一樣；靠邊時往內移，不會被切掉"""
    font = QFont("Microsoft JhengHei"); font.setPixelSize(11); font.setBold(True)
    wrap = Qt.AlignmentFlag.AlignCenter.value | Qt.TextFlag.TextWordWrap.value | Qt.TextFlag.TextWrapAnywhere.value
    box = QFontMetrics(font).boundingRect(QRect(0, 0, 130, 200), wrap, self.bubble).adjusted(-7, -5, 7, 5)
    k = self.scale / self.ratio
    img, x0, y0 = self.ghost_area or (self.picture, 0, 0)
    head_x, head_y = (x0 + img.width() / 2) * k, (y0 + 2) * k
    x = min(max(2, head_x - box.width() / 2), self.width() - box.width() - 2)
    y = min(max(2, head_y - box.height()), self.height() - box.height() - 2)
    r = QRectF(x, y, box.width(), box.height())
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#555555"), 2)); p.setBrush(QColor(255, 255, 255, 230))
    p.drawRoundedRect(r, 10, 10)
    p.setPen(QColor("#333333")); p.setFont(font)
    p.drawText(r.adjusted(7, 5, -7, -5), wrap, self.bubble)

  def showEvent(self, e):
    self.timer.start()

  def hideEvent(self, e):
    self.timer.stop()

  def closeEvent(self, e):
    """Alt+F4 當作隱藏房間。程式自己結束時也會收到關閉事件，那時不能擋，否則程式關不掉"""
    super().closeEvent(e)
    if e.spontaneous(): self.after_hide()

  # ── 位置 ──
  def flags(self):
    f = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool             # Tool：不佔工作列
    return f | Qt.WindowType.WindowStaysOnTopHint if self.on_top else f

  def pick_position(self, saved):
    areas = [s.availableGeometry().getRect() for s in QGuiApplication.screens()]
    primary = QGuiApplication.primaryScreen().availableGeometry().getRect()
    return rc.choose_position(saved, (self.width(), self.height()), areas, primary, self.opts)

  def remember(self, visible=True):
    """只更新視窗這一塊，狀態檔裡其他東西（以後的盆栽、日記）原封不動"""
    self.state["window"] = {"x": self.x(), "y": self.y(), "scale": self.scale, "on_top": self.on_top, "visible": visible}
    rc.save_state(self.state, self.state_path)

  def mousePressEvent(self, e):
    if e.button() == Qt.MouseButton.LeftButton:
      self.press_at = e.globalPosition().toPoint()
      self.grab_at, self.moved = self.press_at - self.pos(), False
      self.pressed_on = self.target_at(e.position())                        # 按下的當下就決定，她之後走開也算點到

  def mouseMoveEvent(self, e):
    if self.grab_at is None or not e.buttons() & Qt.MouseButton.LeftButton:
      self.setCursor(Qt.CursorShape.PointingHandCursor if self.target_at(e.position()) else Qt.CursorShape.ArrowCursor)
      return
    at = e.globalPosition().toPoint()
    if not self.moved and (at - self.press_at).manhattanLength() < QApplication.startDragDistance():
      return                                # 手抖一下不算拖曳
    self.moved = True
    self.move(at - self.grab_at)

  def mouseReleaseEvent(self, e):
    if e.button() != Qt.MouseButton.LeftButton or self.grab_at is None: return
    moved, self.grab_at, self.moved = self.moved, None, False
    if moved:
      self.move(*self.pick_position((self.x(), self.y())))                 # 幾乎拖出螢幕就拉回右下角
      self.remember()
    elif self.pressed_on == "ghost":
      self.brain.on_click()
      self.ghost_clicked.emit()
    elif self.pressed_on:
      self.on_item(self.pressed_on)

  def keyPressEvent(self, e):
    if self.open_menu is not None: return                                   # 測試鍵只在單獨執行時有用
    keys = {Qt.Key.Key_1: "task", Qt.Key.Key_2: "briefing", Qt.Key.Key_3: "learn", Qt.Key.Key_4: "diary",
            Qt.Key.Key_5: "chat", Qt.Key.Key_6: "autonomy", Qt.Key.Key_0: None}
    if e.key() in keys:
      job = keys[e.key()]
      self.activity = lambda: job
      self.status = lambda: f"測試：{job}" if job else ""
    elif e.key() == Qt.Key.Key_S:
      self.brain.idle_ms = self.brain.cfg["sleep_after_min"] * 60000
    elif e.key() == Qt.Key.Key_G:
      if self.brain.state == "gone": self.brain.come_in()
      else: self.brain.go_out(called=True)
    elif e.key() == Qt.Key.Key_T:
      old, t = self.life.period(self.now()), self.now()
      for _ in range(24 * 60):
        t += timedelta(minutes=1)
        if self.life.period(t) != old: break
      self.time_shift += t - self.now()
      self.say(f"現在是 {self.now():%H:%M}")
    elif e.key() == Qt.Key.Key_D:
      self.time_shift += timedelta(days=1)
      self.say(f"{self.now():%m/%d}")
    elif e.key() == Qt.Key.Key_B:
      day = self.now().date()
      had = self.life.data["articles"].get(day.isoformat(), 0)
      self.life.note_articles(day, had + math.ceil(self.life.opts["articles_per_book"]))
      self.say(f"書架上有 {self.life.books()} 本書")
    elif e.key() == Qt.Key.Key_N:
      self.life.note_diary(self.life.data["diary_days"] + 5)
      self.say(f"寫了 {self.life.data['diary_days']} 天日記")
    elif e.key() == Qt.Key.Key_W:
      self.water_plant()

  # ── 選單 ──
  def add_menu_items(self, menu):
    """房間自己的選單項目；桌寵的右鍵選單也用這個"""
    toggle = menu.addAction("隱藏房間" if self.isVisible() else "顯示房間")
    toggle.triggered.connect(self.toggle)
    if self.open_menu is None and self.tray is None and self.isVisible():
      toggle.setEnabled(False)              # 單獨執行又沒有通知區圖示就叫不回來，所以不讓它隱藏
    top = menu.addAction("置頂")
    top.setCheckable(True); top.setChecked(self.on_top)
    top.triggered.connect(self.set_on_top)
    sizes = menu.addMenu("倍率")
    group = QActionGroup(sizes)
    for n in self.opts["scales"]:
      a = QAction(f"{n} 倍", sizes, checkable=True, checked=n == self.scale)
      a.triggered.connect(lambda _, n=n: self.set_scale(n))
      group.addAction(a); sizes.addAction(a)

  def make_menu(self):
    menu = QMenu()
    self.add_menu_items(menu)
    menu.addSeparator()
    menu.addAction("結束").triggered.connect(QApplication.quit)
    return menu

  def contextMenuEvent(self, e):
    if self.open_menu: self.open_menu(e.globalPos())
    else: self.make_menu().exec(e.globalPos())

  def make_tray(self):
    """通知區的小圖示：單獨執行時，房間隱藏後靠它叫回來"""
    if not QSystemTrayIcon.isSystemTrayAvailable(): return
    self.tray = QSystemTrayIcon(QIcon(QPixmap.fromImage(self.ghost.frames["idle"][0][0])), self)
    self.tray.setToolTip("幽靈的小房間")
    self.tray.activated.connect(self.on_tray)
    self.tray.show()

  def on_tray(self, reason):
    if reason == QSystemTrayIcon.ActivationReason.Trigger: self.toggle()
    elif reason == QSystemTrayIcon.ActivationReason.Context: self.make_menu().exec(QCursor.pos())

  def toggle(self, *_):
    if self.isVisible():
      self.hide()
      self.after_hide()
    else:
      self.open_room()

  def after_hide(self):
    self.remember(visible=False)
    self.closed_by_user.emit()

  def open_room(self):
    self.move(*self.pick_position((self.x(), self.y())))                   # 隱藏期間螢幕可能變了
    self.show()
    self.remember()

  def set_on_top(self, on):
    self.on_top = bool(on)
    visible = self.isVisible()
    self.setWindowFlags(self.flags())       # 改旗標會讓視窗消失，要重新顯示
    if visible: self.show()
    self.remember(visible)

  def set_scale(self, n):
    old, pos = (self.width(), self.height()), (self.x(), self.y())
    self.scale = n
    self.rebuild(self.devicePixelRatioF())
    self.move(*self.pick_position(rc.resized_position(pos, old, (self.width(), self.height()))))
    self.remember(self.isVisible())


if __name__ == "__main__":
  app = QApplication(sys.argv)
  app.setQuitOnLastWindowClosed(False)      # 隱藏房間時程式要繼續跑
  try:
    room = RoomWindow()
  except RoomArtError as err:
    print(f"房間開不起來：{err}\n先執行 python sprites/room/make_room.py 產生素材")
    sys.exit(1)
  room.show()
  print(__doc__.split("也能單獨執行")[1], flush=True)
  sys.exit(app.exec())
