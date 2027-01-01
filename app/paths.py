"""
專案位置：所有程式都從這裡知道專案資料夾在哪裡。

日記、知識庫、設定檔都放在專案資料夾，不放在 app/ 裡。以後再搬動程式，只要改這個檔案。
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def module_names() -> set[str]:
  """專案裡所有程式的檔名（不含 .py）：自動產生的程式不能和它們同名"""
  names = {f[:-3] for f in os.listdir(ROOT) if f.endswith(".py")}
  for folder in ("app", "tools"):
    for _, _, files in os.walk(os.path.join(ROOT, folder)):
      names |= {f[:-3] for f in files if f.endswith(".py")}
  return names - {"__init__"}
