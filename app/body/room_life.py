"""房間的時間與成長（純 Python，不用 Qt，也不直接讀檔案）

RoomLife 回答：現在是哪個時段、書架有幾本書、日記多厚、盆栽長到第幾階段。
「學了幾篇、寫了幾天」由外面讀好再告訴它，所以可以用假的時間和數字模擬。

單獨執行，印出一段模擬過程：
  python -m app.body.room_life
"""
import random
from datetime import date, datetime, timedelta

from app.body import room_config as rc


def book_line(titles_by_day, count, chars, rng=random):
  """書架的氣泡文字。titles_by_day 從最近的一天排起；先從最近那天隨機挑，不夠再往前一天找"""
  picked = []
  for titles in titles_by_day:
    pool = [t for t in dict.fromkeys(" ".join(t.split()) for t in titles) if t and t not in picked]
    picked += rng.sample(pool, min(count - len(picked), len(pool)))
    if len(picked) >= count: break
  if not picked: return "最近還沒學到新東西"
  return "最近讀了：\n" + "\n".join("・" + (t if len(t) <= chars else t[:chars - 1] + "…") for t in picked)


class RoomLife:
  def __init__(self, cfg, saved=None):
    self.opts = rc.life_options(cfg)
    self.max_books = cfg["max_books"]
    self.diary_max, self.plant_max = cfg["diary_stages"] - 1, cfg["plant_stages"] - 1
    self.data = self._clean(saved)
    self.briefing_day = None                # 哪一天的簡報整理好了（不用存，隨時可以再看）

  @staticmethod
  def _clean(saved):
    """只留看得懂的欄位；壞掉的欄位各自重來，不影響其他的"""
    s = saved if isinstance(saved, dict) else {}
    def count(v): return v if type(v) is int and 0 <= v < 10 ** 9 else 0
    def when(v, kind):
      try: return kind.fromisoformat(v).isoformat()
      except (TypeError, ValueError): return None
    def moment(v):
      v = when(v, datetime)
      return v if v and datetime.fromisoformat(v).tzinfo is None else None
    articles = s.get("articles") if isinstance(s.get("articles"), dict) else {}
    return {
      "articles": {d: count(n) for d, n in articles.items() if when(d, date) == d and count(n)},   # 每天學了幾篇
      "checked": when(s.get("checked"), date),                              # 文章數到哪一天了
      "diary_days": count(s.get("diary_days")),
      "waterings": count(s.get("waterings")),
      "watered_at": moment(s.get("watered_at")),
      "planted_at": moment(s.get("planted_at")),
      "briefing_seen": when(s.get("briefing_seen"), date),                  # 看過哪一天的簡報
    }

  # ── 時間 ──
  def period(self, now):
    """dawn、day、dusk、night 其中一個"""
    hour = now.hour + now.minute / 60
    starts = sorted((h, name) for name, h in self.opts["periods"].items())
    return next((name for h, name in reversed(starts) if h <= hour), starts[-1][1])   # 比最早的還早：前一晚還沒結束

  def is_late(self, now):
    a, b = self.opts["late_hours"]
    hour = now.hour + now.minute / 60
    return a <= hour < b if a <= b else hour >= a or hour < b               # 23～5 這種跨過午夜的

  # ── 書架與日記 ──
  def days_to_check(self, today):
    """要去數文章的日子：從上次數到的那天算起（那天後來可能又學了），第一次就往回補"""
    first = today - timedelta(days=self.opts["backfill_days"])
    last = date.fromisoformat(self.data["checked"]) if self.data["checked"] else first
    start = min(max(first, last), today)                                    # 電腦時間被往回調時，至少數今天
    return [start + timedelta(days=i) for i in range((today - start).days + 1)]

  def note_articles(self, day, count):
    """記下某天學了幾篇。只取看過的最大值：文章過期被刪掉，書也不會變少"""
    key = day.isoformat()
    if count > self.data["articles"].get(key, 0): self.data["articles"][key] = count
    self.data["checked"] = key

  def note_diary(self, days):
    self.data["diary_days"] = max(self.data["diary_days"], days)

  def books(self):
    return min(self.max_books, int(sum(self.data["articles"].values()) // self.opts["articles_per_book"]))

  def diary_stage(self):
    return min(self.diary_max, sum(self.data["diary_days"] >= n for n in self.opts["diary_days"]))

  # ── 盆栽 ──
  def plant_stage(self):
    return min(self.plant_max, sum(self.data["waterings"] >= n for n in self.opts["water_counts"]))

  def _since(self, key, now):
    """距離那個時間過了幾小時；沒有紀錄、或紀錄在未來（電腦時間被往回調）回傳 None"""
    if not self.data[key]: return None
    hours = (now - datetime.fromisoformat(self.data[key])).total_seconds() / 3600
    return hours if hours >= 0 else None

  def can_water(self, now):
    hours = self._since("watered_at", now)
    return hours is None or hours >= self.opts["water_gap_hours"]

  def water(self, now):
    """澆水。太快又澆就回傳 False，不算次數"""
    if not self.can_water(now): return False
    self.data["waterings"] += 1
    self.data["watered_at"] = now.isoformat(timespec="seconds")
    return True

  def is_droopy(self, now):
    """太久沒澆水；從沒澆過就從種下那天算"""
    if not self.data["planted_at"]: self.data["planted_at"] = now.isoformat(timespec="seconds")
    hours = self._since("watered_at" if self.data["watered_at"] else "planted_at", now)
    return hours is not None and hours >= self.opts["droop_days"] * 24

  # ── 信箱 ──
  def see_briefing(self, today):
    self.data["briefing_seen"] = today.isoformat()

  def is_briefing_seen(self, today):
    return self.data["briefing_seen"] == today.isoformat()

  def has_mail(self, today):
    """今天的簡報好了、還沒看過"""
    return self.briefing_day == today and not self.is_briefing_seen(today)

  # ── 給畫面用 ──
  def items(self, names, now, asleep=False):
    """把家具圖名換成現在該有的樣子；沒有變化的家具原樣留著"""
    t = self.period(now)
    look = {
      "window": f"window_{t}", "light": f"light_{t}",
      "lamp": "lamp_on" if t == "night" and not asleep else "lamp_off",
      "bookshelf": f"bookshelf_{self.books()}", "diary": f"diary_{self.diary_stage()}",
      "mailbox": "mailbox_on" if self.has_mail(now.date()) else "mailbox_off",
      "plant": f"plant_{self.plant_stage()}" + ("_droop" if self.is_droopy(now) else ""),
    }
    return [look.get(n.split("_")[0], n) for n in names]


if __name__ == "__main__":
  PERIOD = {"dawn": "清晨", "day": "白天", "dusk": "黃昏", "night": "晚上"}
  life = RoomLife(rc.load_config(rc.CONFIG_PATH))
  t0, last = datetime(2026, 1, 1), None
  print("── 一天的時段")
  for m in range(24 * 60):
    t = t0 + timedelta(minutes=m)
    s = (life.period(t), life.is_late(t))
    if s != last: print(f"   {t:%H:%M}  {PERIOD[s[0]]}{'（深夜，容易睡著）' if s[1] else ''}")
    last = s
  print("── 假設每天學 12 篇、寫一篇日記；每天澆一次水，第 20～25 天忘了澆")
  last = None
  for d in range(60):
    t = t0 + timedelta(days=d, hours=12)
    life.note_articles(t.date(), 12)
    life.note_diary(d + 1)
    if not 20 <= d <= 25: life.water(t)
    s = (life.diary_stage(), life.plant_stage(), life.is_droopy(t))
    if s != last: print(f"   第 {d + 1:>2} 天  書 {life.books():>2} 本  日記厚度 {s[0]}  盆栽階段 {s[1]}{'（下垂）' if s[2] else ''}")
    last = s
  print(f"   第 60 天  書 {life.books()} 本")
