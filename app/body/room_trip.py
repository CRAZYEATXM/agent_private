"""出門與回家：她現在在房間還是桌面（純 Python，不用 Qt）

「她在哪一邊」只由 Trip 決定，房間和桌面兩個視窗都照它的答案顯示，才不會同時出現兩隻或兩隻都不見。

單獨執行，印出模擬一天的出門紀錄：
  python -m app.body.room_trip
"""
import random

from app.body import room_config as rc


class Trip:
  """place：
  home 在房間 → leaving 正走向門口 → out 在桌面 → returning 正飛回門口 → home
  desk：房間被隱藏，一直待在桌面，不計時
  """

  def __init__(self, cfg, rng=None):
    self.opts = rc.trip_options(cfg)
    self.rng = rng or random.Random()
    self._move("home")

  def _move(self, place):
    self.place, self.ms = place, 0
    self.stay_ms = self.rng.uniform(*self.opts["out_min"]) * 60000

  @property
  def on_desk(self):
    """True：畫桌面上的她；False：畫房間裡的她"""
    return self.place in ("out", "returning", "desk")

  def tick(self, dt, can_leave, can_return):
    """推進 dt 毫秒。該動身時回傳 "leave" 或 "return"，其他時候回傳 None"""
    self.ms += dt
    if self.place == "home" and self.ms >= self.opts["check_every_min"] * 60000:
      self.ms = 0
      if self.rng.random() < self.opts["chance"] and can_leave: return self.leave()
    elif self.place == "out" and self.ms >= self.stay_ms and can_return: return self.go_back()
    return None

  def leave(self):
    """動身出門（時間到，或使用者叫她出來）"""
    if self.place != "home": return None
    self._move("leaving")
    return "leave"

  def go_back(self):
    if self.place != "out": return None
    self._move("returning")
    return "return"

  def at_door(self):
    """走到門口，或飛到門口了：換邊"""
    if self.place == "leaving": self._move("out")
    elif self.place == "returning": self._move("home")

  def give_up(self):
    """走到一半有別的事：留在原來那邊"""
    if self.place == "leaving": self._move("home")
    elif self.place == "returning": self._move("out")

  def go_home(self):
    """直接回家：被拖進房間，或重新打開房間"""
    self._move("home")

  def lose_room(self):
    """房間被隱藏"""
    self._move("desk")


if __name__ == "__main__":
  trip = Trip(rc.load_config(rc.CONFIG_PATH), random.Random(3))
  print("模擬 24 小時，她一直有空：")
  start = count = total = 0
  for s in range(24 * 3600):
    event = trip.tick(1000, True, True)
    if event == "leave":
      trip.at_door()
      start = s
    elif event == "return":
      trip.at_door()
      count, total = count + 1, total + s - start
      print(f"  {start // 3600:02}:{start // 60 % 60:02} 出門，{(s - start) / 60:4.1f} 分鐘後回家")
  print(f"共出門 {count} 次，在外面的時間占 {total / 864:.0f}%")
