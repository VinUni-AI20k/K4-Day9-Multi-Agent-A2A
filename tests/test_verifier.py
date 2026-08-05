import copy,json
from pathlib import Path
from src.datastore import DataStore
from src.agents.verifier import VerifierAgent

def fixture():
 output=json.loads(Path('output/EC_001.json').read_text(encoding='utf-8'));payload=json.loads(Path('input/EC_001.json').read_text(encoding='utf-8'));bundle=DataStore().get_bundle(payload['customer_request']['claimed_order_id']);return output,bundle

def test_valid_output_passes_all_gates():
 output,bundle=fixture();assert VerifierAgent().verify(output,bundle)==[]

def test_fake_evidence_is_rejected():
 output,bundle=fixture();output['evidence_ids'].append('seller:FAKE');errors=VerifierAgent().verify(output,bundle);assert 'G4_EVIDENCE_NOT_FOUND' in errors

def test_history_in_affected_is_rejected():
 output,bundle=fixture();output['affected_entities']['order_ids']=[bundle.sibling_order_ids[0]];assert 'G8_HISTORY_IN_AFFECTED' in VerifierAgent().verify(output,bundle)

def test_invalid_action_order_is_rejected():
 output,bundle=fixture();output['resolution_actions']=['verify_refund_completion','reject_late_refund'];assert 'G9_ORDER_ACTION' in VerifierAgent().verify(output,bundle)
