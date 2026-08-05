import os
import json
import glob
from dotenv import load_dotenv

load_dotenv()

INPUT_DIR = "input"
OUTPUT_DIR = "output"

from agents import app

def process_case(case_data):
    initial_state = {"case_id": case_data["case_id"], "customer_request": case_data["customer_request"]}
    result = app.invoke(initial_state)
    
    # Format the final output schema
    final_output = {
        "case_id": result["case_id"],
        "case_assessment": result["case_assessment"],
        "affected_entities": result["affected_entities"],
        "customer_context": result["customer_context"],
        "product_context": result["product_context"],
        "delivery_analysis": result["delivery_analysis"],
        "payment_reconciliation": result["payment_reconciliation"],
        "root_cause_analysis": result["root_cause_analysis"],
        "evidence_ids": result["evidence_ids"],
        "financial_resolution": result["financial_resolution"],
        "resolution_actions": result["resolution_actions"]
    }
    return final_output, result.get("agent_steps", [])

def main():
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)
        
    trace_path = "trace.jsonl"
    # Clear trace file if it exists (only keep latest run)
    if os.path.exists(trace_path):
        os.remove(trace_path)
        
    input_files = sorted(glob.glob(os.path.join(INPUT_DIR, "*.json")))
    
    for file_path in input_files:
        with open(file_path, "r", encoding="utf-8") as f:
            case_data = json.load(f)
            
        case_id = case_data.get('case_id')
        print(f"Processing {case_id}...")
        
        # Process the case
        result, agent_steps = process_case(case_data)
        
        # Save output
        output_path = os.path.join(OUTPUT_DIR, os.path.basename(file_path))
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
            
        # Write trace
        trace_record = {
            "case_id": case_id,
            "status": "success",
            "output_file": output_path,
            "agent_steps": agent_steps
        }
        with open(trace_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(trace_record) + "\n")

if __name__ == "__main__":
    main()
