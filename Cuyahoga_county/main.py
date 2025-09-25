#!/usr/bin/env python3
"""
Cuyahoga County Master Pipeline
===============================

Complete automated pipeline that integrates all components:
1. Live Parser - Gets current available cases
2. Downloader - Downloads ZIP files for cases  
3. ZIP Extractor - Extracts PDFs from ZIP files
4. AI Parser - Parses PDF content with Gemini AI
5. Output Manager - Combines all data into unified case records

Features:
- Complete pipeline automation with checkpointing
- Resume capability from any interruption
- Continuous monitoring with 30-minute intervals
- Robust error handling and logging
- Structured output with all case data unified
- State tracking for each case through all stages
"""

import os
import sys
import json
import time
import logging
import traceback
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, asdict
from pathlib import Path

# Configure comprehensive logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('cuyahoga_master_pipeline.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

@dataclass
class CaseRecord:
    """Complete case record with all pipeline stages"""
    # Live submission data
    submission_id: str
    submission_title: str
    submission_date: str
    submission_category: str
    submission_status: str
    download_documents: str
    
    # Pipeline status
    discovered_at: str
    pipeline_stage: str = "discovered"  # discovered, downloading, downloaded, extracting, extracted, parsing, parsed, completed
    
    # Download status
    zip_downloaded: bool = False
    zip_file_path: Optional[str] = None
    download_attempted_at: Optional[str] = None
    download_completed_at: Optional[str] = None
    
    # Extraction status
    pdfs_extracted: bool = False
    extracted_folder_path: Optional[str] = None
    pdf_files: List[str] = None
    extraction_attempted_at: Optional[str] = None
    extraction_completed_at: Optional[str] = None
    
    # Parsing status
    ai_parsed: bool = False
    parsed_data: Optional[Dict[str, Any]] = None
    parsing_attempted_at: Optional[str] = None
    parsing_completed_at: Optional[str] = None
    
    # Output status
    unified_output_created: bool = False
    unified_output_path: Optional[str] = None
    
    # Error tracking
    errors: List[str] = None
    last_error: Optional[str] = None
    retry_count: int = 0
    
    def __post_init__(self):
        if self.pdf_files is None:
            self.pdf_files = []
        if self.errors is None:
            self.errors = []

class CaseStateManager:
    """Manages case states and checkpoint persistence"""
    
    def __init__(self, checkpoint_dir: str):
        self.checkpoint_dir = checkpoint_dir
        self.cases_checkpoint_file = os.path.join(checkpoint_dir, "pipeline_cases_state.json")
        self.pipeline_checkpoint_file = os.path.join(checkpoint_dir, "pipeline_master_state.json")
        
        os.makedirs(checkpoint_dir, exist_ok=True)
        
        self.cases: Dict[str, CaseRecord] = {}
        self.pipeline_state = {
            "last_run": None,
            "total_runs": 0,
            "last_successful_run": None,
            "discovered_cases": 0,
            "completed_cases": 0,
            "failed_cases": 0
        }
        
        self.load_checkpoints()
    
    def load_checkpoints(self):
        """Load existing checkpoints"""
        # Load cases
        if os.path.exists(self.cases_checkpoint_file):
            try:
                with open(self.cases_checkpoint_file, 'r', encoding='utf-8') as f:
                    cases_data = json.load(f)
                    
                for case_id, case_data in cases_data.items():
                    self.cases[case_id] = CaseRecord(**case_data)
                    
                logger.info(f"Loaded {len(self.cases)} cases from checkpoint")
            except Exception as e:
                logger.error(f"Failed to load cases checkpoint: {e}")
        
        # Load pipeline state
        if os.path.exists(self.pipeline_checkpoint_file):
            try:
                with open(self.pipeline_checkpoint_file, 'r', encoding='utf-8') as f:
                    self.pipeline_state.update(json.load(f))
                logger.info(f"Loaded pipeline state checkpoint")
            except Exception as e:
                logger.error(f"Failed to load pipeline state: {e}")
    
    def save_checkpoints(self):
        """Save current state to checkpoints"""
        try:
            # Save cases
            cases_data = {}
            for case_id, case_record in self.cases.items():
                cases_data[case_id] = asdict(case_record)
            
            with open(self.cases_checkpoint_file, 'w', encoding='utf-8') as f:
                json.dump(cases_data, f, indent=2, ensure_ascii=False)
            
            # Save pipeline state
            with open(self.pipeline_checkpoint_file, 'w', encoding='utf-8') as f:
                json.dump(self.pipeline_state, f, indent=2)
                
            logger.debug("Checkpoints saved successfully")
        except Exception as e:
            logger.error(f"Failed to save checkpoints: {e}")
    
    def add_case(self, submission_data: Dict[str, Any]) -> CaseRecord:
        """Add or update a case"""
        case_id = submission_data['submission_id']
        
        if case_id in self.cases:
            # Update existing case with new submission data
            case = self.cases[case_id]
            case.submission_title = submission_data.get('submission_title', case.submission_title)
            case.submission_date = submission_data.get('submission_date', case.submission_date)
            case.submission_category = submission_data.get('submission_category', case.submission_category)
            case.submission_status = submission_data.get('submission_status', case.submission_status)
            case.download_documents = submission_data.get('download_documents', case.download_documents)
        else:
            # Create new case
            case = CaseRecord(
                submission_id=case_id,
                submission_title=submission_data.get('submission_title', ''),
                submission_date=submission_data.get('submission_date', ''),
                submission_category=submission_data.get('submission_category', ''),
                submission_status=submission_data.get('submission_status', ''),
                download_documents=submission_data.get('download_documents', ''),
                discovered_at=datetime.now().isoformat()
            )
            self.cases[case_id] = case
            self.pipeline_state['discovered_cases'] += 1
        
        return case
    
    def update_case_stage(self, case_id: str, stage: str, **kwargs):
        """Update case pipeline stage and additional data"""
        if case_id in self.cases:
            case = self.cases[case_id]
            case.pipeline_stage = stage
            
            # Update additional fields
            for key, value in kwargs.items():
                if hasattr(case, key):
                    setattr(case, key, value)
        
        self.save_checkpoints()
    
    def add_case_error(self, case_id: str, error: str):
        """Add error to case"""
        if case_id in self.cases:
            case = self.cases[case_id]
            case.errors.append(f"{datetime.now().isoformat()}: {error}")
            case.last_error = error
            case.retry_count += 1
        
        self.save_checkpoints()
    
    def get_cases_by_stage(self, stage: str) -> List[CaseRecord]:
        """Get all cases at a specific pipeline stage"""
        return [case for case in self.cases.values() if case.pipeline_stage == stage]
    
    def get_pending_cases(self) -> List[CaseRecord]:
        """Get cases that need processing"""
        pending_stages = ["discovered", "downloading", "downloaded", "extracting", "extracted", "parsing"]
        return [case for case in self.cases.values() if case.pipeline_stage in pending_stages]

class CuyahogaMasterPipeline:
    """Master pipeline orchestrator"""
    
    def __init__(self, base_dir: str = None):
        self.base_dir = base_dir or os.getcwd()
        
        # Import configuration
        try:
            import pipeline_config as config
            self.proxy = config.PROXY_SERVER
            self.gemini_api_keys = config.GEMINI_API_KEYS
            self.monitoring_interval = config.MONITORING_INTERVAL_MINUTES * 60
            self.max_retries_browser = config.MAX_RETRIES_BROWSER
        except ImportError:
            logger.warning("Configuration file not found, using defaults")
            self.proxy = "us-pr.oxylabs.io:10001"
            self.gemini_api_keys = ["AIzaSyD6Y5PnslnNp_yqWN46ddo-6NTl6QzeMio",
                                    "AIzaSyA7N2obG9KjjKAXjiim52tcAL_bn0yZIiA",
                                    "AIzaSyANR4kz39hJfEnxtksSEJYCdQXFXV4BBIc",
                                    "AIzaSyD_MaqZ-GaufdihgFu5_BB0XBb1uQC-470",
                                    "AIzaSyD-tPFp0VP0MulTg_op6KePLKpnuGrsRJo"]
            self.monitoring_interval = 30 * 60
            self.max_retries_browser = 3
        
        # Directory structure
        self.zip_files_dir = os.path.join(self.base_dir, "ZIP_FILES1")
        self.extracted_data_dir = os.path.join(self.base_dir, "EXTRACTED_DATA1")
        self.pipeline_data_dir = os.path.join(self.base_dir, "PIPELINE_DATA1")
        self.unified_output_dir = os.path.join(self.base_dir, "UNIFIED_CASE_OUTPUT1")
        self.checkpoints_dir = os.path.join(self.pipeline_data_dir, "checkpoints1")
        
        # Create directories
        for dir_path in [self.zip_files_dir, self.extracted_data_dir, self.pipeline_data_dir, 
                        self.unified_output_dir, self.checkpoints_dir]:
            os.makedirs(dir_path, exist_ok=True)
        
        # Initialize state manager
        self.state_manager = CaseStateManager(self.checkpoints_dir)
        
        # Initialize components (will be imported later)
        self.live_parser = None
        self.downloader = None
        self.extractor = None
        self.ai_parser = None
        
        logger.info(f"Master Pipeline initialized")
        logger.info(f"Base directory: {self.base_dir}")
        logger.info(f"Unified output: {self.unified_output_dir}")
        logger.info(f"Using proxy: {self.proxy}")
        logger.info(f"Monitoring interval: {self.monitoring_interval//60} minutes")
    
    def initialize_components(self):
        """Initialize all pipeline components"""
        try:
            # Import and initialize live parser
            from cuyahoga_live_parser import CuyahogaLiveParser
            self.live_parser = CuyahogaLiveParser(proxy=self.proxy, headless=False)
            logger.info("Live Parser initialized")
            
            # Import and initialize downloader
            from pipeline_downloader import PipelineDownloader
            self.downloader = PipelineDownloader(proxy=self.proxy, zip_files_dir=self.zip_files_dir)
            logger.info("Downloader initialized")
            
            # Import and initialize extractor
            from pipeline_extractor import PipelineExtractor
            self.extractor = PipelineExtractor(zip_files_dir=self.zip_files_dir, extracted_data_dir=self.extracted_data_dir)
            logger.info("ZIP Extractor initialized")
            
            # Import and initialize AI parser
            from pipeline_ai_parser import PipelineAIParser
            self.ai_parser = PipelineAIParser(self.gemini_api_keys)
            logger.info(f"AI Parser initialized with {len(self.gemini_api_keys)} API keys")
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to initialize components: {e}")
            logger.error(traceback.format_exc())
            return False
    
    def stage_1_discover_cases(self) -> List[Dict[str, Any]]:
        """Stage 1: Discover current available cases with retry logic"""
        logger.info("🔍 Stage 1: Discovering current cases...")
        
        last_error = None
        
        for attempt in range(self.max_retries_browser):
            try:
                if not self.live_parser:
                    logger.error("Live parser not initialized")
                    return []
                
                logger.info(f"Attempting case discovery (Attempt {attempt + 1}/{self.max_retries_browser})")
                
                # Get current submissions
                submissions = self.live_parser.scrape_and_parse()
                
                if not submissions:
                    raise Exception("No submissions found - this could indicate a page loading issue")
                
                logger.info(f"Found {len(submissions)} current submissions")
                
                # Add/update cases in state manager
                new_cases = 0
                for submission in submissions:
                    case_id = submission.get('submission_id')
                    if case_id:
                        existing_case = self.state_manager.cases.get(case_id)
                        if not existing_case:
                            new_cases += 1
                        
                        case = self.state_manager.add_case(submission)
                        logger.debug(f"Case {case_id}: {case.submission_title}")
                
                logger.info(f"Discovered {new_cases} new cases")
                self.state_manager.save_checkpoints()
                
                return submissions
                
            except Exception as e:
                last_error = e
                logger.error(f"Case discovery attempt {attempt + 1} failed: {e}")
                
                if attempt < self.max_retries_browser - 1:
                    logger.info(f"⏳ Retrying case discovery in 10 seconds...")
                    time.sleep(10)
                    
                    # Try to recreate live parser for next attempt
                    try:
                        if hasattr(self.live_parser, 'cleanup_driver'):
                            self.live_parser.cleanup_driver()
                        
                        # Reinitialize live parser
                        from cuyahoga_live_parser import CuyahogaLiveParser
                        self.live_parser = CuyahogaLiveParser(proxy=self.proxy, headless=False)
                        
                    except Exception as parser_error:
                        logger.warning(f"Failed to recreate live parser: {parser_error}")
                else:
                    logger.error(f"❌ All {self.max_retries_browser} case discovery attempts failed")
        
        logger.error(f"Final case discovery error: {last_error}")
        return []
    
    def stage_2_download_cases(self) -> int:
        """Stage 2: Download ZIP files for pending cases"""
        logger.info("📥 Stage 2: Downloading case files...")
        
        try:
            # Get cases that need downloading
            pending_cases = self.state_manager.get_cases_by_stage("discovered")
            
            if not pending_cases:
                logger.info("No cases pending download")
                return 0
            
            logger.info(f"Found {len(pending_cases)} cases to download")
            
            # Convert case records to download format
            cases_to_download = []
            for case in pending_cases:
                case_data = {
                    'submission_id': case.submission_id,
                    'download_documents': case.download_documents
                }
                cases_to_download.append(case_data)
            
            # Download using pipeline downloader
            download_results = self.downloader.download_multiple_cases(cases_to_download)
            
            # Update case states based on results
            downloaded_count = 0
            for case in pending_cases:
                case_id = case.submission_id
                success = download_results.get(case_id, False)
                
                if success:
                    # File was downloaded successfully
                    zip_file_path = os.path.join(self.zip_files_dir, case.download_documents)
                    self.state_manager.update_case_stage(
                        case_id, "downloaded",
                        zip_downloaded=True,
                        zip_file_path=zip_file_path,
                        download_completed_at=datetime.now().isoformat()
                    )
                    downloaded_count += 1
                    logger.info(f"Downloaded case {case_id}")
                else:
                    # Download failed
                    error_msg = f"Download failed for case {case_id}"
                    logger.error(error_msg)
                    self.state_manager.add_case_error(case_id, error_msg)
            
            logger.info(f"Download stage completed: {downloaded_count} files")
            return downloaded_count
            
        except Exception as e:
            logger.error(f"Stage 2 failed: {e}")
            logger.error(traceback.format_exc())
            return 0
    
    def stage_3_extract_pdfs(self) -> int:
        """Stage 3: Extract PDFs from downloaded ZIP files"""
        logger.info("📂 Stage 3: Extracting PDFs from ZIP files...")
        
        try:
            # Get cases with downloaded ZIPs
            downloaded_cases = self.state_manager.get_cases_by_stage("downloaded")
            
            if not downloaded_cases:
                logger.info("No cases with downloaded ZIPs")
                return 0
            
            logger.info(f"Found {len(downloaded_cases)} cases to extract")
            
            # Convert to extraction format
            cases_to_extract = []
            for case in downloaded_cases:
                case_data = {
                    'submission_id': case.submission_id,
                    'download_documents': case.download_documents
                }
                cases_to_extract.append(case_data)
            
            # Extract using pipeline extractor
            extraction_results = self.extractor.extract_multiple_cases(cases_to_extract)
            
            # Update case states based on results
            extracted_count = 0
            for case in downloaded_cases:
                case_id = case.submission_id
                result = extraction_results.get(case_id)
                
                if result and result.get('success'):
                    # Extraction successful
                    self.state_manager.update_case_stage(
                        case_id, "extracted",
                        pdfs_extracted=True,
                        extracted_folder_path=result['extracted_folder'],
                        pdf_files=result['pdf_files'],
                        extraction_completed_at=datetime.now().isoformat()
                    )
                    extracted_count += 1
                    logger.info(f"Extracted case {case_id}: {len(result['pdf_files'])} PDFs")
                else:
                    # Extraction failed
                    error_msg = result.get('error', 'Unknown extraction error') if result else 'Extraction result missing'
                    logger.error(f"Extraction failed for case {case_id}: {error_msg}")
                    self.state_manager.add_case_error(case_id, f"Extraction failed: {error_msg}")
            
            logger.info(f"Extraction stage completed: {extracted_count} cases")
            return extracted_count
            
        except Exception as e:
            logger.error(f"Stage 3 failed: {e}")
            logger.error(traceback.format_exc())
            return 0
    
    def stage_4_parse_documents(self) -> int:
        """Stage 4: Parse PDF documents with AI"""
        logger.info("🤖 Stage 4: Parsing documents with AI...")
        
        try:
            # Get cases with extracted PDFs
            extracted_cases = self.state_manager.get_cases_by_stage("extracted")
            
            if not extracted_cases:
                logger.info("No cases with extracted PDFs")
                return 0
            
            logger.info(f"Found {len(extracted_cases)} cases to parse")
            
            parsed_count = 0
            
            for case in extracted_cases:
                try:
                    case_id = case.submission_id
                    pdf_files = case.pdf_files or []
                    
                    if not pdf_files:
                        logger.warning(f"No PDF files found for case {case_id}")
                        # Still mark as parsed with empty data
                        self.state_manager.update_case_stage(
                            case_id, "parsed",
                            ai_parsed=True,
                            parsed_data={"error": "No PDF files found"},
                            parsing_completed_at=datetime.now().isoformat()
                        )
                        continue
                    
                    logger.info(f"Parsing case {case_id}: {len(pdf_files)} PDFs")
                    
                    # Update status
                    self.state_manager.update_case_stage(
                        case_id, "parsing",
                        parsing_attempted_at=datetime.now().isoformat()
                    )
                    
                    # Parse with AI
                    parsed_data = self.ai_parser.parse_case_pdfs(case_id, pdf_files)
                    
                    # Convert parsed data to dictionary for storage
                    parsed_data_dict = {
                        "case_number": parsed_data.case_number,
                        "filing_date": parsed_data.filing_date,
                        "case_type": parsed_data.case_type,
                        "court": parsed_data.court,
                        "county": parsed_data.county,
                        "plaintiff": parsed_data.plaintiff,
                        "primary_defendant": parsed_data.primary_defendant,
                        "all_defendants": parsed_data.all_defendants,
                        "property_address": parsed_data.property_address,
                        "parcel_number": parsed_data.parcel_number,
                        "judgment_amount": parsed_data.judgment_amount,
                        "attorneys": parsed_data.attorneys,
                        "document_type": parsed_data.document_type,
                        "extraction_method": parsed_data.extraction_method,
                        "ai_confidence": parsed_data.ai_confidence,
                        "processing_notes": parsed_data.processing_notes,
                        "source_files": parsed_data.source_files
                    }
                    
                    # Update case with parsed data
                    self.state_manager.update_case_stage(
                        case_id, "parsed",
                        ai_parsed=True,
                        parsed_data=parsed_data_dict,
                        parsing_completed_at=datetime.now().isoformat()
                    )
                    
                    parsed_count += 1
                    logger.info(f"Case {case_id} parsed: {parsed_data.extraction_method} ({parsed_data.ai_confidence} confidence)")
                    
                except Exception as e:
                    error_msg = f"Parsing failed for case {case_id}: {e}"
                    logger.error(error_msg)
                    self.state_manager.add_case_error(case_id, error_msg)
                    
                    # Mark as parsed with error
                    self.state_manager.update_case_stage(
                        case_id, "parsed",
                        ai_parsed=False,
                        parsed_data={"error": str(e)},
                        parsing_completed_at=datetime.now().isoformat()
                    )
            
            logger.info(f"Parsing stage completed: {parsed_count} cases")
            
            # Log AI parser statistics
            if hasattr(self.ai_parser, 'get_parsing_statistics'):
                stats = self.ai_parser.get_parsing_statistics()
                logger.info(f"AI Parser Stats: {stats['successful_requests']}/{stats['total_api_requests']} requests successful ({stats['success_rate']:.1f}%)")
            
            return parsed_count
            
        except Exception as e:
            logger.error(f"Stage 4 failed: {e}")
            logger.error(traceback.format_exc())
            return 0
    
    def stage_5_create_unified_output(self) -> int:
        """Stage 5: Create unified output for each case"""
        logger.info("📋 Stage 5: Creating unified case outputs...")
        
        try:
            # Get cases with parsed data
            parsed_cases = self.state_manager.get_cases_by_stage("parsed")
            
            if not parsed_cases:
                logger.info("No cases with parsed data")
                return 0
            
            logger.info(f"Found {len(parsed_cases)} cases to create unified output")
            
            created_count = 0
            
            for case in parsed_cases:
                try:
                    case_id = case.submission_id
                    
                    # Create unified case output
                    unified_data = {
                        "case_metadata": {
                            "case_id": case_id,
                            "submission_title": case.submission_title,
                            "submission_date": case.submission_date,
                            "submission_category": case.submission_category,
                            "submission_status": case.submission_status,
                            "download_documents": case.download_documents,
                            "discovered_at": case.discovered_at
                        },
                        "pipeline_info": {
                            "pipeline_stage": case.pipeline_stage,
                            "download_completed_at": case.download_completed_at,
                            "extraction_completed_at": case.extraction_completed_at,
                            "parsing_completed_at": case.parsing_completed_at,
                            "retry_count": case.retry_count,
                            "errors": case.errors
                        },
                        "file_info": {
                            "zip_file_path": case.zip_file_path,
                            "extracted_folder_path": case.extracted_folder_path,
                            "pdf_files": case.pdf_files
                        },
                        "parsed_data": case.parsed_data,
                        "output_created_at": datetime.now().isoformat()
                    }
                    
                    # Create case folder and save unified output
                    case_folder = os.path.join(self.unified_output_dir, f"case_{case_id}")
                    os.makedirs(case_folder, exist_ok=True)
                    
                    output_file = os.path.join(case_folder, f"case_{case_id}_complete.json")
                    
                    with open(output_file, 'w', encoding='utf-8') as f:
                        json.dump(unified_data, f, indent=2, ensure_ascii=False)
                    
                    # Update case status
                    self.state_manager.update_case_stage(
                        case_id, "completed",
                        unified_output_created=True,
                        unified_output_path=output_file
                    )
                    
                    self.state_manager.pipeline_state['completed_cases'] += 1
                    created_count += 1
                    
                    logger.info(f"Case {case_id} unified output created: {output_file}")
                    
                except Exception as e:
                    error_msg = f"Unified output creation failed for case {case_id}: {e}"
                    logger.error(error_msg)
                    self.state_manager.add_case_error(case_id, error_msg)
            
            logger.info(f"Unified output stage completed: {created_count} cases")
            return created_count
            
        except Exception as e:
            logger.error(f"Stage 5 failed: {e}")
            logger.error(traceback.format_exc())
            return 0
    
    def run_full_pipeline(self) -> Dict[str, Any]:
        """Run the complete pipeline"""
        start_time = datetime.now()
        
        logger.info("🚀 Starting Cuyahoga Master Pipeline")
        logger.info("=" * 60)
        
        results = {
            "start_time": start_time.isoformat(),
            "discovered": 0,
            "downloaded": 0,
            "extracted": 0,
            "parsed": 0,
            "unified": 0,
            "errors": [],
            "success": False
        }
        
        try:
            # Update pipeline state
            self.state_manager.pipeline_state['last_run'] = start_time.isoformat()
            self.state_manager.pipeline_state['total_runs'] += 1
            
            # Stage 1: Discover cases
            submissions = self.stage_1_discover_cases()
            results["discovered"] = len(submissions)
            
            # Stage 2: Download cases
            results["downloaded"] = self.stage_2_download_cases()
            
            # Stage 3: Extract PDFs
            results["extracted"] = self.stage_3_extract_pdfs()
            
            # Stage 4: Parse documents
            results["parsed"] = self.stage_4_parse_documents()
            
            # Stage 5: Create unified output
            results["unified"] = self.stage_5_create_unified_output()
            
            # Update pipeline state
            self.state_manager.pipeline_state['last_successful_run'] = datetime.now().isoformat()
            self.state_manager.save_checkpoints()
            
            results["success"] = True
            
        except Exception as e:
            error_msg = f"Pipeline execution failed: {e}"
            logger.error(error_msg)
            logger.error(traceback.format_exc())
            results["errors"].append(error_msg)
        
        # Calculate duration
        end_time = datetime.now()
        duration = end_time - start_time
        results["end_time"] = end_time.isoformat()
        results["duration_seconds"] = duration.total_seconds()
        
        # Log summary
        logger.info("=" * 60)
        logger.info("PIPELINE EXECUTION SUMMARY")
        logger.info("=" * 60)
        logger.info(f"Duration: {duration}")
        logger.info(f"Cases discovered: {results['discovered']}")
        logger.info(f"Cases downloaded: {results['downloaded']}")
        logger.info(f"Cases extracted: {results['extracted']}")
        logger.info(f"Cases parsed: {results['parsed']}")
        logger.info(f"Unified outputs: {results['unified']}")
        logger.info(f"Success: {results['success']}")
        
        if results["errors"]:
            logger.error(f"Errors encountered: {len(results['errors'])}")
        
        return results
    
    def run_continuous_monitoring(self):
        """Run continuous monitoring with 30-minute intervals"""
        logger.info("🔄 Starting continuous monitoring mode")
        logger.info(f"Monitoring interval: {self.monitoring_interval//60} minutes")
        
        try:
            while True:
                logger.info(f"\n{'='*60}")
                logger.info(f"MONITORING CYCLE - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
                logger.info(f"{'='*60}")
                
                # Run pipeline
                results = self.run_full_pipeline()
                
                # Log cycle results
                if results["success"]:
                    logger.info("Monitoring cycle completed successfully")
                else:
                    logger.error("Monitoring cycle had errors")
                
                # Wait for next cycle
                logger.info(f"⏳ Waiting {self.monitoring_interval//60} minutes for next cycle...")
                time.sleep(self.monitoring_interval)
                
        except KeyboardInterrupt:
            logger.info("⏹️ Continuous monitoring stopped by user")
        except Exception as e:
            logger.error(f"Continuous monitoring failed: {e}")
            logger.error(traceback.format_exc())

def main():
    """Main function"""
    print("Cuyahoga County Master Pipeline")
    print("=" * 50)
    print("Complete automated pipeline for case processing")
    print()
    
    # Initialize pipeline
    pipeline = CuyahogaMasterPipeline()
    
    # Initialize components
    if not pipeline.initialize_components():
        print("Failed to initialize pipeline components")
        sys.exit(1)
    
    print("Pipeline initialized successfully")
    print(f"Base directory: {pipeline.base_dir}")
    print(f"Unified output: {pipeline.unified_output_dir}")
    print()
    
    # Choose mode
    mode = input("Choose mode:\n1. Single run\n2. Continuous monitoring (30 min intervals)\nEnter choice (1 or 2): ").strip()
    
    if mode == "1":
        print("\nRunning single pipeline execution...")
        results = pipeline.run_full_pipeline()
        
        if results["success"]:
            print("\nPipeline completed successfully!")
        else:
            print("\nPipeline completed with errors!")
            
    elif mode == "2":
        print("\nStarting continuous monitoring mode...")
        print("Press Ctrl+C to stop")
        pipeline.run_continuous_monitoring()
    else:
        print("Invalid choice. Exiting.")

if __name__ == "__main__":
    main()
