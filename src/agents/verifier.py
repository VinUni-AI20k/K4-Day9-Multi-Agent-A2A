"""Independent deterministic G1-G9 verification of final case output."""
from __future__ import annotations
import re
from datetime import datetime
from typing import Any
from pydantic import ValidationError
from ..contracts import OutputCase

PRIMARY_CAUSE={
 'canceled_order_paid':'ORDER_CANCELED_AFTER_PAYMENT','unavailable_order_paid':'ORDER_UNAVAILABLE_AFTER_PAYMENT',
 'late_delivery_seller':'SELLER_HANDOFF_AFTER_LIMIT','late_delivery_logistics':'CARRIER_DELIVERED_AFTER_ESTIMATE',
 'valid_split_payment':'MULTIPLE_PAYMENTS_RECONCILED','unsupported_late_claim':'DELIVERY_WITHIN_ESTIMATE'}
MAIN_ACTION={'canceled_order_paid':'issue_full_refund','unavailable_order_paid':'issue_full_refund','late_delivery_seller':'refund_freight','late_delivery_logistics':'refund_freight','valid_split_payment':'explain_valid_split_payment','unsupported_late_claim':'reject_late_refund'}
SECONDARY=['multi_item_order','multi_seller_order','split_payment','repeat_customer','multiple_categories']
LIMITS={'order_ids':5,'item_ids':5,'seller_ids':3,'payment_ids':5,'related_order_ids':5,'product_ids':5,'category_names':5,'ranked_causes':3,'responsible_parties':3,'evidence_ids':20,'resolution_actions':5}
EVIDENCE_RE=re.compile(r'^(order:[^:]+|item:[^:]+:\d+|payment:[^:]+:\d+|seller:[^:]+|policy:[A-Z_]+)$')
TIMESTAMP_RE=re.compile(r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$')

def _unique(values): return list(dict.fromkeys(values))
def _hours(a,b): return round((datetime.strptime(a,'%Y-%m-%d %H:%M:%S')-datetime.strptime(b,'%Y-%m-%d %H:%M:%S')).total_seconds()/3600,2)

class VerifierAgent:
 def verify(self, output:dict[str,Any], bundle=None)->list[str]:
  errors=[]
  try: OutputCase.model_validate(output)
  except ValidationError: errors.append('G1_SCHEMA')
  for gate in (self._g2_enum,self._g3_limits,self._g5_format,self._g6_rounding,self._g7_null,self._g8_cross,self._g9_order):
   try: errors.extend(gate(output,bundle))
   except (KeyError,TypeError,IndexError,ValueError): errors.append('G1_SCHEMA_PARSE')
  if bundle is not None:
   try: errors.extend(self._g4_evidence(output,bundle))
   except (KeyError,TypeError,IndexError): errors.append('G4_EVIDENCE_PARSE')
  return _unique(errors)

 def _g2_enum(self,o,b):
  errors=[]; a=o['case_assessment']; root=o['root_cause_analysis']
  if any(x not in SECONDARY for x in a['secondary_issues']): errors.append('G2_ENUM_SECONDARY')
  if any(x['cause_code'] not in PRIMARY_CAUSE.values() for x in root['ranked_causes']): errors.append('G2_ENUM_CAUSE')
  if any(x['party_type'] not in {'platform','seller','logistics_provider'} for x in root['responsible_parties']): errors.append('G2_ENUM_PARTY')
  if any(x not in set(MAIN_ACTION.values())|{'review_seller_handoff','review_carrier_delay','verify_refund_completion','coordinate_multi_seller_case','verify_payment_allocation'} for x in o['resolution_actions']): errors.append('G2_ENUM_ACTION')
  return errors

 def _g3_limits(self,o,b):
  blocks=[o['affected_entities'],o['customer_context'],o['product_context'],o['root_cause_analysis'],o]
  return ['G3_ARRAY_LIMIT_'+k.upper() for k,n in LIMITS.items() for block in blocks if k in block and len(block[k])>n]

 def _g4_evidence(self,o,b):
  if not b.found:return [] if not o['evidence_ids'] else ['G4_EVIDENCE_NOT_FOUND']
  cause=o['root_cause_analysis']['ranked_causes'][0]['cause_code']
  valid={f'order:{b.order_id}',f'policy:{cause}'}|{f'item:{x.order_id}:{x.order_item_id}' for x in b.items}|{f'payment:{x.order_id}:{x.payment_sequential}' for x in b.payments}|{f'seller:{x.seller_id}' for x in b.items}
  errors=[]
  if any(x not in valid for x in o['evidence_ids']): errors.append('G4_EVIDENCE_NOT_FOUND')
  expected_sellers={f"seller:{x['party_id']}" for x in o['root_cause_analysis']['responsible_parties'] if x['party_type']=='seller'}
  actual_sellers={x for x in o['evidence_ids'] if x.startswith('seller:')}
  if actual_sellers!=expected_sellers: errors.append('G4_SELLER_EVIDENCE_RESPONSIBILITY')
  return errors

 def _g5_format(self,o,b): return ['G5_EVIDENCE_FORMAT'] if any(not EVIDENCE_RE.fullmatch(x) for x in o['evidence_ids']) else []

 def _g6_rounding(self,o,b):
  def walk(v):
   if isinstance(v,float):yield v
   elif isinstance(v,dict):
    for x in v.values():yield from walk(x)
   elif isinstance(v,list):
    for x in v:yield from walk(x)
  return ['G6_ROUNDING'] if any(round(x,2)!=x for x in walk(o)) else []

 def _g7_null(self,o,b):
  pr=o['payment_reconciliation']; no_items=not o['affected_entities']['item_ids']; fields=('item_total_brl','freight_total_brl','expected_total_brl','difference_brl','reconciled'); errors=[]
  if no_items and any(pr[x] is not None for x in fields):errors.append('G7_NULL_MISMATCH_NO_ITEM')
  if no_items and (o['affected_entities']['seller_ids'] or o['product_context']['product_ids'] or o['product_context']['category_names'] or o['delivery_analysis']['seller_handoff_analysis'] or o['delivery_analysis']['late_handoff_seller_ids']):errors.append('G7_NULL_MISMATCH_ARRAY')
  if not no_items and any(pr[x] is None for x in fields):errors.append('G7_NULL_MISMATCH_ITEM')
  return errors

 def _g8_cross(self,o,b):
  a=o['case_assessment']; primary=a['primary_issue']; refund=o['financial_resolution']['recommended_refund_brl']; errors=[]
  if (refund>0)!=(a['case_status']=='action_required'):errors.append('G8_STATUS_REFUND_MISMATCH')
  if not 0<=a['confidence']<=1:errors.append('G8_CONFIDENCE_RANGE')
  if o['root_cause_analysis']['ranked_causes'][0]['cause_code']!=PRIMARY_CAUSE[primary]:errors.append('G8_ROOT_CAUSE')
  if b and b.found:
   payment=round(sum(x.payment_value for x in b.payments),2); freight=round(sum(x.freight_value for x in b.items),2) if b.items else 0.0
   expected=payment if primary in {'canceled_order_paid','unavailable_order_paid'} else freight if primary.startswith('late_delivery_') else 0.0
   if refund!=expected:errors.append('G8_REFUND_VALUE')
   if any(x in set(b.sibling_order_ids) for x in o['affected_entities']['order_ids']):errors.append('G8_HISTORY_IN_AFFECTED')
   source_sellers=_unique(x.seller_id for x in b.items)[:3]
   if o['affected_entities']['seller_ids']!=source_sellers:errors.append('G8_SELLER_SOURCE_ORDER')
  return errors

 def _g9_order(self,o,b):
  a=o['case_assessment']; primary=a['primary_issue']; secondary=a['secondary_issues']; refund=o['financial_resolution']['recommended_refund_brl']; errors=[]
  if secondary!=[x for x in SECONDARY if x in secondary]:errors.append('G9_ORDER_SECONDARY')
  actions=[MAIN_ACTION[primary]]
  if primary=='late_delivery_seller':actions.append('review_seller_handoff')
  elif primary=='late_delivery_logistics':actions.append('review_carrier_delay')
  if refund>0:actions.append('verify_refund_completion')
  if 'multi_seller_order' in secondary:actions.append('coordinate_multi_seller_case')
  if 'split_payment' in secondary and primary!='valid_split_payment':actions.append('verify_payment_allocation')
  if o['resolution_actions']!=actions[:5]:errors.append('G9_ORDER_ACTION')
  if any(x['rank']!=i+1 for i,x in enumerate(o['root_cause_analysis']['ranked_causes'])):errors.append('G9_RANK_SEQUENCE')
  timestamps=[o['delivery_analysis'][x] for x in ('delivered_at','estimated_delivery_at','carrier_handoff_at')]+[x['shipping_limit_at'] for x in o['delivery_analysis']['seller_handoff_analysis']]
  if any(x is not None and not TIMESTAMP_RE.fullmatch(x) for x in timestamps):errors.append('G9_TIMESTAMP_FORMAT')
  if b and b.found:
   d=o['delivery_analysis']; order=b.order
   expected_var=_hours(order.order_delivered_customer_date,order.order_estimated_delivery_date) if order.order_delivered_customer_date and order.order_estimated_delivery_date else None
   if d['delivery_variance_hours']!=expected_var:errors.append('G8_DELIVERY_VARIANCE')
  return errors
