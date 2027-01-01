"""
功能開關：從 features.json 讀哪些功能要開、哪些要關。

- coding：寫程式（你在聊天裡交辦的程式任務，和她自主時間的「練習寫程式」）

每次要用時才讀檔，所以改了設定檔馬上生效；只有聊天視窗的提示文字要重開桌寵才會換。
檔案不見、讀不懂、缺欄位或填的不是 true/false，都當成「開」（和沒有開關時一樣）。
"""
import json
import os

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "features.json")
DEFAULTS = {"coding": True}

CODING_OFF_REPLY = "寫程式功能目前關閉中，這個我先不做。想聊天或問問題都可以找我。"


def is_on(name: str, path: str = CONFIG_PATH) -> bool:
  default = DEFAULTS[name]
  try:
    with open(path, encoding="utf-8-sig") as f:   # utf-8-sig：記事本存的檔案開頭可能多一個標記
      data = json.load(f)
  except FileNotFoundError:
    return default
  except (OSError, ValueError) as e:
    print(f"[FEATURES] features.json 讀不了，用預設值：{e!r}", flush=True)
    return default
  value = data.get(name, default) if isinstance(data, dict) else None
  if type(value) is not bool:
    print(f"[FEATURES] features.json 的 {name} 要填 true 或 false，用預設值", flush=True)
    return default
  return value
