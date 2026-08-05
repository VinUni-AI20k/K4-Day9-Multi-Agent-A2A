"""LangGraph orchestration for the dispute-resolution workflow."""
from __future__ import annotations
from typing import Any,TypedDict
from langgraph.graph import END,StateGraph
from .agents.coordinator import CoordinatorAgent
from .agents.policy import PolicyAgent
from .agents.verifier import VerifierAgent
from .policy.rules import build_evidence_ids

class WorkflowState(TypedDict,total=False):
 payload:dict[str,Any];case_id:str;bundle:Any;facts:dict[str,Any];handoffs:list[Any];decision:Any;result:dict[str,Any];errors:list[str];repair_round:int

class DisputeOrchestrator:
 def __init__(self,datastore,trace,llm=None):
  self.datastore,self.trace,self.llm=datastore,trace,llm
  graph=StateGraph(WorkflowState)
  graph.add_node('load',self._load);graph.add_node('coordinate',self._coordinate);graph.add_node('policy',self._policy);graph.add_node('verify',self._verify);graph.add_node('repair',self._repair);graph.add_node('write',self._write);graph.add_node('safe',self._safe)
  graph.set_entry_point('load');graph.add_edge('load','coordinate');graph.add_edge('coordinate','policy');graph.add_edge('policy','verify');graph.add_conditional_edges('verify',self._route_verify,{'write':'write','repair':'repair','safe':'safe'});graph.add_edge('repair','verify');graph.add_edge('write',END);graph.add_edge('safe',END)
  self.app=graph.compile()

 def run_case(self,payload:dict)->dict:
  case_id=payload['case_id'];self.trace.emit('case_start',case_id=case_id);state=self.app.invoke({'payload':payload,'case_id':case_id,'repair_round':0});return state['result']

 def _load(self,state):
  oid=state['payload'].get('customer_request',{}).get('claimed_order_id','');return {'bundle':self.datastore.get_bundle(oid)}

 def _coordinate(self,state):
  facts,handoffs=CoordinatorAgent(self.trace).dispatch(state['case_id'],state['payload'],state['bundle']);return {'facts':facts,'handoffs':handoffs}

 def _policy(self,state):
  facts=state['facts'];policy_state={'case_id':state['case_id'],'bundle':state['bundle'],**facts,'handoffs':state['handoffs']};decision,handoff=PolicyAgent(llm=self.llm,trace=self.trace).run(policy_state);return {'decision':decision,'handoffs':state['handoffs']+[handoff],'result':self._output(state['case_id'],state['bundle'],facts,decision)}

 def _verify(self,state):
  errors=VerifierAgent().verify(state['result'],state['bundle'])
  if errors:self.trace.emit('verify_fail',case_id=state['case_id'],errors=errors,repair_round=state.get('repair_round',0))
  return {'errors':errors}

 def _route_verify(self,state):
  if not state['errors']:return 'write'
  return 'repair' if state.get('repair_round',0)<2 else 'safe'

 def _repair(self,state):
  round_no=state.get('repair_round',0)+1;self.trace.emit('repair',case_id=state['case_id'],errors=state['errors'],repair_round=round_no);return {'repair_round':round_no,'result':self._output(state['case_id'],state['bundle'],state['facts'],state['decision'])}

 def _write(self,state):
  self.trace.emit('verify_pass',case_id=state['case_id']);self.trace.emit('case_end',case_id=state['case_id']);return {}

 def _safe(self,state):
  self.trace.emit('error',case_id=state['case_id'],errors=state['errors']);self.trace.emit('case_end',case_id=state['case_id']);return {'result':self._safe_output(state['case_id'])}

 def _output(self,case_id,bundle,facts,decision):
  c,o,p,d=facts['customer'],facts['order_facts'],facts['payment'],facts['delivery'];dump=lambda x:x.model_dump() if hasattr(x,'model_dump') else vars(x)
  return {'case_id':case_id,'case_assessment':{'primary_issue':decision.primary_issue,'secondary_issues':decision.secondary_issues,'case_status':decision.case_status,'confidence':decision.confidence},'affected_entities':{'order_ids':[bundle.order_id] if bundle.found else [],'item_ids':o.item_ids,'seller_ids':o.seller_ids,'payment_ids':p.payment_ids},'customer_context':{'customer_unique_id':c.customer_unique_id,'related_order_ids':c.related_order_ids},'product_context':{'product_ids':o.product_ids,'category_names':o.category_names},'delivery_analysis':d.model_dump(exclude={'is_late_delivery'}),'payment_reconciliation':p.model_dump(exclude={'payment_ids','payment_row_count'}),'root_cause_analysis':{'ranked_causes':[dump(x) for x in decision.ranked_causes],'responsible_parties':[dump(x) for x in decision.responsible_parties]},'evidence_ids':build_evidence_ids(bundle,decision),'financial_resolution':{'currency':'BRL','recommended_refund_brl':decision.recommended_refund_brl},'resolution_actions':decision.resolution_actions}

 def _safe_output(self,case_id):
  return {'case_id':case_id,'case_assessment':{'primary_issue':'unsupported_late_claim','secondary_issues':[],'case_status':'no_action','confidence':0.05},'affected_entities':{'order_ids':[],'item_ids':[],'seller_ids':[],'payment_ids':[]},'customer_context':{'customer_unique_id':None,'related_order_ids':[]},'product_context':{'product_ids':[],'category_names':[]},'delivery_analysis':{'delivered_at':None,'estimated_delivery_at':None,'carrier_handoff_at':None,'delivery_variance_hours':None,'seller_handoff_analysis':[],'late_handoff_seller_ids':[]},'payment_reconciliation':{'currency':'BRL','item_total_brl':None,'freight_total_brl':None,'expected_total_brl':None,'payment_total_brl':0.0,'difference_brl':None,'reconciled':None,'payment_types':[]},'root_cause_analysis':{'ranked_causes':[{'cause_code':'DELIVERY_WITHIN_ESTIMATE','rank':1}],'responsible_parties':[]},'evidence_ids':[],'financial_resolution':{'currency':'BRL','recommended_refund_brl':0.0},'resolution_actions':['reject_late_refund']}
