#!/usr/bin/env python3
"""
Pipeline Downloader Module
==========================

Simplified downloader interface for the master pipeline.
Extracts core downloading functionality from the enhanced automation script.
"""

import os
import time
import glob
import logging
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, WebDriverException
from typing import List, Dict, Any, Optional

# Import configuration
try:
    from pipeline_config import (
        MAX_RETRIES_DOWNLOAD, DOWNLOAD_TIMEOUT_SECONDS, BROWSER_RETRY_DELAY
    )
except ImportError:
    # Fallback defaults
    MAX_RETRIES_DOWNLOAD = 5
    DOWNLOAD_TIMEOUT_SECONDS = 300
    BROWSER_RETRY_DELAY = 5

logger = logging.getLogger(__name__)

class PipelineDownloader:
    """Simplified downloader for pipeline integration"""
    
    def __init__(self, proxy: str = None, zip_files_dir: str = None):
        self.proxy = proxy
        self.zip_files_dir = zip_files_dir or os.path.join(os.getcwd(), "ZIP_FILES")
        self.target_url = "https://cpdocket.cp.cuyahogacounty.gov/SubmittedEfilingComplaints.aspx"
        
        self.driver = None
        self.download_timeout = DOWNLOAD_TIMEOUT_SECONDS
        self.max_retries = MAX_RETRIES_DOWNLOAD
        self.retry_delay = BROWSER_RETRY_DELAY
        
        # Ensure download directory exists
        os.makedirs(self.zip_files_dir, exist_ok=True)
        
    def setup_driver(self) -> bool:
        """Setup Chrome driver for downloads"""
        try:
            logger.info("Setting up download driver...")
            
            options = Options()
            
            # Proxy configuration
            if self.proxy:
                options.add_argument(f'--proxy-server=http://{self.proxy}')
            
            # Anti-detection options
            options.add_argument('--disable-blink-features=AutomationControlled')
            options.add_experimental_option("excludeSwitches", ["enable-automation"])
            options.add_experimental_option('useAutomationExtension', False)
            options.add_argument('--disable-web-security')
            options.add_argument('--allow-running-insecure-content')
            
            # Download preferences - Save to ZIP_FILES folder
            prefs = {
                "download.default_directory": self.zip_files_dir,
                "download.prompt_for_download": False,
                "download.directory_upgrade": True,
                "profile.default_content_settings.popups": 0,
                "profile.default_content_setting_values.automatic_downloads": 1
            }
            options.add_experimental_option("prefs", prefs)
            
            self.driver = webdriver.Chrome(options=options)
            self.driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
            
            logger.info("✅ Download driver setup complete")
            return True
            
        except Exception as e:
            logger.error(f"Failed to setup download driver: {e}")
            return False
    
    def navigate_to_target(self) -> bool:
        """Navigate to the target page"""
        try:
            logger.info(f"Navigating to: {self.target_url}")
            self.driver.get(self.target_url)
            
            # Wait for page to load
            time.sleep(10)
            
            # Check for download links
            links = self.driver.find_elements(By.CSS_SELECTOR, "a[id*='_lbDocs_']")
            logger.info(f"Found {len(links)} download links on page")
            
            return len(links) > 0
            
        except Exception as e:
            logger.error(f"Navigation failed: {e}")
            return False
    
    def check_file_exists(self, filename: str) -> bool:
        """Check if a file already exists in the ZIP_FILES directory"""
        file_path = os.path.join(self.zip_files_dir, filename)
        return os.path.exists(file_path)
    
    def get_download_link_by_case_id(self, case_id: str) -> Optional[Any]:
        """Find download link for specific case ID"""
        try:
            # Find all download links
            links = self.driver.find_elements(By.CSS_SELECTOR, "a[id*='_lbDocs_']")
            
            for link in links:
                try:
                    # Get parent row to find case ID
                    parent_row = link.find_element(By.XPATH, "./ancestor::tr[1]")
                    row_text = parent_row.text
                    
                    # Check if this row contains our case ID
                    if case_id in row_text:
                        logger.info(f"Found download link for case {case_id}")
                        return link
                        
                except Exception as e:
                    continue
            
            logger.warning(f"No download link found for case {case_id}")
            return None
            
        except Exception as e:
            logger.error(f"Error finding download link for case {case_id}: {e}")
            return None
    
    def download_case_files(self, case_id: str, expected_filename: str) -> bool:
        """Download files for a specific case with retry logic"""
        last_error = None
        
        # Check if file already exists
        if self.check_file_exists(expected_filename):
            logger.info(f"File already exists: {expected_filename}")
            return True
        
        for attempt in range(self.max_retries):
            try:
                logger.info(f"Downloading files for case {case_id} (Attempt {attempt + 1}/{self.max_retries})")
                
                # Setup driver if not already done
                if not self.driver:
                    if not self.setup_driver():
                        raise Exception("Failed to setup driver")
                    
                    if not self.navigate_to_target():
                        raise Exception("Failed to navigate to target page")
                
                # Find and click download link
                download_link = self.get_download_link_by_case_id(case_id)
                if not download_link:
                    raise Exception(f"Download link not found for case {case_id}")
                
                # Get initial file count
                initial_files = len(glob.glob(os.path.join(self.zip_files_dir, "*.zip")))
                initial_crdownloads = len(glob.glob(os.path.join(self.zip_files_dir, "*.crdownload")))
                
                # Click download link
                self.driver.execute_script("arguments[0].scrollIntoView(true);", download_link)
                time.sleep(1)
                download_link.click()
                
                logger.info(f"Clicked download link for case {case_id}")
                
                # Wait for download to complete
                if self.wait_for_download_complete(expected_filename, initial_files, initial_crdownloads):
                    logger.info(f"✅ Successfully downloaded case {case_id}")
                    return True
                else:
                    raise Exception(f"Download timeout for case {case_id}")
                    
            except Exception as e:
                last_error = e
                logger.error(f"Download attempt {attempt + 1} failed for case {case_id}: {e}")
                
                if attempt < self.max_retries - 1:
                    logger.info(f"⏳ Retrying download in {self.retry_delay} seconds...")
                    time.sleep(self.retry_delay)
                    
                    # Try to recreate driver for next attempt
                    try:
                        if self.driver:
                            self.driver.quit()
                            self.driver = None
                    except:
                        pass
                else:
                    logger.error(f"❌ All {self.max_retries} download attempts failed for case {case_id}")
        
        logger.error(f"Final download error for case {case_id}: {last_error}")
        return False
    
    def wait_for_download_complete(self, expected_filename: str, initial_files: int, initial_crdownloads: int) -> bool:
        """Wait for download to complete"""
        start_time = time.time()
        max_wait_time = self.download_timeout
        
        while time.time() - start_time < max_wait_time:
            # Check if expected file exists
            if self.check_file_exists(expected_filename):
                logger.info(f"✅ Download completed: {expected_filename}")
                return True
            
            # Check for .crdownload files (downloads in progress)
            current_crdownloads = len(glob.glob(os.path.join(self.zip_files_dir, "*.crdownload")))
            current_files = len(glob.glob(os.path.join(self.zip_files_dir, "*.zip")))
            
            # If we have new files but not the expected one, wait longer
            if current_files > initial_files:
                # Check if any new file matches our case pattern
                zip_files = glob.glob(os.path.join(self.zip_files_dir, "*.zip"))
                for zip_file in zip_files:
                    if expected_filename.split('_')[0] in os.path.basename(zip_file):
                        logger.info(f"✅ Download completed (with different name): {os.path.basename(zip_file)}")
                        return True
            
            # Wait and check again
            time.sleep(5)
            
            # Log progress every 30 seconds
            elapsed = int(time.time() - start_time)
            if elapsed % 30 == 0:
                logger.info(f"Download progress: {elapsed}s elapsed, {current_crdownloads} active downloads")
        
        logger.error(f"Download timeout for {expected_filename}")
        return False
    
    def download_multiple_cases(self, cases: List[Dict[str, Any]]) -> Dict[str, bool]:
        """Download files for multiple cases"""
        results = {}
        
        try:
            # Setup driver once
            if not self.setup_driver():
                logger.error("Failed to setup driver for batch download")
                return results
            
            if not self.navigate_to_target():
                logger.error("Failed to navigate to target page")
                return results
            
            # Process each case
            for case in cases:
                case_id = case.get('submission_id', '')
                expected_filename = case.get('download_documents', '')
                
                if not case_id or not expected_filename:
                    logger.warning(f"Missing case ID or filename for case: {case}")
                    results[case_id] = False
                    continue
                
                logger.info(f"Processing case {case_id}")
                success = self.download_case_files(case_id, expected_filename)
                results[case_id] = success
                
                # Brief pause between downloads
                if success:
                    time.sleep(3)
                else:
                    time.sleep(1)
        
        except Exception as e:
            logger.error(f"Batch download failed: {e}")
        
        finally:
            if self.driver:
                logger.info("Closing download driver")
                self.driver.quit()
                self.driver = None
        
        return results
    
    def cleanup_duplicate_files(self):
        """Remove duplicate files keeping only the original"""
        try:
            zip_files = glob.glob(os.path.join(self.zip_files_dir, "*.zip"))
            case_files = {}
            
            # Group files by case number
            for zip_file in zip_files:
                filename = os.path.basename(zip_file)
                if '_Documents' in filename and filename.endswith('.zip'):
                    case_number = filename.split('_')[0]
                    if case_number not in case_files:
                        case_files[case_number] = []
                    case_files[case_number].append(zip_file)
            
            # Remove duplicates
            duplicates_removed = 0
            for case_number, files in case_files.items():
                if len(files) > 1:
                    # Sort to get original first (without parentheses)
                    files.sort(key=lambda x: ('(' in os.path.basename(x), os.path.basename(x)))
                    original = files[0]
                    duplicates = files[1:]
                    
                    for duplicate in duplicates:
                        try:
                            os.remove(duplicate)
                            duplicates_removed += 1
                            logger.info(f"Removed duplicate: {os.path.basename(duplicate)}")
                        except Exception as e:
                            logger.error(f"Failed to remove duplicate {duplicate}: {e}")
            
            if duplicates_removed > 0:
                logger.info(f"🧹 Cleaned up {duplicates_removed} duplicate files")
                
        except Exception as e:
            logger.warning(f"Error during duplicate cleanup: {e}")
    
    def get_download_status(self) -> Dict[str, Any]:
        """Get current download status"""
        zip_files = glob.glob(os.path.join(self.zip_files_dir, "*.zip"))
        crdownload_files = glob.glob(os.path.join(self.zip_files_dir, "*.crdownload"))
        
        return {
            "completed_downloads": len(zip_files),
            "active_downloads": len(crdownload_files),
            "zip_files": [os.path.basename(f) for f in zip_files],
            "download_directory": self.zip_files_dir
        }
