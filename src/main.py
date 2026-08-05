"""CLI for deterministic e-commerce dispute resolution."""
from __future__ import annotations
import argparse,json,uuid
from datetime import datetime, timezone
from pathlib import Path
from .datastore import DataStore
from .trace import TraceWriter
from .graph import DisputeOrchestrator
from .config import HF_MODEL, HF_MODEL_PARAMETER_SIZE_B, HF_PROVIDER, LLM_MAX_TOKENS, LLM_SEED, LLM_TEMPERATURE, load_dotenv
from .llm import create_llm
def process(path,store,trace,llm=None):
 payload=json.loads(Path(path).read_text(encoding='utf-8'))
 result=DisputeOrchestrator(store,trace,llm).run_case(payload)
 Path('output').mkdir(exist_ok=True)
 Path('output',f'{payload["case_id"]}.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
 return result
def main():
 ap=argparse.ArgumentParser(); g=ap.add_mutually_exclusive_group(required=True);g.add_argument('--case');g.add_argument('--all',action='store_true');ap.add_argument('--no-llm',action='store_true',help='Run deterministic pipeline without provider calls');args=ap.parse_args(); load_dotenv(); store=DataStore(); trace=TraceWriter(str(uuid.uuid4())); llm=None if args.no_llm else create_llm()
 started=datetime.now(timezone.utc).isoformat()
 try:
  paths=[Path('input',f'{args.case}.json')] if args.case else sorted(Path('input').glob('EC_*.json'))
  for p in paths:process(p,store,trace,llm)
 finally:
  trace.close()
  Path('logging').mkdir(exist_ok=True)
  Path('logging/metadata.json').write_text(json.dumps({'policy_version':'EC_POLICY_V2','framework':'langgraph','runtime':{'language':'python'},'models':[{'role':'policy_rationale','model_name':HF_MODEL,'parameter_size_b':HF_MODEL_PARAMETER_SIZE_B,'provider':'huggingface/'+HF_PROVIDER,'temperature':LLM_TEMPERATURE,'max_tokens':LLM_MAX_TOKENS,'seed':LLM_SEED,'enabled':llm is not None}],'run':{'run_id':trace.run_id,'started_at':started,'finished_at':datetime.now(timezone.utc).isoformat(),'cases_total':len(paths) if 'paths' in locals() else 0}},ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':main()
