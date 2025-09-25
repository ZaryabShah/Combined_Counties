#!/usr/bin/env python3
"""
Cuyahoga County PDF Raw Data Extractor
=====================================

This script extracts ALL raw text data from every page of every PDF file
in the extracted folders. It provides complete text content without any
parsing or filtering - just pure raw data extraction.

Features:
- Extracts text from ALL pages of each PDF
- Multiple extraction methods (PyPDF2, pdfplumber, OCR)
- Handles corrupted or difficult PDFs
- Saves complete raw text for each PDF
- Creates organized output structure
- Comprehensive logging and error handling
- Progress tracking
"""

import os
import logging
import glob
import json
import shutil
from datetime import datetime
from pathlib import Path
import sys
import re
import io
from typing import List, Dict, Any, Tuple
import traceback

# Import PDF processing libraries
try:
    import PyPDF2
    import pdfplumber
except ImportError:
    print("Missing required libraries. Please install:")
    print("pip install PyPDF2 pdfplumber")
    sys.exit(1)

# Optional OCR support
OCR_AVAILABLE = False
try:
    import pytesseract
    from PIL import Image
    import fitz  # PyMuPDF
    
    # Try multiple possible Tesseract locations
    possible_tesseract_paths = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        r"C:\Users\{}\AppData\Local\Tesseract-OCR\tesseract.exe".format(os.environ.get('USERNAME', '')),
        "tesseract.exe"  # If it's in PATH
    ]
    
    tesseract_found = False
    for path in possible_tesseract_paths:
        if os.path.exists(path):
            pytesseract.pytesseract.tesseract_cmd = path
            tesseract_found = True
            break
    
    # Test if tesseract works
    if not tesseract_found:
        # Try using tesseract from PATH
        try:
            pytesseract.get_tesseract_version()
            tesseract_found = True
        except Exception:
            pass
    
    if tesseract_found:
        OCR_AVAILABLE = True
        print("✅ OCR support available with Tesseract")
    else:
        print("⚠️ Tesseract OCR engine not found")
        print("   Install from: https://github.com/UB-Mannheim/tesseract/wiki")
        print("   Or run: winget install UB-Mannheim.TesseractOCR")
        
except Exception as e:
    OCR_AVAILABLE = False
    print(f"⚠️ OCR not available: {e}")
    print("   Install with: pip install pytesseract Pillow PyMuPDF")

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('cuyahoga_pdf_extraction.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class PDFRawExtractor:
    def __init__(self):
        """Initialize the PDF raw data extractor"""
        self.base_dir = os.getcwd()
        self.extracted_data_dir = os.path.join(self.base_dir, "EXTRACTED_DATA")
        self.processed_cases_dir = os.path.join(self.base_dir, "PROCESSED_CASES")
        self.raw_data_dir = os.path.join(self.base_dir, "RAW_PDF_DATA")
        self.reports_dir = os.path.join(self.base_dir, "PDF_EXTRACTION_REPORTS")
        
        # Create output directories
        for dir_path in [self.raw_data_dir, self.reports_dir]:
            os.makedirs(dir_path, exist_ok=True)
        
        # Tracking
        self.extraction_results = []
        self.total_pdfs = 0
        self.successful_extractions = 0
        self.failed_extractions = 0
        
        logger.info(f"Raw PDF Data directory: {self.raw_data_dir}")
        logger.info(f"Reports directory: {self.reports_dir}")
        logger.info(f"OCR available: {OCR_AVAILABLE}")
    
    def find_all_pdfs(self) -> List[str]:
        """Find all PDF files in EXTRACTED_DATA and PROCESSED_CASES directories"""
        pdf_files = []
        
        # Search in EXTRACTED_DATA
        if os.path.exists(self.extracted_data_dir):
            pattern = os.path.join(self.extracted_data_dir, "**", "*.pdf")
            pdf_files.extend(glob.glob(pattern, recursive=True))
            logger.info(f"Found {len(glob.glob(pattern, recursive=True))} PDFs in EXTRACTED_DATA")
        
        # Search in PROCESSED_CASES
        if os.path.exists(self.processed_cases_dir):
            pattern = os.path.join(self.processed_cases_dir, "**", "*.pdf")
            processed_pdfs = glob.glob(pattern, recursive=True)
            pdf_files.extend(processed_pdfs)
            logger.info(f"Found {len(processed_pdfs)} PDFs in PROCESSED_CASES")
        
        # Remove duplicates and sort
        pdf_files = list(set(pdf_files))
        pdf_files.sort()
        
        logger.info(f"Total unique PDF files found: {len(pdf_files)}")
        return pdf_files
    
    def extract_text_pypdf2(self, pdf_path: str) -> Tuple[str, int, List[str]]:
        """Extract text using PyPDF2"""
        text_content = ""
        page_count = 0
        page_texts = []
        
        try:
            with open(pdf_path, 'rb') as file:
                reader = PyPDF2.PdfReader(file)
                page_count = len(reader.pages)
                
                for page_num, page in enumerate(reader.pages, 1):
                    try:
                        page_text = page.extract_text() or ""
                        page_texts.append(f"--- PAGE {page_num} (PyPDF2) ---\n{page_text}")
                        text_content += page_text + "\n"
                    except Exception as e:
                        error_msg = f"--- PAGE {page_num} (PyPDF2) ---\nERROR: {str(e)}\n"
                        page_texts.append(error_msg)
                        logger.warning(f"PyPDF2 error on page {page_num} of {os.path.basename(pdf_path)}: {e}")
                
        except Exception as e:
            error_msg = f"PyPDF2 failed completely: {str(e)}"
            logger.error(f"PyPDF2 error for {os.path.basename(pdf_path)}: {e}")
            return error_msg, 0, [error_msg]
        
        return text_content, page_count, page_texts
    
    def extract_text_pdfplumber(self, pdf_path: str) -> Tuple[str, int, List[str]]:
        """Extract text using pdfplumber with enhanced error handling"""
        text_content = ""
        page_count = 0
        page_texts = []
        
        try:
            with pdfplumber.open(pdf_path) as pdf:
                page_count = len(pdf.pages)
                
                for page_num, page in enumerate(pdf.pages, 1):
                    try:
                        # Try normal text extraction first
                        page_text = page.extract_text() or ""
                        
                        # If no text, try with different settings
                        if not page_text or len(page_text.strip()) < 10:
                            try:
                                # Try with different text extraction parameters
                                page_text = page.extract_text(
                                    x_tolerance=3,
                                    y_tolerance=3,
                                    layout=True,
                                    x_density=7.25,
                                    y_density=13
                                ) or ""
                            except Exception:
                                # If that fails, try extracting words
                                try:
                                    words = page.extract_words()
                                    page_text = ' '.join([word['text'] for word in words if 'text' in word])
                                except Exception:
                                    page_text = f"[pdfplumber: Could not extract text from page {page_num}]"
                        
                        page_texts.append(f"--- PAGE {page_num} (pdfplumber) ---\n{page_text}")
                        text_content += page_text + "\n"
                        
                    except Exception as e:
                        error_msg = f"--- PAGE {page_num} (pdfplumber) ---\nERROR: {str(e)}\n"
                        page_texts.append(error_msg)
                        logger.warning(f"pdfplumber error on page {page_num} of {os.path.basename(pdf_path)}: {e}")
                        
                        # Try to get any available text from the page
                        try:
                            # Attempt to get basic page info
                            if hasattr(page, 'chars'):
                                chars = page.chars
                                if chars:
                                    char_text = ''.join([char.get('text', '') for char in chars])
                                    if char_text:
                                        page_texts.append(f"--- PAGE {page_num} (pdfplumber-chars) ---\n{char_text}")
                                        text_content += char_text + "\n"
                        except Exception:
                            pass
                
        except Exception as e:
            error_msg = f"pdfplumber failed completely: {str(e)}"
            logger.error(f"pdfplumber error for {os.path.basename(pdf_path)}: {e}")
            return error_msg, 0, [error_msg]
        
        return text_content, page_count, page_texts
    
    def extract_text_ocr(self, pdf_path: str) -> Tuple[str, int, List[str]]:
        """Extract text using OCR (PyMuPDF + Tesseract)"""
        if not OCR_AVAILABLE:
            return "OCR not available", 0, ["OCR not available"]
        
        text_content = ""
        page_count = 0
        page_texts = []
        
        try:
            doc = fitz.open(pdf_path)
            page_count = len(doc)
            
            for page_num in range(page_count):
                try:
                    page = doc[page_num]
                    
                    # Convert page to image
                    mat = fitz.Matrix(2, 2)  # 2x zoom for better OCR quality
                    pix = page.get_pixmap(matrix=mat)
                    img_data = pix.tobytes("png")
                    img = Image.open(io.BytesIO(img_data))
                    
                    # Perform OCR
                    page_text = pytesseract.image_to_string(img, timeout=30, config='--psm 6')
                    page_texts.append(f"--- PAGE {page_num + 1} (OCR) ---\n{page_text}")
                    text_content += page_text + "\n"
                    
                except Exception as e:
                        error_msg = f"--- PAGE {page_num + 1} (OCR) ---\nERROR: {str(e)}\n"
                        page_texts.append(error_msg)
                        logger.warning(f"OCR error on page {page_num + 1} of {os.path.basename(pdf_path)}: {e}")
            
            doc.close()
            
        except Exception as e:
            error_msg = f"OCR failed completely: {str(e)}"
            logger.error(f"OCR error for {os.path.basename(pdf_path)}: {e}")
            return error_msg, 0, [error_msg]
        
        return text_content, page_count, page_texts
    
    def extract_pdf_comprehensive(self, pdf_path: str) -> Dict[str, Any]:
        """Extract text using all available methods and combine results"""
        logger.info(f"📄 Extracting: {os.path.basename(pdf_path)}")
        
        result = {
            'pdf_path': pdf_path,
            'pdf_filename': os.path.basename(pdf_path),
            'file_size': 0,
            'extraction_timestamp': datetime.now().isoformat(),
            'methods_used': [],
            'page_count': 0,
            'total_characters': 0,
            'extraction_success': False,
            'error_messages': [],
            'raw_text': {
                'pypdf2': {'text': '', 'page_texts': [], 'success': False},
                'pdfplumber': {'text': '', 'page_texts': [], 'success': False},
                'ocr': {'text': '', 'page_texts': [], 'success': False}
            },
            'combined_text': '',
            'best_extraction': 'none'
        }
        
        try:
            result['file_size'] = os.path.getsize(pdf_path)
        except Exception:
            result['file_size'] = 0
        
        # Method 1: PyPDF2
        try:
            logger.info(f"  🔧 Trying PyPDF2...")
            text, page_count, page_texts = self.extract_text_pypdf2(pdf_path)
            result['raw_text']['pypdf2'] = {
                'text': text,
                'page_texts': page_texts,
                'success': bool(text and len(text.strip()) > 50)
            }
            result['page_count'] = max(result['page_count'], page_count)
            result['methods_used'].append('PyPDF2')
            if result['raw_text']['pypdf2']['success']:
                logger.info(f"    ✅ PyPDF2 extracted {len(text)} characters")
        except Exception as e:
            error_msg = f"PyPDF2 method failed: {str(e)}"
            result['error_messages'].append(error_msg)
            logger.error(f"    ❌ PyPDF2 failed: {e}")
        
        # Method 2: pdfplumber
        try:
            logger.info(f"  🔧 Trying pdfplumber...")
            text, page_count, page_texts = self.extract_text_pdfplumber(pdf_path)
            result['raw_text']['pdfplumber'] = {
                'text': text,
                'page_texts': page_texts,
                'success': bool(text and len(text.strip()) > 50)
            }
            result['page_count'] = max(result['page_count'], page_count)
            result['methods_used'].append('pdfplumber')
            if result['raw_text']['pdfplumber']['success']:
                logger.info(f"    ✅ pdfplumber extracted {len(text)} characters")
        except Exception as e:
            error_msg = f"pdfplumber method failed: {str(e)}"
            result['error_messages'].append(error_msg)
            logger.error(f"    ❌ pdfplumber failed: {e}")
        
        # Method 3: OCR (if other methods failed or extracted very little)
        pypdf2_len = len(result['raw_text']['pypdf2']['text'].strip())
        pdfplumber_len = len(result['raw_text']['pdfplumber']['text'].strip())
        
        if OCR_AVAILABLE and (pypdf2_len < 200 or pdfplumber_len < 200):
            try:
                logger.info(f"  🔧 Trying OCR (text appears minimal)...")
                text, page_count, page_texts = self.extract_text_ocr(pdf_path)
                result['raw_text']['ocr'] = {
                    'text': text,
                    'page_texts': page_texts,
                    'success': bool(text and len(text.strip()) > 50)
                }
                result['page_count'] = max(result['page_count'], page_count)
                result['methods_used'].append('OCR')
                if result['raw_text']['ocr']['success']:
                    logger.info(f"    ✅ OCR extracted {len(text)} characters")
            except Exception as e:
                error_msg = f"OCR method failed: {str(e)}"
                result['error_messages'].append(error_msg)
                logger.error(f"    ❌ OCR failed: {e}")
        
        # Determine best extraction and create combined text
        method_scores = {
            'pypdf2': len(result['raw_text']['pypdf2']['text'].strip()),
            'pdfplumber': len(result['raw_text']['pdfplumber']['text'].strip()),
            'ocr': len(result['raw_text']['ocr']['text'].strip())
        }
        
        best_method = max(method_scores.items(), key=lambda x: x[1])
        result['best_extraction'] = best_method[0]
        
        # Create comprehensive combined text
        combined_parts = []
        combined_parts.append(f"PDF FILE: {result['pdf_filename']}")
        combined_parts.append(f"EXTRACTION TIMESTAMP: {result['extraction_timestamp']}")
        combined_parts.append(f"FILE SIZE: {result['file_size']} bytes")
        combined_parts.append(f"PAGE COUNT: {result['page_count']}")
        combined_parts.append(f"METHODS USED: {', '.join(result['methods_used'])}")
        combined_parts.append(f"BEST METHOD: {result['best_extraction']}")
        combined_parts.append("=" * 80)
        
        # Add content from all successful methods
        for method in ['pypdf2', 'pdfplumber', 'ocr']:
            if result['raw_text'][method]['success']:
                combined_parts.append(f"\n\n{'='*20} {method.upper()} EXTRACTION {'='*20}")
                combined_parts.append(result['raw_text'][method]['text'])
                
                # Add page-by-page breakdown
                if result['raw_text'][method]['page_texts']:
                    combined_parts.append(f"\n\n--- {method.upper()} PAGE-BY-PAGE BREAKDOWN ---")
                    combined_parts.extend(result['raw_text'][method]['page_texts'])
        
        result['combined_text'] = '\n'.join(combined_parts)
        result['total_characters'] = len(result['combined_text'])
        
        # Determine overall success
        result['extraction_success'] = any(
            result['raw_text'][method]['success'] 
            for method in ['pypdf2', 'pdfplumber', 'ocr']
        )
        
        if result['extraction_success']:
            logger.info(f"  ✅ Extraction successful - {result['total_characters']} total characters")
        else:
            logger.warning(f"  ⚠️ Minimal/no text extracted")
        
        return result
    
    def save_extraction_result(self, extraction_result: Dict[str, Any]) -> str:
        """Save extraction result to organized output structure"""
        pdf_filename = extraction_result['pdf_filename']
        base_name = os.path.splitext(pdf_filename)[0]
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Create output folder for this PDF
        output_folder = os.path.join(self.raw_data_dir, f"{base_name}_{timestamp}")
        os.makedirs(output_folder, exist_ok=True)
        
        # Save complete raw text file
        text_file = os.path.join(output_folder, f"{base_name}_raw_text.txt")
        with open(text_file, 'w', encoding='utf-8', errors='replace') as f:
            f.write(extraction_result['combined_text'])
        
        # Save JSON metadata
        json_file = os.path.join(output_folder, f"{base_name}_metadata.json")
        # Create a copy without the large text content for JSON
        metadata = extraction_result.copy()
        metadata['combined_text'] = f"[{len(extraction_result['combined_text'])} characters - see {base_name}_raw_text.txt]"
        
        with open(json_file, 'w', encoding='utf-8') as f:
            json.dump(metadata, f, indent=2, ensure_ascii=False)
        
        # Save individual method outputs
        for method in ['pypdf2', 'pdfplumber', 'ocr']:
            if extraction_result['raw_text'][method]['success']:
                method_file = os.path.join(output_folder, f"{base_name}_{method}.txt")
                with open(method_file, 'w', encoding='utf-8', errors='replace') as f:
                    f.write(f"METHOD: {method.upper()}\n")
                    f.write("=" * 50 + "\n\n")
                    f.write(extraction_result['raw_text'][method]['text'])
                    
                    if extraction_result['raw_text'][method]['page_texts']:
                        f.write(f"\n\n{'='*20} PAGE-BY-PAGE BREAKDOWN {'='*20}\n")
                        f.write('\n'.join(extraction_result['raw_text'][method]['page_texts']))
        
        logger.info(f"  💾 Saved to: {os.path.basename(output_folder)}")
        return output_folder
    
    def extract_all_pdfs(self):
        """Extract raw data from all PDF files"""
        # Find all PDFs
        pdf_files = self.find_all_pdfs()
        
        if not pdf_files:
            logger.warning("No PDF files found to process!")
            return
        
        self.total_pdfs = len(pdf_files)
        
        logger.info(f"🚀 Starting raw text extraction from {self.total_pdfs} PDF files")
        logger.info("=" * 80)
        
        for i, pdf_file in enumerate(pdf_files, 1):
            logger.info(f"\n[{i}/{self.total_pdfs}] Processing PDF...")
            
            try:
                # Extract text from PDF
                extraction_result = self.extract_pdf_comprehensive(pdf_file)
                
                # Save results
                output_folder = self.save_extraction_result(extraction_result)
                extraction_result['output_folder'] = output_folder
                
                # Track results
                self.extraction_results.append(extraction_result)
                
                if extraction_result['extraction_success']:
                    self.successful_extractions += 1
                else:
                    self.failed_extractions += 1
                
            except Exception as e:
                logger.error(f"Unexpected error processing {os.path.basename(pdf_file)}: {e}")
                logger.error(f"Traceback: {traceback.format_exc()}")
                self.failed_extractions += 1
        
        # Generate summary report
        self.generate_summary_report()
        
        # Final summary
        logger.info("\n" + "=" * 80)
        logger.info("🎉 PDF EXTRACTION COMPLETE")
        logger.info("=" * 80)
        logger.info(f"Total PDFs processed: {self.total_pdfs}")
        logger.info(f"Successful extractions: {self.successful_extractions}")
        logger.info(f"Failed extractions: {self.failed_extractions}")
        logger.info(f"Success rate: {(self.successful_extractions/self.total_pdfs*100):.1f}%")
        logger.info(f"📁 Raw data saved in: {self.raw_data_dir}")
        logger.info(f"📊 Reports saved in: {self.reports_dir}")
    
    def generate_summary_report(self):
        """Generate comprehensive summary report"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # JSON Report with all extraction results
        json_file = os.path.join(self.reports_dir, f"pdf_extraction_report_{timestamp}.json")
        with open(json_file, 'w', encoding='utf-8') as f:
            json.dump(self.extraction_results, f, indent=2, ensure_ascii=False)
        
        # Text Summary Report
        summary_file = os.path.join(self.reports_dir, f"extraction_summary_{timestamp}.txt")
        with open(summary_file, 'w', encoding='utf-8') as f:
            f.write("CUYAHOGA COUNTY PDF RAW DATA EXTRACTION REPORT\n")
            f.write("=" * 60 + "\n")
            f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"Total PDFs processed: {self.total_pdfs}\n")
            f.write(f"Successful extractions: {self.successful_extractions}\n")
            f.write(f"Failed extractions: {self.failed_extractions}\n")
            f.write(f"Success rate: {(self.successful_extractions/self.total_pdfs*100):.1f}%\n\n")
            
            # Method success rates
            method_stats = {'pypdf2': 0, 'pdfplumber': 0, 'ocr': 0}
            for result in self.extraction_results:
                for method in method_stats:
                    if result['raw_text'][method]['success']:
                        method_stats[method] += 1
            
            f.write("EXTRACTION METHOD SUCCESS RATES:\n")
            f.write("-" * 40 + "\n")
            for method, count in method_stats.items():
                rate = (count / self.total_pdfs * 100) if self.total_pdfs > 0 else 0
                f.write(f"  {method.upper()}: {count}/{self.total_pdfs} ({rate:.1f}%)\n")
            
            f.write("\nFILE DETAILS:\n")
            f.write("-" * 40 + "\n")
            for result in self.extraction_results:
                f.write(f"📄 {result['pdf_filename']}\n")
                f.write(f"   Size: {result['file_size']} bytes\n")
                f.write(f"   Pages: {result['page_count']}\n")
                f.write(f"   Characters extracted: {result['total_characters']}\n")
                f.write(f"   Best method: {result['best_extraction']}\n")
                f.write(f"   Success: {'✅' if result['extraction_success'] else '❌'}\n")
                if result['error_messages']:
                    f.write(f"   Errors: {'; '.join(result['error_messages'])}\n")
                f.write(f"   Output: {os.path.basename(result.get('output_folder', 'N/A'))}\n\n")
        
        # CSV Report for easy analysis
        csv_file = os.path.join(self.reports_dir, f"extraction_data_{timestamp}.csv")
        try:
            import csv
            with open(csv_file, 'w', newline='', encoding='utf-8') as f:
                fieldnames = [
                    'pdf_filename', 'file_size', 'page_count', 'total_characters',
                    'extraction_success', 'best_extraction', 'pypdf2_success',
                    'pdfplumber_success', 'ocr_success', 'methods_used', 'error_count'
                ]
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                
                for result in self.extraction_results:
                    writer.writerow({
                        'pdf_filename': result['pdf_filename'],
                        'file_size': result['file_size'],
                        'page_count': result['page_count'],
                        'total_characters': result['total_characters'],
                        'extraction_success': result['extraction_success'],
                        'best_extraction': result['best_extraction'],
                        'pypdf2_success': result['raw_text']['pypdf2']['success'],
                        'pdfplumber_success': result['raw_text']['pdfplumber']['success'],
                        'ocr_success': result['raw_text']['ocr']['success'],
                        'methods_used': '; '.join(result['methods_used']),
                        'error_count': len(result['error_messages'])
                    })
        except ImportError:
            logger.warning("CSV module not available, skipping CSV report")
        
        logger.info(f"📊 Summary reports generated:")
        logger.info(f"  📄 JSON: {os.path.basename(json_file)}")
        logger.info(f"  📝 Summary: {os.path.basename(summary_file)}")
        if 'csv' in locals():
            logger.info(f"  📊 CSV: {os.path.basename(csv_file)}")

def main():
    """Main function"""
    print("Cuyahoga County PDF Raw Data Extractor")
    print("=" * 50)
    print("This tool extracts ALL raw text data from every page of every PDF")
    print("using multiple extraction methods for maximum data recovery.")
    print()
    
    try:
        extractor = PDFRawExtractor()
        extractor.extract_all_pdfs()
        
        print(f"\n🎉 Extraction complete!")
        print(f"📁 Check the following directories:")
        print(f"   📂 Raw PDF Data: {extractor.raw_data_dir}")
        print(f"   📊 Reports: {extractor.reports_dir}")
        print()
        print("Each PDF gets its own folder with:")
        print("  • Complete raw text file")
        print("  • Individual method outputs")
        print("  • Metadata JSON file")
        print("  • Page-by-page breakdowns")
        
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        logger.error(f"Main execution error: {e}", exc_info=True)

if __name__ == "__main__":
    main()
