from __future__ import annotations
import json, threading
from datetime import datetime, timezone
from pathlib import Path
class TraceWriter:
 def __init__(self,run_id,path='logging/trace.jsonl'):
  self.run_id=run_id; self.path=Path(path); self.path.parent.mkdir(exist_ok=True); self.file=self.path.open('w',encoding='utf-8'); self.lock=threading.Lock()
 def emit(self,event,**fields):
  row={'timestamp':datetime.now(timezone.utc).isoformat(),'run_id':self.run_id,'event':event,**fields}
  with self.lock:self.file.write(json.dumps(row,ensure_ascii=False)+'\n');self.file.flush()
 def close(self):self.file.close()
