"""Independent output validator; intentionally does not import agent code."""
from __future__ import annotations
import json,re,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pydantic import ValidationError
from src.contracts import OutputCase
from src.datastore import DataStore

PAT=re.compile(r'^(order:[^:]+|item:[^:]+:\d+|payment:[^:]+:\d+|seller:[^:]+|policy:[A-Z_]+)$')
LIMITS={'order_ids':5,'item_ids':5,'seller_ids':3,'payment_ids':5,'related_order_ids':5,'product_ids':5,'category_names':5,'ranked_causes':3,'responsible_parties':3,'evidence_ids':20,'resolution_actions':5}

def validate(output,bundle):
 errors=[]
 try:OutputCase.model_validate(output)
 except ValidationError:errors.append('G1_SCHEMA')
 blocks=[output.get('affected_entities',{}),output.get('customer_context',{}),output.get('product_context',{}),output.get('root_cause_analysis',{}),output]
 for key,limit in LIMITS.items():
  if any(key in b and len(b[key])>limit for b in blocks):errors.append('G3_ARRAY_LIMIT_'+key.upper())
 evidence=output.get('evidence_ids',[])
 if any(not PAT.fullmatch(x) for x in evidence):errors.append('G5_EVIDENCE_FORMAT')
 if bundle.found:
  causes=output.get('root_cause_analysis',{}).get('ranked_causes',[]); cause=causes[0].get('cause_code') if causes else ''
  valid={f'order:{bundle.order_id}',f'policy:{cause}'}|{f'item:{x.order_id}:{x.order_item_id}' for x in bundle.items}|{f'payment:{x.order_id}:{x.payment_sequential}' for x in bundle.payments}|{f'seller:{x.seller_id}' for x in bundle.items}
  if any(x not in valid for x in evidence):errors.append('G4_EVIDENCE_NOT_FOUND')
 elif evidence:errors.append('G4_EVIDENCE_NOT_FOUND')
 assessment=output.get('case_assessment',{}); refund=output.get('financial_resolution',{}).get('recommended_refund_brl',0)
 if (refund>0)!=(assessment.get('case_status')=='action_required'):errors.append('G8_STATUS_REFUND_MISMATCH')
 if any(x.get('rank')!=i+1 for i,x in enumerate(output.get('root_cause_analysis',{}).get('ranked_causes',[]))):errors.append('G9_RANK_SEQUENCE')
 return list(dict.fromkeys(errors))

def main():
 out_dir=Path(sys.argv[1] if len(sys.argv)>1 else 'output'); input_dir=Path(sys.argv[2] if len(sys.argv)>2 else 'input'); store=DataStore(); files=sorted(out_dir.glob('EC_*.json')); passed=0
 for path in files:
  output=json.loads(path.read_text(encoding='utf-8')); input_path=input_dir/path.name
  if not input_path.exists():errors=['G1_INPUT_NOT_FOUND']
  else:
   payload=json.loads(input_path.read_text(encoding='utf-8')); bundle=store.get_bundle(payload.get('customer_request',{}).get('claimed_order_id','')); errors=validate(output,bundle)
  print(f'{path.name}: '+('PASS' if not errors else 'FAIL '+','.join(errors)));passed+=not errors
 print(f'{passed}/{len(files)} PASS')
if __name__=='__main__':main()
