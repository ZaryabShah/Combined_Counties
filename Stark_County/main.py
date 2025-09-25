#!/usr/bin/env python3
"""
Integrated Pipeline with Delta Extraction + Catch-up Parsing
===========================================================

What it does each cycle:
  1) Run scraper -> PDFs in Cases_Data_FINAL/
  2) Extract ONLY new PDFs -> RAW_PDF_DATA/
  3) Parse:
       - all PDFs extracted this cycle, PLUS
       - any PDFs that were extracted earlier but never parsed (catch-up)

State is tracked per-PDF in pipeline_state.json, but also bootstrapped
from RAW_PDF_DATA and the parse output dir on first run so we don't redo work.

Quickstart (PowerShell):
  $env:GEMINI_API_KEY = "YOUR_REAL_KEY"
  .\\venv\\Scripts\\python.exe run_pipeline.py --max-cycles 1

Optional:
  --gemini-key "KEY"           (overrides env var)
  --no-catch-up-parse          (only parse truly new PDFs)
  --sleep-mins 30              (default 30)
  --max-cycles 0               (0 = run forever)
"""

import os
import re
import sys
import json
import glob
import time
import shutil
import argparse
import traceback
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Set, Tuple

# -------------------- Paths --------------------
PROJECT_ROOT = Path(__file__).resolve().parent
PDF_DIR               = PROJECT_ROOT / "Cases_Data_FINAL"
RAW_DATA_DIR          = PROJECT_ROOT / "RAW_PDF_DATA"
PARSED_OUTPUT_DEFAULT = PROJECT_ROOT / "ROBUST_GEMINI_RESULTS"
CASE_ORGANIZED_OUTPUT = PROJECT_ROOT / "CASE_ORGANIZED_RESULTS"
WORK_SUBSET_DIR       = PROJECT_ROOT / "WORK_SUBSET"
STATE_FILE_DEFAULT    = PROJECT_ROOT / "pipeline_state.json"
API_KEYS_STATE_FILE   = PROJECT_ROOT / "api_keys_state.json"

SETTLE_SECONDS_AFTER_SCRAPE = 5

# -------------------- API Key Pool --------------------
# Multiple Gemini API keys for automatic rotation when daily limits are reached
# 
# HOW TO ADD MORE API KEYS:
# 1. Get additional Gemini API keys from: https://ai.google.dev/
# 2. Add them to the API_KEY_POOL list below
# 3. OR use the command: python run_pipeline.py --add-api-key "AIzaSyD_YOUR_NEW_KEY"
#
# BENEFITS OF MULTIPLE KEYS:
# - Automatic failover when one key hits daily quota (usually 1000+ requests/day)
# - Continuous processing without manual intervention
# - Better throughput for large document sets
#
# MONITORING:
# - View status: python run_pipeline.py --show-api-status
# - Reset limits: python run_pipeline.py --reset-api-limits
#
API_KEY_POOL = [
    "AIzaSyD6Y5PnslnNp_yqWN46ddo-6NTl6QzeMio",
    "AIzaSyA7N2obG9KjjKAXjiim52tcAL_bn0yZIiA",
    "AIzaSyANR4kz39hJfEnxtksSEJYCdQXFXV4BBIc",
    "AIzaSyD_MaqZ-GaufdihgFu5_BB0XBb1uQC-470",
    "AIzaSyD-tPFp0VP0MulTg_op6KePLKpnuGrsRJo"
]

# -------------------- Logging -----------------
def log(msg: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)

def safe_name(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s)

def rel_pdf(p: Path) -> str:
    """Stable, forward-slash relative path under PDF_DIR for state storage."""
    try:
        rel = p.resolve().relative_to(PDF_DIR.resolve())
    except Exception:
        rel = p.name
    return str(rel).replace("\\", "/")

# -------------------- API Key Management --------------------
def load_api_keys_state() -> Dict:
    """Load API key usage state from file"""
    if API_KEYS_STATE_FILE.exists():
        try:
            return json.loads(API_KEYS_STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    
    # Initialize state for all API keys
    today = datetime.now().strftime("%Y-%m-%d")
    return {
        "current_key_index": 0,
        "last_reset_date": today,
        "key_states": {
            i: {
                "key": key[:20] + "..." if len(key) > 20 else key,  # Truncated for logging
                "usage_count": 0,
                "last_error": None,
                "is_exhausted": False,
                "last_used": None
            }
            for i, key in enumerate(API_KEY_POOL)
        }
    }

def save_api_keys_state(state: Dict) -> None:
    """Save API key usage state to file"""
    try:
        API_KEYS_STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
    except Exception as e:
        log(f"⚠️ Failed to save API keys state: {e}")

def reset_daily_limits_if_needed(state: Dict) -> bool:
    """Reset daily limits if a new day has started"""
    today = datetime.now().strftime("%Y-%m-%d")
    last_reset = state.get("last_reset_date", today)
    
    if today != last_reset:
        log(f"🔄 New day detected! Resetting API key daily limits from {last_reset} to {today}")
        
        # Reset all key states
        for key_index in state["key_states"]:
            state["key_states"][key_index]["usage_count"] = 0
            state["key_states"][key_index]["is_exhausted"] = False
            state["key_states"][key_index]["last_error"] = None
        
        state["last_reset_date"] = today
        state["current_key_index"] = 0  # Start from first key
        
        save_api_keys_state(state)
        return True
    
    return False

def get_next_available_api_key(api_key_override: str = None) -> tuple:
    """
    Get the next available API key from the pool.
    Returns: (api_key, key_index, state_dict)
    """
    # If an override key is provided, use it
    if api_key_override:
        log(f"Using override API key: {api_key_override[:20]}...")
        return api_key_override, -1, {}
    
    # Load current state
    state = load_api_keys_state()
    
    # Reset daily limits if needed
    reset_daily_limits_if_needed(state)
    
    # If no API keys configured, return None
    if not API_KEY_POOL:
        log("❌ No API keys configured in API_KEY_POOL")
        return None, -1, state
    
    # Find next available key starting from current index
    attempts = 0
    max_attempts = len(API_KEY_POOL)
    
    while attempts < max_attempts:
        current_index = state["current_key_index"]
        key_state = state["key_states"][current_index]
        
        if not key_state["is_exhausted"]:
            api_key = API_KEY_POOL[current_index]
            log(f"Using API key #{current_index + 1}/{len(API_KEY_POOL)} (used {key_state['usage_count']} times today)")
            return api_key, current_index, state
        
        # Move to next key
        state["current_key_index"] = (current_index + 1) % len(API_KEY_POOL)
        attempts += 1
    
    # All keys are exhausted
    log("❌ All API keys have reached their daily limits!")
    log("💡 Suggestion: Wait for daily limits to reset or add more API keys to API_KEY_POOL")
    return None, -1, state

def mark_api_key_exhausted(key_index: int, error_message: str = None) -> None:
    """Mark an API key as exhausted due to quota limits"""
    if key_index < 0:  # Override key, don't track
        return
    
    state = load_api_keys_state()
    
    if key_index in state["key_states"]:
        state["key_states"][key_index]["is_exhausted"] = True
        state["key_states"][key_index]["last_error"] = error_message
        
        log(f"🚫 API key #{key_index + 1} marked as exhausted: {error_message}")
        
        # Move to next key
        state["current_key_index"] = (key_index + 1) % len(API_KEY_POOL)
        
        save_api_keys_state(state)

def increment_api_key_usage(key_index: int) -> None:
    """Increment usage count for an API key"""
    if key_index < 0:  # Override key, don't track
        return
    
    state = load_api_keys_state()
    
    if key_index in state["key_states"]:
        state["key_states"][key_index]["usage_count"] += 1
        state["key_states"][key_index]["last_used"] = datetime.now().isoformat()
        save_api_keys_state(state)

def log_api_keys_status() -> None:
    """Log current status of all API keys"""
    state = load_api_keys_state()
    
    log("📊 API Keys Status:")
    for i, key_state in state["key_states"].items():
        status = "🚫 EXHAUSTED" if key_state["is_exhausted"] else "✅ AVAILABLE"
        current = "👈 CURRENT" if i == state["current_key_index"] else ""
        log(f"   Key #{int(i) + 1}: {status} | Used: {key_state['usage_count']} times | {key_state['key']} {current}")
    
    total_available = sum(1 for ks in state["key_states"].values() if not ks["is_exhausted"])
    log(f"   Total available keys: {total_available}/{len(API_KEY_POOL)}")
def load_state(path: Path) -> Dict:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            # Ensure all required fields exist
            if "html_parsed" not in data:
                data["html_parsed"] = []
            return data
        except Exception:
            pass
    return {"extracted_pdfs": [], "parsed_pdfs": [], "html_parsed": [], "last_run": None}

def save_state(path: Path, extracted: Set[str], parsed: Set[str], html_parsed: Set[str] = None) -> None:
    payload = {
        "extracted_pdfs": sorted(extracted),
        "parsed_pdfs": sorted(parsed),
        "html_parsed": sorted(html_parsed or set()),
        "last_run": datetime.now().isoformat(timespec="seconds"),
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

# -------------------- Discovery --------------
def enumerate_pdfs(pdf_root: Path) -> List[Path]:
    if not pdf_root.exists():
        return []
    return sorted(pdf_root.rglob("*.pdf"))

def scan_raw_names(raw_root: Path) -> Set[str]:
    """Collect lowercase names/stems present in RAW_PDF_DATA (to infer extracted)."""
    names: Set[str] = set()
    if not raw_root.exists():
        return names
    try:
        for p in raw_root.iterdir():
            names.add(p.name.lower()); names.add(p.stem.lower())
    except Exception:
        pass
    try:
        for p in raw_root.rglob("*"):
            nm = p.name.lower()
            names.add(nm); names.add(p.stem.lower())
    except Exception:
        pass
    return names

def scan_parsed_jsons(parsed_root: Path) -> Set[str]:
    """
    Return a set of *pdf stems* that appear to be parsed already.
    We consider any .json whose filename contains the PDF stem (case-insensitive).
    Searches widely to be robust to folder layouts (e.g., .../JSON_RESULTS/*.json).
    """
    stems: Set[str] = set()
    if not parsed_root.exists():
        return stems
    for p in parsed_root.rglob("*.json"):
        nm = p.name.lower()
        # Keep the whole filename for substring match later; we’ll compare against stems.
        stems.add(nm)
    return stems

def bootstrap_extracted(state: Dict, pdfs: List[Path], raw_root: Path) -> Set[str]:
    extracted = set(state.get("extracted_pdfs", []))
    if extracted:
        return extracted
    raw_names = scan_raw_names(raw_root)
    if not raw_names:
        return extracted
    count = 0
    for pdf in pdfs:
        stem = pdf.stem.lower()
        if any(stem in nm for nm in raw_names):
            extracted.add(rel_pdf(pdf)); count += 1
    if count:
        log(f"Bootstrapped {count} already-extracted PDF(s) from RAW_PDF_DATA.")
    return extracted

def bootstrap_parsed(state: Dict, pdfs: List[Path], parsed_root: Path) -> Set[str]:
    parsed = set(state.get("parsed_pdfs", []))
    if parsed:
        return parsed
    json_names = scan_parsed_jsons(parsed_root)
    if not json_names:
        return parsed
    count = 0
    for pdf in pdfs:
        stem = pdf.stem.lower()
        if any(stem in nm for nm in json_names):
            parsed.add(rel_pdf(pdf)); count += 1
    if count:
        log(f"Bootstrapped {count} already-parsed PDF(s) from parsed output.")
    return parsed

# -------------------- Scraper ---------------
def run_scraper(target_date: str, email: str, password: str) -> None:
    log("Importing scraper_FINAL.py...")
    import scraper_FINAL as scraper
    # Best-effort override
    for k, v in (("EMAIL", email), ("PASSWORD", password), ("TARGET_DATE", target_date)):
        if v:
            try: setattr(scraper, k, v)
            except Exception: pass
    log(f"Scraper config -> email={getattr(scraper,'EMAIL','[unset]')}, date={getattr(scraper,'TARGET_DATE','[unset]')}")
    log("Running scraper… (this may open a browser window)")
    scraper.main()

# -------------------- Extractor (subset) ----
def run_extractor_subset(allowed_pdfs: List[Path], raw_dir: Path) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    log("Importing raw_text.py...")
    import raw_text
    if not hasattr(raw_text, "PDFRawExtractor"):
        raise RuntimeError("raw_text.py must define class PDFRawExtractor")
    allowed_set = {str(p.resolve()) for p in allowed_pdfs}
    class PDFRawExtractorSubset(raw_text.PDFRawExtractor):
        def __init__(self):
            super().__init__()
            self.raw_data_dir = str(raw_dir)
        def find_all_pdfs(self):
            return sorted(allowed_set)
    extractor = PDFRawExtractorSubset()
    log(f"Running raw text extractor on {len(allowed_pdfs)} PDF(s)…")
    extractor.extract_all_pdfs()
    log(f"Raw text saved under: {extractor.raw_data_dir}")

# -------------------- Parser (subset) -------
def find_raw_dirs_for_pdf(pdf_path: Path, raw_root: Path) -> List[Path]:
    stem = pdf_path.stem.lower()
    hits: List[Path] = []
    if not raw_root.exists():
        return hits
    for p in raw_root.iterdir():
        if stem in p.name.lower():
            hits.append(p)
    if not hits:
        for p in raw_root.rglob("*"):
            if stem in p.name.lower():
                hits.append(p)
    uniq: List[Path] = []
    seen = set()
    for p in hits:
        cand = p if p.is_dir() else p.parent
        if cand not in seen:
            seen.add(cand); uniq.append(cand)
    return uniq

def build_staging(raw_root: Path, subset_pdfs: List[Path], staging_root: Path) -> Path:
    tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    staging_dir = staging_root / f"raw_subset_{tag}"
    staging_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    for pdf in subset_pdfs:
        cands = find_raw_dirs_for_pdf(pdf, raw_root)
        if not cands:
            log(f"  ⚠ No raw dir found for: {pdf.name}")
            continue
        for cand in cands:
            dest = staging_dir / safe_name(cand.name)
            if cand.is_dir():
                if dest.exists(): shutil.rmtree(dest)
                shutil.copytree(cand, dest); copied += 1
            else:
                d = staging_dir / safe_name(cand.stem); d.mkdir(exist_ok=True)
                shutil.copy2(cand, d / cand.name); copied += 1
    log(f"Staging subset for parsing: {copied} item(s) -> {staging_dir}")
    return staging_dir

def run_parser_on_dir(input_dir: Path, output_dir: Path, api_key_override: str | None) -> None:
    log("Importing Parser.py...")
    try:
        import Parser
    except ModuleNotFoundError as e:
        if "google" in str(e):
            raise SystemExit("Missing dependency: google-generativeai. Install: pip install --upgrade google-generativeai")
        raise
    if not hasattr(Parser, "RobustDocumentProcessor"):
        raise RuntimeError("Parser.py must define class RobustDocumentProcessor")
    
    # Get API key using rotation system
    api_key, key_index, key_state = get_next_available_api_key(api_key_override)
    
    if not api_key:
        raise SystemExit("❌ No available API keys! All keys have reached daily limits or no keys configured.")
    
    # Log API keys status
    log_api_keys_status()
    
    # Create processor with error handling and key rotation
    max_retries = len(API_KEY_POOL) if not api_key_override else 1
    retry_count = 0
    
    while retry_count < max_retries:
        try:
            proc = Parser.RobustDocumentProcessor(api_key)
            output_dir.mkdir(parents=True, exist_ok=True)
            log(f"Parsing documents from {input_dir} -> {output_dir}")
            
            # Patch the processor to handle quota errors
            original_make_request = proc.parser._make_robust_api_request if hasattr(proc, 'parser') else None
            
            def quota_aware_request(content, folder_name):
                try:
                    # Increment usage count before making request
                    increment_api_key_usage(key_index)
                    
                    if original_make_request:
                        result = original_make_request(content, folder_name)
                        return result
                    else:
                        # Fallback to basic parsing if method not available
                        return {"error": "API request method not found"}
                        
                except Exception as e:
                    error_str = str(e).lower()
                    
                    # Check for quota/limit errors
                    if any(quota_keyword in error_str for quota_keyword in [
                        "quota exceeded", "resource exhausted", "rate limit", 
                        "daily limit", "usage limit", "429", "quota_exceeded"
                    ]):
                        log(f"🚫 API quota exceeded for key #{key_index + 1}: {e}")
                        mark_api_key_exhausted(key_index, str(e))
                        raise Exception(f"QUOTA_EXCEEDED: {e}")
                    
                    # Re-raise other errors
                    raise e
            
            # Monkey patch if possible
            if hasattr(proc, 'parser') and hasattr(proc.parser, '_make_robust_api_request'):
                proc.parser._make_robust_api_request = quota_aware_request
            
            # Run the processing
            proc.process_all_documents(str(input_dir), str(output_dir))
            
            # If we get here, processing was successful
            log(f"✅ Processing completed successfully with API key #{key_index + 1}")
            return
            
        except Exception as e:
            error_str = str(e)
            
            # Check if this is a quota error
            if "QUOTA_EXCEEDED" in error_str or any(quota_keyword in error_str.lower() for quota_keyword in [
                "quota exceeded", "resource exhausted", "rate limit", 
                "daily limit", "usage limit", "429"
            ]):
                log(f"💫 Quota exceeded for key #{key_index + 1}, trying next key...")
                
                # Mark current key as exhausted
                mark_api_key_exhausted(key_index, error_str)
                
                # Get next available key
                api_key, key_index, key_state = get_next_available_api_key()
                
                if not api_key:
                    raise SystemExit("❌ All API keys exhausted! Processing cannot continue.")
                
                retry_count += 1
                log(f"🔄 Retrying with API key #{key_index + 1} (attempt {retry_count + 1}/{max_retries})")
                continue
            else:
                # Non-quota error, don't retry
                log(f"❌ Non-quota error occurred: {e}")
                raise e
    
    # If we exhausted all retries
    raise SystemExit(f"❌ Failed to process documents after trying {max_retries} API key(s)")

# -------------------- HTML Parser ---------------
def extract_case_number_from_html(html_path: Path) -> str:
    """Extract case number from HTML filename"""
    name = html_path.stem
    if "_details" in name:
        return name.replace("_details", "")
    return name.split("_")[0] if "_" in name else name

def find_html_files_for_cases() -> Dict[str, Path]:
    """Find all HTML files in case folders and map them by case number"""
    html_files = {}
    if not PDF_DIR.exists():
        return html_files
    
    for case_folder in PDF_DIR.iterdir():
        if case_folder.is_dir():
            case_number = case_folder.name
            for html_file in case_folder.glob("*.html"):
                html_files[case_number] = html_file
                break  # Take the first HTML file found
    
    return html_files

def run_html_parser_for_case(html_path: Path, output_case_dir: Path) -> bool:
    """Parse a single HTML file and save results in the case directory"""
    try:
        log(f"Parsing HTML for case: {html_path.name}")
        
        # Import the HTML parser
        import html_parser
        
        # Create parser instance
        parser = html_parser.CourtCaseHTMLParser()
        
        # Parse the HTML file
        extracted_data = parser.parse_html_file(str(html_path))
        
        if 'error' in extracted_data:
            log(f"❌ Error parsing HTML {html_path.name}: {extracted_data['error']}")
            return False
        
        # Create output files in the case directory
        case_number = extract_case_number_from_html(html_path)
        json_output = output_case_dir / f"{case_number}_html_parsed.json"
        csv_output = output_case_dir / f"{case_number}_html_parsed.csv"
        
        # Save the parsed data
        parser.save_to_json(str(json_output))
        parser.save_to_csv(str(csv_output))
        
        log(f"✅ HTML parsed successfully: {json_output.name}")
        return True
        
    except Exception as e:
        log(f"❌ Failed to parse HTML {html_path.name}: {e}")
        return False

def run_html_parser_batch(html_files: Dict[str, Path], base_output_dir: Path) -> int:
    """Parse multiple HTML files and organize by case"""
    parsed_count = 0
    
    for case_number, html_path in html_files.items():
        case_output_dir = base_output_dir / case_number
        case_output_dir.mkdir(parents=True, exist_ok=True)
        
        if run_html_parser_for_case(html_path, case_output_dir):
            parsed_count += 1
    
    return parsed_count

# -------------------- Case Organization --------
def extract_case_number_from_filename(filename: str) -> str:
    """Extract case number from various filename patterns"""
    # Handle patterns like: 2025CV01932_document_row3_20250918_201519_20250918_203119.json
    # or: 2025CV01932_document_row3_20250918_201519.pdf
    name = filename.replace(".json", "").replace(".pdf", "")
    
    # Look for case number pattern at the start
    import re
    case_match = re.match(r'^(\d{4}CV\d{5})', name)
    if case_match:
        return case_match.group(1)
    
    # Fallback: take first part before underscore
    return name.split('_')[0] if '_' in name else name

def organize_parsed_results_by_case(source_dir: Path, target_organized_dir: Path) -> None:
    """Reorganize parsed results into case-specific folders"""
    if not source_dir.exists():
        log(f"Source directory doesn't exist: {source_dir}")
        return
    
    log(f"Organizing parsed results from {source_dir} -> {target_organized_dir}")
    
    # Create target directory
    target_organized_dir.mkdir(parents=True, exist_ok=True)
    
    # Find JSON results directory
    json_results_dir = source_dir / "JSON_RESULTS"
    if not json_results_dir.exists():
        log("No JSON_RESULTS directory found to organize")
        return
    
    organized_count = 0
    
    # Process each JSON file
    for json_file in json_results_dir.glob("*.json"):
        case_number = extract_case_number_from_filename(json_file.name)
        
        # Create case-specific directory
        case_dir = target_organized_dir / case_number / "PDF_PARSED"
        case_dir.mkdir(parents=True, exist_ok=True)
        
        # Copy the JSON file
        target_file = case_dir / json_file.name
        if not target_file.exists():
            shutil.copy2(json_file, target_file)
            organized_count += 1
    
    # Also copy the summary file if it exists
    for summary_file in source_dir.glob("ROBUST_GEMINI_SUMMARY_*.json"):
        target_summary = target_organized_dir / "PIPELINE_SUMMARY" / summary_file.name
        target_summary.parent.mkdir(parents=True, exist_ok=True)
        if not target_summary.exists():
            shutil.copy2(summary_file, target_summary)
    
    log(f"Organized {organized_count} JSON files into case-specific folders")

# -------------------- API Key Utilities --------------------
def add_api_key_to_pool(new_api_key: str) -> None:
    """Add a new API key to the rotation pool"""
    global API_KEY_POOL
    
    if new_api_key in API_KEY_POOL:
        log(f"🔑 API key already exists in pool: {new_api_key[:20]}...")
        return
    
    API_KEY_POOL.append(new_api_key)
    log(f"✅ Added new API key to pool: {new_api_key[:20]}... (Total: {len(API_KEY_POOL)} keys)")
    
    # Update the state file to include the new key
    state = load_api_keys_state()
    new_index = len(API_KEY_POOL) - 1
    state["key_states"][new_index] = {
        "key": new_api_key[:20] + "..." if len(new_api_key) > 20 else new_api_key,
        "usage_count": 0,
        "last_error": None,
        "is_exhausted": False,
        "last_used": None
    }
    save_api_keys_state(state)
    
    log_api_keys_status()

def reset_all_api_limits() -> None:
    """Reset daily limits for all API keys"""
    state = load_api_keys_state()
    
    reset_count = 0
    for key_index in state["key_states"]:
        if state["key_states"][key_index]["is_exhausted"]:
            reset_count += 1
        
        state["key_states"][key_index]["usage_count"] = 0
        state["key_states"][key_index]["is_exhausted"] = False
        state["key_states"][key_index]["last_error"] = None
    
    state["current_key_index"] = 0
    state["last_reset_date"] = datetime.now().strftime("%Y-%m-%d")
    
    save_api_keys_state(state)
    
    log(f"🔄 Reset daily limits for all API keys (freed {reset_count} exhausted keys)")
    log_api_keys_status()

# -------------------- One cycle ------------
def run_one_cycle(args, state_path: Path) -> None:
    # Display API key status at start of cycle
    log("🔑 Checking API key pool status...")
    log_api_keys_status()
    
    # Scraper
    if not args.skip_scrape:
        run_scraper(args.date or os.environ.get("STARK_CJIS_DATE"),
                    args.email or os.environ.get("STARK_CJIS_EMAIL"),
                    args.password or os.environ.get("STARK_CJIS_PASSWORD"))
        time.sleep(SETTLE_SECONDS_AFTER_SCRAPE)
    else:
        log("Skipping scraping stage.")

    # Current PDFs
    pdfs_now = enumerate_pdfs(PDF_DIR)
    log(f"Detected {len(pdfs_now)} PDF(s) in {PDF_DIR}.")

    # State + bootstrap
    state = load_state(state_path)
    extracted = set(state.get("extracted_pdfs", []))
    parsed    = set(state.get("parsed_pdfs", []))
    html_parsed = set(state.get("html_parsed", []))  # New: track HTML parsing
    extracted = bootstrap_extracted(state, pdfs_now, RAW_DATA_DIR) or extracted
    parsed    = bootstrap_parsed(state, pdfs_now, Path(args.parsed_output_dir).resolve() if args.parsed_output_dir else PARSED_OUTPUT_DEFAULT) or parsed

    # Compute deltas
    rel_map = {rel_pdf(p): p for p in pdfs_now}
    to_extract_rel = [r for r in rel_map if r not in extracted]
    to_extract = [rel_map[r] for r in to_extract_rel]

    # Catch-up set: already extracted but not parsed
    already_extracted_rel = [r for r in rel_map if r in extracted]
    catch_up_rel = [r for r in already_extracted_rel if r not in parsed] if args.catch_up_parse else []
    catch_up = [rel_map[r] for r in catch_up_rel]

    log(f"New PDFs to extract: {len(to_extract)}. Catch-up to parse: {len(catch_up)}.")

    # Extract only new ones
    if to_extract and not args.skip_extract:
        run_extractor_subset(to_extract, RAW_DATA_DIR)
        # Confirm extraction by checking RAW dir names
        raw_names = scan_raw_names(RAW_DATA_DIR)
        newly_extracted = {r for r in to_extract_rel if any(rel_map[r].stem.lower() in nm for nm in raw_names)}
        extracted |= newly_extracted
        if len(newly_extracted) < len(to_extract):
            log(f"⚠ {len(to_extract) - len(newly_extracted)} PDF(s) did not appear in RAW_PDF_DATA after extraction.")
    else:
        if to_extract and args.skip_extract:
            log("NOTE: skip-extract was set but there are new PDFs.")
        log("Extraction stage complete (or nothing to do).")

    # Build parse list = newly extracted + catch-up (dedup)
    to_parse_rel = sorted(set([r for r in rel_map if r in extracted and r not in parsed] if args.catch_up_parse else to_extract_rel))
    to_parse = [rel_map[r] for r in to_parse_rel]

    # PDF Parsing
    if to_parse and not args.skip_parse:
        staging_dir = build_staging(RAW_DATA_DIR, to_parse, WORK_SUBSET_DIR)
        if any(staging_dir.iterdir()):
            run_parser_on_dir(staging_dir,
                              Path(args.parsed_output_dir).resolve() if args.parsed_output_dir else PARSED_OUTPUT_DEFAULT,
                              api_key_override=args.gemini_key)
            # After parsing, rescan parsed outputs to confirm
            json_names = scan_parsed_jsons(Path(args.parsed_output_dir).resolve() if args.parsed_output_dir else PARSED_OUTPUT_DEFAULT)
            newly_parsed = {r for r in to_parse_rel if any(rel_map[r].stem.lower() in nm for nm in json_names)}
            parsed |= newly_parsed
            if len(newly_parsed) < len(to_parse):
                log(f"⚠ {len(to_parse) - len(newly_parsed)} PDF(s) appear unparsed after run (check logs).")
        else:
            log("Nothing staged for parsing (skipping).")
    else:
        if to_parse and args.skip_parse:
            log("NOTE: skip-parse was set but items need parsing.")
        log("PDF parsing stage complete (or nothing to do).")

    # HTML Parsing Stage
    if not args.skip_html:
        log("Starting HTML parsing stage...")
        html_files = find_html_files_for_cases()
        
        if html_files:
            # Determine which HTML files need parsing
            html_to_parse = {}
            for case_number, html_path in html_files.items():
                html_rel_path = str(html_path.relative_to(PDF_DIR))
                if html_rel_path not in html_parsed:
                    html_to_parse[case_number] = html_path
            
            log(f"Found {len(html_files)} HTML file(s), {len(html_to_parse)} need parsing.")
            
            if html_to_parse:
                # Parse HTML files into case-organized structure
                parsed_html_count = run_html_parser_batch(html_to_parse, CASE_ORGANIZED_OUTPUT)
                
                # Update tracking
                for case_number, html_path in html_to_parse.items():
                    html_rel_path = str(html_path.relative_to(PDF_DIR))
                    html_parsed.add(html_rel_path)
                
                log(f"✅ Parsed {parsed_html_count} HTML file(s)")
            else:
                log("All HTML files already parsed.")
        else:
            log("No HTML files found for parsing.")
    else:
        log("Skipping HTML parsing stage.")

    # Case Organization Stage - Move PDF parsed results to case-organized structure
    if not args.skip_organize:
        log("Organizing parsed results by case...")
        organize_parsed_results_by_case(
            Path(args.parsed_output_dir).resolve() if args.parsed_output_dir else PARSED_OUTPUT_DEFAULT,
            CASE_ORGANIZED_OUTPUT
        )
    else:
        log("Skipping case organization stage.")

    # Save updated state
    updated_state = {
        "extracted_pdfs": sorted(extracted),
        "parsed_pdfs": sorted(parsed),
        "html_parsed": sorted(html_parsed),
        "last_run": datetime.now().isoformat(timespec="seconds"),
    }
    state_path.write_text(json.dumps(updated_state, indent=2), encoding="utf-8")
    
    log(f"Totals now -> Extracted PDFs: {len(extracted)}, Parsed PDFs: {len(parsed)}, HTML Parsed: {len(html_parsed)}")
    
    # Display final organized structure
    if CASE_ORGANIZED_OUTPUT.exists():
        case_folders = [f for f in CASE_ORGANIZED_OUTPUT.iterdir() if f.is_dir() and f.name.startswith("2025CV")]
        log(f"📁 Case-organized results: {len(case_folders)} case folder(s) in {CASE_ORGANIZED_OUTPUT}")

# -------------------- CLI / Main loop -------
def main():
    p = argparse.ArgumentParser(description="Scrape -> Extract new -> Parse new + unparsed (catch-up) -> HTML Parse -> Organize by case.")
    p.add_argument("--sleep-mins", type=int, default=30, help="Minutes to sleep between cycles (default 30)")
    p.add_argument("--max-cycles", type=int, default=0, help="0 = infinite (default). Use 1 to run once.")
    p.add_argument("--parsed-output-dir", type=str, help="Parser output dir (default ROBUST_GEMINI_RESULTS)")
    p.add_argument("--state-file", type=str, default=str(STATE_FILE_DEFAULT), help="Progress file (default pipeline_state.json)")
    p.add_argument("--gemini-key", type=str, help="Gemini API key (overrides pool rotation)")
    p.add_argument("--add-api-key", type=str, help="Add an API key to the rotation pool")
    p.add_argument("--show-api-status", action="store_true", help="Show current API key pool status and exit")
    p.add_argument("--reset-api-limits", action="store_true", help="Reset all API key daily limits and exit")
    p.add_argument("--no-catch-up-parse", action="store_true", help="Do NOT parse previously extracted-but-unparsed PDFs")

    # optional controls
    p.add_argument("--skip-scrape", action="store_true", help="Skip web scraping stage")
    p.add_argument("--skip-extract", action="store_true", help="Skip PDF text extraction stage")
    p.add_argument("--skip-parse", action="store_true", help="Skip PDF AI parsing stage")
    p.add_argument("--skip-html", action="store_true", help="Skip HTML parsing stage")
    p.add_argument("--skip-organize", action="store_true", help="Skip case organization stage")
    p.add_argument("--email", help="Override scraper email")
    p.add_argument("--password", help="Override scraper password")
    p.add_argument("--date", help="Override scraper date MM/DD/YYYY")

    args = p.parse_args()
    
    # Handle special commands
    if args.add_api_key:
        add_api_key_to_pool(args.add_api_key)
        return
    
    if args.show_api_status:
        log_api_keys_status()
        return
    
    if args.reset_api_limits:
        reset_all_api_limits()
        return
    
    args.catch_up_parse = not args.no_catch_up_parse
    state_path = Path(args.state_file)

    cycles = 0
    try:
        while True:
            cycles += 1
            log("="*56)
            log(f"Cycle {cycles} start")
            try:
                run_one_cycle(args, state_path)
                log(f"Cycle {cycles} done.")
            except SystemExit:
                raise
            except Exception as e:
                log(f"Fatal error in cycle {cycles}: {e}")
                traceback.print_exc()

            if args.max_cycles and cycles >= args.max_cycles:
                log("Reached max cycles. Exiting.")
                break

            mins = max(1, int(args.sleep_mins))
            log(f"Sleeping {mins} minute(s) before next cycle…")
            time.sleep(mins * 60)

    except KeyboardInterrupt:
        log("Interrupted by user. Goodbye!")

if __name__ == "__main__":
    main()
