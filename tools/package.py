import re
import json
import zipfile
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from src.config import OUTPUT_DIR, LOG_DIR, BASE_DIR, LLM_MODEL

def get_git_commit_hash() -> str:
    try:
        res = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=BASE_DIR)
        if res.returncode == 0:
            return res.stdout.strip()
    except Exception:
        pass
    return "unknown"

def generate_metadata() -> Path:
    metadata_file = LOG_DIR / "metadata.json"
    data = {
        "repo_name": "K4-3HQN-Multi-Agent-A2A",
        "commit_hash": get_git_commit_hash(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "model_name": LLM_MODEL,
        "parameter_size": "<=10B",
        "framework": "LangGraph + Pydantic v2",
        "runtime": "Python 3.11/3.12",
        "policy_version": "EC_POLICY_V2",
        "system_design_version": "v1.0",
        "seats": {
            "M1": "Platform & Runtime",
            "M2": "Evidence I + Verifier",
            "M3": "Evidence II (Math)",
            "M4": "Policy Engine"
        }
    }
    with open(metadata_file, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(f"Generated metadata at {metadata_file}")
    return metadata_file

def package_submission(zip_output_path: Path = BASE_DIR / "submission.zip"):
    pattern = re.compile(r"^EC_0\d{2}\.json$")
    files = [f for f in OUTPUT_DIR.glob("*.json") if pattern.match(f.name)]
    
    print(f"Found {len(files)} matching JSON files in output/")
    if len(files) != 50:
        print(f"⚠️ Warning: Expected 50 files, but found {len(files)}.")

    with zipfile.ZipFile(zip_output_path, "w", zipfile.ZIP_DEFLATED) as zipf:
        for file in files:
            zipf.write(file, arcname=f"output/{file.name}")

    generate_metadata()
    print(f"📦 Successfully created submission package: {zip_output_path}")

if __name__ == "__main__":
    package_submission()
