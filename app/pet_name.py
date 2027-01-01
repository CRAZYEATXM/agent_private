"""
桌寵的名字：從 pet.json 讀。

每次要用時才讀檔，所以改了名字馬上生效。
檔案不見、讀不懂、缺欄位或名字是空的，都用預設的「幽靈」。
"""
import json
import os

from app.paths import ROOT

CONFIG_PATH = os.path.join(ROOT, "pet.json")
DEFAULT_NAME = "幽靈"


def pet_name(path: str = CONFIG_PATH) -> str:
  try:
    with open(path, encoding="utf-8-sig") as f:   # utf-8-sig：記事本存的檔案開頭可能多一個標記
      data = json.load(f)
  except FileNotFoundError:
    return DEFAULT_NAME
  except (OSError, ValueError) as e:
    print(f"[PET] pet.json 讀不了，用預設名字：{e!r}", flush=True)
    return DEFAULT_NAME
  name = data.get("name") if isinstance(data, dict) else None
  if not isinstance(name, str) or not name.strip():
    print("[PET] pet.json 的 name 要填文字，用預設名字", flush=True)
    return DEFAULT_NAME
  return " ".join(name.split())
