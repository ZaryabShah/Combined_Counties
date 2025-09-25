#!/usr/bin/env python3
"""
Combined Counties Master Controller
===================================

Unified system that orchestrates all three county processing pipelines:
- Cuyahoga County: Judgment liens and garnishments
- Stark County: Civil cases and personal injury  
- Summit County: Foreclosure cases

Features:
- Runs all counties with proper date handling
- Aggregates results to central Results directory
- Robust checkpointing and error handling
- Scheduled execution (runs twice daily)
- Individual county error isolation
- Comprehensive logging and monitoring
"""

import os
import sys
import json
import time
import logging
import schedule
import traceback
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, asdict
import shutil

# Configure comprehensive logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('combined_counties_master.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

@dataclass
class CountyRunResult:
    """Result of running a single county"""
    county_name: str
    success: bool
    start_time: str
    end_time: str
    duration_seconds: float
    cases_processed: int
    files_copied: int
    error_message: Optional[str] = None
    output_path: Optional[str] = None

@dataclass
class MasterRunResult:
    """Result of running all counties"""
    run_id: str
    start_time: str
    end_time: str
    duration_seconds: float
    counties_run: int
    counties_successful: int
    total_cases_processed: int
    total_files_copied: int
    county_results: List[CountyRunResult]
    errors: List[str]

class CountyController:
    """Base class for county controllers"""
    
    def __init__(self, county_name: str, county_dir: str, results_dir: str):
        self.county_name = county_name
        self.county_dir = Path(county_dir)
        self.results_dir = Path(results_dir)
        self.today = datetime.now().strftime("%Y-%m-%d")
        
    def run(self) -> CountyRunResult:
        """Run the county pipeline and return results"""
        raise NotImplementedError("Subclasses must implement run method")
        
    def copy_results(self) -> int:
        """Copy results to central location and return count of files copied"""
        raise NotImplementedError("Subclasses must implement copy_results method")

class CuyahogaController(CountyController):
    """Controller for Cuyahoga County pipeline"""
    
    def __init__(self, county_dir: str, results_dir: str):
        super().__init__("Cuyahoga", county_dir, results_dir)
        self.output_source = self.county_dir / "UNIFIED_CASE_OUTPUT1"
        
    def run(self) -> CountyRunResult:
        start_time = datetime.now()
        logger.info(f"🏛️ Starting Cuyahoga County pipeline...")
        
        try:
            # Change to county directory
            original_cwd = os.getcwd()
            os.chdir(self.county_dir)
            
            # Set environment variables for proper Unicode handling
            env = os.environ.copy()
            env['PYTHONIOENCODING'] = 'utf-8'
            
            # Run the Cuyahoga pipeline
            result = subprocess.run([
                sys.executable, "main.py"
            ], capture_output=True, text=True, timeout=1800, input="1\n", env=env, encoding='utf-8', errors='replace')  # Single run mode
            
            os.chdir(original_cwd)
            
            if result.returncode == 0:
                cases_processed = self.count_cases_processed()
                files_copied = self.copy_results()
                
                end_time = datetime.now()
                duration = (end_time - start_time).total_seconds()
                
                logger.info(f"✅ Cuyahoga County completed: {cases_processed} cases, {files_copied} files copied")
                
                return CountyRunResult(
                    county_name=self.county_name,
                    success=True,
                    start_time=start_time.isoformat(),
                    end_time=end_time.isoformat(),
                    duration_seconds=duration,
                    cases_processed=cases_processed,
                    files_copied=files_copied,
                    output_path=str(self.results_dir / self.county_name / self.today)
                )
            else:
                error_msg = f"Pipeline failed with return code {result.returncode}: {result.stderr}"
                logger.error(f"❌ Cuyahoga County failed: {error_msg}")
                
                end_time = datetime.now()
                duration = (end_time - start_time).total_seconds()
                
                return CountyRunResult(
                    county_name=self.county_name,
                    success=False,
                    start_time=start_time.isoformat(),
                    end_time=end_time.isoformat(),
                    duration_seconds=duration,
                    cases_processed=0,
                    files_copied=0,
                    error_message=error_msg
                )
                
        except Exception as e:
            error_msg = f"Exception during execution: {str(e)}"
            logger.error(f"❌ Cuyahoga County exception: {error_msg}")
            logger.error(traceback.format_exc())
            
            end_time = datetime.now()
            duration = (end_time - start_time).total_seconds()
            
            return CountyRunResult(
                county_name=self.county_name,
                success=False,
                start_time=start_time.isoformat(),
                end_time=end_time.isoformat(),
                duration_seconds=duration,
                cases_processed=0,
                files_copied=0,
                error_message=error_msg
            )
    
    def count_cases_processed(self) -> int:
        """Count cases processed today"""
        if not self.output_source.exists():
            return 0
            
        today_cases = 0
        try:
            for case_dir in self.output_source.iterdir():
                if case_dir.is_dir() and case_dir.name.startswith("case_"):
                    case_file = case_dir / f"{case_dir.name}_complete.json"
                    if case_file.exists():
                        # Check if processed today
                        with open(case_file, 'r', encoding='utf-8') as f:
                            data = json.load(f)
                            output_date = data.get("output_created_at", "")
                            if output_date.startswith(self.today):
                                today_cases += 1
        except Exception as e:
            logger.warning(f"Error counting Cuyahoga cases: {e}")
            
        return today_cases
    
    def copy_results(self) -> int:
        """Copy today's results to central location"""
        if not self.output_source.exists():
            return 0
            
        # Create today's results directory
        today_results_dir = self.results_dir / self.county_name / self.today
        today_results_dir.mkdir(parents=True, exist_ok=True)
        
        files_copied = 0
        try:
            for case_dir in self.output_source.iterdir():
                if case_dir.is_dir() and case_dir.name.startswith("case_"):
                    case_file = case_dir / f"{case_dir.name}_complete.json"
                    if case_file.exists():
                        # Check if processed today
                        with open(case_file, 'r', encoding='utf-8') as f:
                            data = json.load(f)
                            output_date = data.get("output_created_at", "")
                            if output_date.startswith(self.today):
                                # Copy file to results
                                dest_file = today_results_dir / f"{case_dir.name}_complete.json"
                                shutil.copy2(case_file, dest_file)
                                files_copied += 1
                                
        except Exception as e:
            logger.error(f"Error copying Cuyahoga results: {e}")
            
        return files_copied

class StarkController(CountyController):
    """Controller for Stark County pipeline"""
    
    def __init__(self, county_dir: str, results_dir: str):
        super().__init__("Stark", county_dir, results_dir)
        self.output_source = self.county_dir / "CASE_ORGANIZED_RESULTS"
        
    def run(self) -> CountyRunResult:
        start_time = datetime.now()
        logger.info(f"🏛️ Starting Stark County pipeline...")
        
        try:
            # Change to county directory
            original_cwd = os.getcwd()
            os.chdir(self.county_dir)
            
            # Set environment variable for API key (use first available)
            env = os.environ.copy()
            env['PYTHONIOENCODING'] = 'utf-8'
            
            # Run the Stark pipeline with single cycle
            result = subprocess.run([
                sys.executable, "main.py", "--max-cycles", "1"
            ], capture_output=True, text=True, timeout=3600, env=env, encoding='utf-8', errors='replace')
            
            os.chdir(original_cwd)
            
            if result.returncode == 0:
                cases_processed = self.count_cases_processed()
                files_copied = self.copy_results()
                
                end_time = datetime.now()
                duration = (end_time - start_time).total_seconds()
                
                logger.info(f"✅ Stark County completed: {cases_processed} cases, {files_copied} files copied")
                
                return CountyRunResult(
                    county_name=self.county_name,
                    success=True,
                    start_time=start_time.isoformat(),
                    end_time=end_time.isoformat(),
                    duration_seconds=duration,
                    cases_processed=cases_processed,
                    files_copied=files_copied,
                    output_path=str(self.results_dir / self.county_name / self.today)
                )
            else:
                error_msg = f"Pipeline failed with return code {result.returncode}: {result.stderr}"
                logger.error(f"❌ Stark County failed: {error_msg}")
                
                end_time = datetime.now()
                duration = (end_time - start_time).total_seconds()
                
                return CountyRunResult(
                    county_name=self.county_name,
                    success=False,
                    start_time=start_time.isoformat(),
                    end_time=end_time.isoformat(),
                    duration_seconds=duration,
                    cases_processed=0,
                    files_copied=0,
                    error_message=error_msg
                )
                
        except Exception as e:
            error_msg = f"Exception during execution: {str(e)}"
            logger.error(f"❌ Stark County exception: {error_msg}")
            logger.error(traceback.format_exc())
            
            end_time = datetime.now()
            duration = (end_time - start_time).total_seconds()
            
            return CountyRunResult(
                county_name=self.county_name,
                success=False,
                start_time=start_time.isoformat(),
                end_time=end_time.isoformat(),
                duration_seconds=duration,
                cases_processed=0,
                files_copied=0,
                error_message=error_msg
            )
    
    def count_cases_processed(self) -> int:
        """Count cases processed today"""
        if not self.output_source.exists():
            return 0
            
        today_cases = 0
        try:
            for case_dir in self.output_source.iterdir():
                if case_dir.is_dir() and not case_dir.name.startswith("PIPELINE"):
                    # Check if any files were modified today
                    case_json = case_dir / f"{case_dir.name}_html_parsed.json"
                    if case_json.exists():
                        mod_time = datetime.fromtimestamp(case_json.stat().st_mtime)
                        if mod_time.strftime("%Y-%m-%d") == self.today:
                            today_cases += 1
        except Exception as e:
            logger.warning(f"Error counting Stark cases: {e}")
            
        return today_cases
    
    def copy_results(self) -> int:
        """Copy today's results to central location"""
        if not self.output_source.exists():
            return 0
            
        # Create today's results directory
        today_results_dir = self.results_dir / self.county_name / self.today
        today_results_dir.mkdir(parents=True, exist_ok=True)
        
        files_copied = 0
        try:
            for case_dir in self.output_source.iterdir():
                if case_dir.is_dir() and not case_dir.name.startswith("PIPELINE"):
                    case_json = case_dir / f"{case_dir.name}_html_parsed.json"
                    if case_json.exists():
                        mod_time = datetime.fromtimestamp(case_json.stat().st_mtime)
                        if mod_time.strftime("%Y-%m-%d") == self.today:
                            # Copy entire case directory
                            dest_dir = today_results_dir / case_dir.name
                            if dest_dir.exists():
                                shutil.rmtree(dest_dir)
                            shutil.copytree(case_dir, dest_dir)
                            files_copied += len(list(dest_dir.rglob("*")))
                            
        except Exception as e:
            logger.error(f"Error copying Stark results: {e}")
            
        return files_copied

class SummitController(CountyController):
    """Controller for Summit County pipeline"""
    
    def __init__(self, county_dir: str, results_dir: str):
        super().__init__("Summit", county_dir, results_dir)
        self.output_source = self.county_dir / "Foreclosure_Cases_Data"
        
    def run(self) -> CountyRunResult:
        start_time = datetime.now()
        logger.info(f"🏛️ Starting Summit County pipeline...")
        
        try:
            # Change to county directory
            original_cwd = os.getcwd()
            os.chdir(self.county_dir)
            
            # Create a temporary script to run single cycle
            temp_script = "temp_single_run.py"
            with open(temp_script, 'w') as f:
                f.write("""
from main import CompleteForeClosureAutomation
from datetime import datetime
import sys

try:
    automation = CompleteForeClosureAutomation(headless=True, check_interval_hours=0.5)
    
    # Get today's date
    today = datetime.now().strftime("%m/%d/%Y")
    print(f"Running Summit County for date: {today}")
    
    # Run single cycle
    cases = automation.search_foreclosure_cases(today)
    print(f"Found {len(cases)} cases")
    
    # Process each case
    for case in cases:
        try:
            automation.process_case(case)
        except Exception as e:
            print(f"Error processing case {case.get('case_number', 'unknown')}: {e}")
            continue
    
    # Save processed cases
    automation.save_processed_cases()
    print("Summit County pipeline completed successfully")
    
except Exception as e:
    print(f"Summit County pipeline failed: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)
finally:
    try:
        automation.driver.quit()
    except:
        pass
""")
            
            # Run the temp script
            result = subprocess.run([
                sys.executable, temp_script
            ], capture_output=True, text=True, timeout=2400, encoding='utf-8', errors='replace')
            
            # Clean up temp script
            if os.path.exists(temp_script):
                os.remove(temp_script)
                
            os.chdir(original_cwd)
            
            if result.returncode == 0:
                cases_processed = self.count_cases_processed()
                files_copied = self.copy_results()
                
                end_time = datetime.now()
                duration = (end_time - start_time).total_seconds()
                
                logger.info(f"✅ Summit County completed: {cases_processed} cases, {files_copied} files copied")
                
                return CountyRunResult(
                    county_name=self.county_name,
                    success=True,
                    start_time=start_time.isoformat(),
                    end_time=end_time.isoformat(),
                    duration_seconds=duration,
                    cases_processed=cases_processed,
                    files_copied=files_copied,
                    output_path=str(self.results_dir / self.county_name / self.today)
                )
            else:
                error_msg = f"Pipeline failed with return code {result.returncode}: {result.stderr}"
                logger.error(f"❌ Summit County failed: {error_msg}")
                
                end_time = datetime.now()
                duration = (end_time - start_time).total_seconds()
                
                return CountyRunResult(
                    county_name=self.county_name,
                    success=False,
                    start_time=start_time.isoformat(),
                    end_time=end_time.isoformat(),
                    duration_seconds=duration,
                    cases_processed=0,
                    files_copied=0,
                    error_message=error_msg
                )
                
        except Exception as e:
            error_msg = f"Exception during execution: {str(e)}"
            logger.error(f"❌ Summit County exception: {error_msg}")
            logger.error(traceback.format_exc())
            
            end_time = datetime.now()
            duration = (end_time - start_time).total_seconds()
            
            return CountyRunResult(
                county_name=self.county_name,
                success=False,
                start_time=start_time.isoformat(),
                end_time=end_time.isoformat(),
                duration_seconds=duration,
                cases_processed=0,
                files_copied=0,
                error_message=error_msg
            )
    
    def count_cases_processed(self) -> int:
        """Count cases processed today"""
        if not self.output_source.exists():
            return 0
            
        today_cases = 0
        today_suffix = datetime.now().strftime("_%m_%d_%Y")
        
        try:
            for case_dir in self.output_source.iterdir():
                if case_dir.is_dir() and today_suffix in case_dir.name:
                    parsed_file = case_dir / "foreclosure_complaint_parsed.json"
                    if parsed_file.exists():
                        today_cases += 1
        except Exception as e:
            logger.warning(f"Error counting Summit cases: {e}")
            
        return today_cases
    
    def copy_results(self) -> int:
        """Copy today's results to central location"""
        if not self.output_source.exists():
            return 0
            
        # Create today's results directory
        today_results_dir = self.results_dir / self.county_name / self.today
        today_results_dir.mkdir(parents=True, exist_ok=True)
        
        files_copied = 0
        today_suffix = datetime.now().strftime("_%m_%d_%Y")
        
        try:
            for case_dir in self.output_source.iterdir():
                if case_dir.is_dir() and today_suffix in case_dir.name:
                    # Copy entire case directory
                    dest_dir = today_results_dir / case_dir.name
                    if dest_dir.exists():
                        shutil.rmtree(dest_dir)
                    shutil.copytree(case_dir, dest_dir)
                    files_copied += len(list(dest_dir.rglob("*")))
                    
        except Exception as e:
            logger.error(f"Error copying Summit results: {e}")
            
        return files_copied

class CombinedCountiesMaster:
    """Master controller for all county pipelines"""
    
    def __init__(self, base_dir: str = None):
        self.base_dir = Path(base_dir or os.getcwd())
        self.results_dir = self.base_dir / "Results"
        self.checkpoint_file = self.base_dir / "master_checkpoint.json"
        
        # Initialize county controllers
        self.controllers = {
            "Cuyahoga": CuyahogaController(
                str(self.base_dir / "Cuyahoga_county"),
                str(self.results_dir)
            ),
            "Stark": StarkController(
                str(self.base_dir / "Stark_County"),
                str(self.results_dir)
            ),
            "Summit": SummitController(
                str(self.base_dir / "Summit_county"),
                str(self.results_dir)
            )
        }
        
        # Create results directory
        self.results_dir.mkdir(exist_ok=True)
        
        # Load checkpoint
        self.checkpoint_data = self.load_checkpoint()
        
    def load_checkpoint(self) -> Dict:
        """Load checkpoint data"""
        if self.checkpoint_file.exists():
            try:
                with open(self.checkpoint_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"Failed to load checkpoint: {e}")
        
        return {
            "last_run": None,
            "total_runs": 0,
            "successful_runs": 0,
            "last_successful_run": None,
            "county_stats": {
                "Cuyahoga": {"total_cases": 0, "last_run": None},
                "Stark": {"total_cases": 0, "last_run": None},
                "Summit": {"total_cases": 0, "last_run": None}
            }
        }
    
    def save_checkpoint(self, run_result: MasterRunResult):
        """Save checkpoint data"""
        try:
            # Update checkpoint
            self.checkpoint_data["last_run"] = run_result.end_time
            self.checkpoint_data["total_runs"] += 1
            
            if run_result.counties_successful == len(self.controllers):
                self.checkpoint_data["successful_runs"] += 1
                self.checkpoint_data["last_successful_run"] = run_result.end_time
            
            # Update county stats
            for county_result in run_result.county_results:
                county_name = county_result.county_name
                if county_name in self.checkpoint_data["county_stats"]:
                    stats = self.checkpoint_data["county_stats"][county_name]
                    stats["total_cases"] += county_result.cases_processed
                    stats["last_run"] = county_result.end_time
            
            # Save to file
            with open(self.checkpoint_file, 'w', encoding='utf-8') as f:
                json.dump(self.checkpoint_data, f, indent=2, ensure_ascii=False)
                
        except Exception as e:
            logger.error(f"Failed to save checkpoint: {e}")
    
    def run_all_counties(self) -> MasterRunResult:
        """Run all county pipelines"""
        run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        start_time = datetime.now()
        
        logger.info("🚀 Starting Combined Counties Master Pipeline")
        logger.info("=" * 80)
        logger.info(f"Run ID: {run_id}")
        logger.info(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"Counties to process: {len(self.controllers)}")
        logger.info("=" * 80)
        
        county_results = []
        errors = []
        counties_successful = 0
        total_cases = 0
        total_files = 0
        
        # Run each county
        for county_name, controller in self.controllers.items():
            try:
                logger.info(f"\n📍 Processing {county_name} County...")
                result = controller.run()
                county_results.append(result)
                
                if result.success:
                    counties_successful += 1
                    total_cases += result.cases_processed
                    total_files += result.files_copied
                    logger.info(f"✅ {county_name} County completed successfully")
                else:
                    errors.append(f"{county_name}: {result.error_message}")
                    logger.error(f"❌ {county_name} County failed")
                    
            except Exception as e:
                error_msg = f"Unexpected error in {county_name}: {str(e)}"
                errors.append(error_msg)
                logger.error(f"❌ {error_msg}")
                logger.error(traceback.format_exc())
                
                # Create error result
                county_results.append(CountyRunResult(
                    county_name=county_name,
                    success=False,
                    start_time=datetime.now().isoformat(),
                    end_time=datetime.now().isoformat(),
                    duration_seconds=0,
                    cases_processed=0,
                    files_copied=0,
                    error_message=error_msg
                ))
        
        # Calculate final results
        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()
        
        master_result = MasterRunResult(
            run_id=run_id,
            start_time=start_time.isoformat(),
            end_time=end_time.isoformat(),
            duration_seconds=duration,
            counties_run=len(self.controllers),
            counties_successful=counties_successful,
            total_cases_processed=total_cases,
            total_files_copied=total_files,
            county_results=county_results,
            errors=errors
        )
        
        # Save checkpoint
        self.save_checkpoint(master_result)
        
        # Save run report
        self.save_run_report(master_result)
        
        # Log summary
        self.log_run_summary(master_result)
        
        return master_result
    
    def save_run_report(self, result: MasterRunResult):
        """Save detailed run report"""
        try:
            report_dir = self.results_dir / "Reports"
            report_dir.mkdir(exist_ok=True)
            
            report_file = report_dir / f"run_report_{result.run_id}.json"
            
            with open(report_file, 'w', encoding='utf-8') as f:
                json.dump(asdict(result), f, indent=2, ensure_ascii=False)
                
            logger.info(f"📊 Run report saved: {report_file}")
            
        except Exception as e:
            logger.error(f"Failed to save run report: {e}")
    
    def log_run_summary(self, result: MasterRunResult):
        """Log comprehensive run summary"""
        logger.info("\n" + "=" * 80)
        logger.info("COMBINED COUNTIES PIPELINE SUMMARY")
        logger.info("=" * 80)
        logger.info(f"Run ID: {result.run_id}")
        logger.info(f"Duration: {timedelta(seconds=int(result.duration_seconds))}")
        logger.info(f"Counties processed: {result.counties_run}")
        logger.info(f"Counties successful: {result.counties_successful}")
        logger.info(f"Total cases processed: {result.total_cases_processed}")
        logger.info(f"Total files copied: {result.total_files_copied}")
        
        if result.counties_successful == result.counties_run:
            logger.info("🎉 ALL COUNTIES COMPLETED SUCCESSFULLY!")
        else:
            logger.warning(f"⚠️ {result.counties_run - result.counties_successful} counties had errors")
        
        logger.info("\nCounty Results:")
        for county_result in result.county_results:
            status = "✅ SUCCESS" if county_result.success else "❌ FAILED"
            duration = timedelta(seconds=int(county_result.duration_seconds))
            logger.info(f"  {county_result.county_name}: {status} | "
                       f"Cases: {county_result.cases_processed} | "
                       f"Files: {county_result.files_copied} | "
                       f"Duration: {duration}")
            if not county_result.success and county_result.error_message:
                logger.info(f"    Error: {county_result.error_message}")
        
        if result.errors:
            logger.info(f"\nErrors encountered: {len(result.errors)}")
            for error in result.errors:
                logger.error(f"  - {error}")
        
        logger.info("=" * 80)
    
    def run_scheduled(self):
        """Run the scheduled pipeline"""
        try:
            logger.info("⏰ Scheduled run triggered")
            self.run_all_counties()
        except Exception as e:
            logger.error(f"Scheduled run failed: {e}")
            logger.error(traceback.format_exc())

def main():
    """Main function"""
    print("Combined Counties Master Controller")
    print("=" * 50)
    print("Unified system for Cuyahoga, Stark, and Summit counties")
    print()
    
    # Initialize master controller
    master = CombinedCountiesMaster()
    
    print("✅ Master controller initialized")
    print(f"📁 Base directory: {master.base_dir}")
    print(f"📊 Results directory: {master.results_dir}")
    print()
    
    # Choose mode
    print("Choose mode:")
    print("1. Single run (run once)")
    print("2. Scheduled runs (8 AM and 6 PM daily)")
    print("3. Test mode (run with reduced timeout)")
    
    choice = input("Enter choice (1, 2, or 3): ").strip()
    
    if choice == "1":
        print("\n🚀 Running single execution...")
        result = master.run_all_counties()
        
        if result.counties_successful == result.counties_run:
            print("\n🎉 All counties completed successfully!")
        else:
            print(f"\n⚠️ {result.counties_run - result.counties_successful} counties had errors")
        
        print(f"📊 Total cases processed: {result.total_cases_processed}")
        print(f"📁 Total files copied: {result.total_files_copied}")
            
    elif choice == "2":
        print("\n⏰ Setting up scheduled runs...")
        print("Schedule: 8:00 AM and 6:00 PM daily")
        print("Press Ctrl+C to stop")
        
        # Schedule runs
        schedule.every().day.at("08:00").do(master.run_scheduled)
        schedule.every().day.at("18:00").do(master.run_scheduled)
        
        logger.info("Scheduled runs configured: 8:00 AM and 6:00 PM daily")
        
        try:
            while True:
                schedule.run_pending()
                time.sleep(60)  # Check every minute
        except KeyboardInterrupt:
            print("\n⏹️ Scheduled runs stopped by user")
            
    elif choice == "3":
        print("\n🧪 Running in test mode...")
        # Reduce timeouts for testing
        result = master.run_all_counties()
        print(f"📊 Test completed: {result.counties_successful}/{result.counties_run} counties successful")
        
    else:
        print("Invalid choice. Exiting.")

if __name__ == "__main__":
    main()
