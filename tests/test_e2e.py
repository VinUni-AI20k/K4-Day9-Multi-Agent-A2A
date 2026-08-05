import json
from pathlib import Path
from src.datastore import DataStore
from src.graph import DisputeOrchestrator
class Trace:
 def __init__(self):self.events=[]
 def emit(self,event,**fields):self.events.append((event,fields))
def test_coordinator_to_verifier_flow():
 payload=json.loads(Path('input/EC_001.json').read_text(encoding='utf-8'));trace=Trace();result=DisputeOrchestrator(DataStore(),trace).run_case(payload)
 assert result['case_id']=='EC_001';names=[x[0] for x in trace.events];assert names.count('handoff')==5;assert 'verify_pass' in names;assert names.count('agent_start')==6
