#!/usr/bin/env python3
"""
Pipeline Extractor Module
=========================

Simplified extractor interface for the master pipeline.
Extracts core functionality from the 7zip extractor.
"""

import os
import glob
import subprocess
import logging
from datetime import datetime
from typing import List, Dict, Any, Optional, Tuple

logger = logging.getLogger(__name__)

class PipelineExtractor:
    """Simplified extractor for pipeline integration"""
    
    def __init__(self, zip_files_dir: str = None, extracted_data_dir: str = None):
        self.zip_files_dir = zip_files_dir or os.path.join(os.getcwd(), "ZIP_FILES")
        self.extracted_data_dir = extracted_data_dir or os.path.join(os.getcwd(), "EXTRACTED_DATA")
        
        # Create directories
        os.makedirs(self.extracted_data_dir, exist_ok=True)
        
        # Find 7-Zip executable
        self.sevenzip_path = self._find_7zip_path()
        
        logger.info(f"ZIP files directory: {self.zip_files_dir}")
        logger.info(f"Extracted data directory: {self.extracted_data_dir}")
        logger.info(f"7-Zip path: {self.sevenzip_path}")
    
    def _find_7zip_path(self) -> str:
        """Find 7-Zip executable"""
        # Common 7-Zip installation paths
        possible_paths = [
            r"C:\Program Files\7-Zip\7z.exe",
            r"C:\Program Files (x86)\7-Zip\7z.exe",
            "7z.exe",  # If in PATH
        ]
        
        for path in possible_paths:
            try:
                result = subprocess.run([path, "--help"], 
                                      capture_output=True, timeout=5)
                if result.returncode == 0:
                    logger.info(f"Found 7-Zip at: {path}")
                    return path
            except (subprocess.TimeoutExpired, FileNotFoundError):
                continue
        
        raise FileNotFoundError(
            "7-Zip not found! Please install 7-Zip or provide the path to 7z.exe\n"
            "Download from: https://www.7-zip.org/"
        )
    
    def _get_case_number_from_filename(self, filename: str) -> str:
        """Extract case number from ZIP filename"""
        # Extract case number from patterns like "3600716_Documents.zip"
        match = os.path.basename(filename).split('_')[0]
        if match.isdigit():
            return match
        return "Unknown"
    
    def extract_zip_file(self, zip_file: str) -> Optional[str]:
        """Extract a single ZIP file using 7-Zip"""
        if not os.path.exists(zip_file):
            logger.error(f"ZIP file does not exist: {zip_file}")
            return None
        
        zip_filename = os.path.basename(zip_file)
        case_number = self._get_case_number_from_filename(zip_file)
        
        logger.info(f"Extracting: {zip_filename}")
        
        # Create extraction folder
        timestamp = datetime.now().strftime("%m_%d_%Y")
        extract_folder_name = f"{case_number}_Documents_{timestamp}"
        extract_folder = os.path.join(self.extracted_data_dir, extract_folder_name)
        
        # Remove existing folder if it exists
        if os.path.exists(extract_folder):
            try:
                import shutil
                shutil.rmtree(extract_folder)
                logger.info(f"Removed existing folder: {extract_folder_name}")
            except Exception as e:
                logger.warning(f"Could not remove existing folder: {e}")
        
        os.makedirs(extract_folder, exist_ok=True)
        
        try:
            # 7-Zip command: extract all files with full paths, overwrite without prompting
            cmd = [
                self.sevenzip_path,
                "x",                # Extract with full paths
                zip_file,           # Source ZIP file
                f"-o{extract_folder}",  # Output directory
                "-y"                # Yes to all prompts
            ]
            
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300  # 5 minute timeout
            )
            
            if result.returncode == 0:
                # Count extracted files
                total_files = sum([len(files) for r, d, files in os.walk(extract_folder)])
                pdf_files = len(glob.glob(os.path.join(extract_folder, "**", "*.pdf"), recursive=True))
                
                logger.info(f"✅ Extraction successful: {total_files} files ({pdf_files} PDFs)")
                logger.info(f"   Extracted to: {extract_folder_name}")
                
                return extract_folder
            else:
                logger.error(f"7-Zip extraction failed for {zip_filename}")
                logger.error(f"Error: {result.stderr}")
                return None
                
        except subprocess.TimeoutExpired:
            logger.error(f"⏰ Extraction timeout for {zip_filename}")
            return None
        except Exception as e:
            logger.error(f"❌ Extraction error for {zip_filename}: {e}")
            return None
    
    def extract_case_zip(self, case_id: str, zip_filename: str) -> Dict[str, Any]:
        """Extract ZIP file for a specific case"""
        result = {
            "case_id": case_id,
            "zip_filename": zip_filename,
            "success": False,
            "extracted_folder": None,
            "pdf_files": [],
            "total_files": 0,
            "error": None
        }
        
        # Find ZIP file
        zip_file = os.path.join(self.zip_files_dir, zip_filename)
        if not os.path.exists(zip_file):
            result["error"] = f"ZIP file not found: {zip_filename}"
            logger.error(result["error"])
            return result
        
        # Extract ZIP file
        extracted_folder = self.extract_zip_file(zip_file)
        if not extracted_folder:
            result["error"] = "Extraction failed"
            return result
        
        # Find PDF files in extracted folder
        pdf_files = []
        total_files = 0
        
        try:
            for root, dirs, files in os.walk(extracted_folder):
                total_files += len(files)
                for file in files:
                    if file.lower().endswith('.pdf'):
                        pdf_files.append(os.path.join(root, file))
            
            result.update({
                "success": True,
                "extracted_folder": extracted_folder,
                "pdf_files": pdf_files,
                "total_files": total_files
            })
            
            logger.info(f"✅ Case {case_id} extracted: {len(pdf_files)} PDFs, {total_files} total files")
            
        except Exception as e:
            result["error"] = f"Error scanning extracted files: {e}"
            logger.error(result["error"])
        
        return result
    
    def extract_multiple_cases(self, cases: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        """Extract ZIP files for multiple cases"""
        results = {}
        
        logger.info(f"Extracting {len(cases)} cases...")
        
        for case in cases:
            case_id = case.get('submission_id', '')
            zip_filename = case.get('download_documents', '')
            
            if not case_id or not zip_filename:
                logger.warning(f"Missing case ID or ZIP filename for case: {case}")
                continue
            
            logger.info(f"Extracting case {case_id}: {zip_filename}")
            result = self.extract_case_zip(case_id, zip_filename)
            results[case_id] = result
        
        successful = sum(1 for r in results.values() if r['success'])
        logger.info(f"Extraction completed: {successful}/{len(results)} successful")
        
        return results
    
    def get_extraction_status(self) -> Dict[str, Any]:
        """Get current extraction status"""
        try:
            # Find extracted folders
            extracted_folders = []
            if os.path.exists(self.extracted_data_dir):
                for item in os.listdir(self.extracted_data_dir):
                    item_path = os.path.join(self.extracted_data_dir, item)
                    if os.path.isdir(item_path) and "_Documents_" in item:
                        extracted_folders.append(item)
            
            # Count PDFs
            total_pdfs = 0
            total_files = 0
            
            for folder in extracted_folders:
                folder_path = os.path.join(self.extracted_data_dir, folder)
                for root, dirs, files in os.walk(folder_path):
                    total_files += len(files)
                    for file in files:
                        if file.lower().endswith('.pdf'):
                            total_pdfs += 1
            
            return {
                "extracted_folders": len(extracted_folders),
                "total_pdfs": total_pdfs,
                "total_files": total_files,
                "folder_names": extracted_folders,
                "extraction_directory": self.extracted_data_dir
            }
            
        except Exception as e:
            logger.error(f"Error getting extraction status: {e}")
            return {
                "extracted_folders": 0,
                "total_pdfs": 0,
                "total_files": 0,
                "folder_names": [],
                "error": str(e)
            }
    
    def find_pdfs_for_case(self, case_id: str) -> List[str]:
        """Find PDF files for a specific case"""
        pdf_files = []
        
        try:
            # Look for folders containing the case ID
            if os.path.exists(self.extracted_data_dir):
                for folder_name in os.listdir(self.extracted_data_dir):
                    if case_id in folder_name and "_Documents_" in folder_name:
                        folder_path = os.path.join(self.extracted_data_dir, folder_name)
                        if os.path.isdir(folder_path):
                            # Find PDFs in this folder
                            for root, dirs, files in os.walk(folder_path):
                                for file in files:
                                    if file.lower().endswith('.pdf'):
                                        pdf_files.append(os.path.join(root, file))
                            break
            
            logger.info(f"Found {len(pdf_files)} PDFs for case {case_id}")
            return pdf_files
            
        except Exception as e:
            logger.error(f"Error finding PDFs for case {case_id}: {e}")
            return []
    
    def cleanup_extracted_folders(self, older_than_days: int = 30):
        """Clean up old extracted folders"""
        try:
            cutoff_time = datetime.now().timestamp() - (older_than_days * 24 * 60 * 60)
            removed_count = 0
            
            if os.path.exists(self.extracted_data_dir):
                for folder_name in os.listdir(self.extracted_data_dir):
                    folder_path = os.path.join(self.extracted_data_dir, folder_name)
                    if os.path.isdir(folder_path) and "_Documents_" in folder_name:
                        # Check folder age
                        if os.path.getmtime(folder_path) < cutoff_time:
                            try:
                                import shutil
                                shutil.rmtree(folder_path)
                                removed_count += 1
                                logger.info(f"Removed old folder: {folder_name}")
                            except Exception as e:
                                logger.error(f"Failed to remove folder {folder_name}: {e}")
            
            if removed_count > 0:
                logger.info(f"🧹 Cleaned up {removed_count} old extracted folders")
                
        except Exception as e:
            logger.error(f"Error during cleanup: {e}")
