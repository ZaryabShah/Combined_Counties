#!/usr/bin/env python3
"""
Summit County AI Parser Module
==============================

AI-powered document parser specifically adapted for Summit County court documents.
Uses Gemini AI to extract structured data from foreclosure documents.
"""

import os
import re
import json
import time
import logging
import io
from datetime import datetime
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, asdict

# Import for PDF text extraction and OCR
try:
    import PyPDF2 # type: ignore
    import pdfplumber # type: ignore
    PDF_AVAILABLE = True
except ImportError:
    PDF_AVAILABLE = False
    logging.warning("PDF libraries not available. Install with: pip install PyPDF2 pdfplumber")

# Import for OCR fallback
try:
    import pytesseract
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter
    import fitz  # PyMuPDF for PDF to image conversion
    import numpy as np
    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False
    logging.warning("OCR libraries not available. Install with: pip install pytesseract pillow PyMuPDF numpy")

# Import for Gemini AI
try:
    import google.generativeai as genai # type: ignore
    GEMINI_AVAILABLE = True
except ImportError:
    GEMINI_AVAILABLE = False
    logging.warning("Gemini AI not available. Install with: pip install google-generativeai")

# Import configuration
try:
    from pipeline_config import (
        GEMINI_API_KEYS, MAX_RETRIES_API_ROTATION, API_FAILOVER_DELAY,
        API_RATE_LIMIT_RETRY_DELAY, AI_REQUEST_DELAY, TESSERACT_PATHS,
        ENABLE_OCR_FALLBACK
    )
except ImportError:
    # Fallback defaults
    GEMINI_API_KEYS = []
    MAX_RETRIES_API_ROTATION = 2
    API_FAILOVER_DELAY = 5
    API_RATE_LIMIT_RETRY_DELAY = 10
    AI_REQUEST_DELAY = 2
    TESSERACT_PATHS = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        "tesseract.exe"
    ]
    ENABLE_OCR_FALLBACK = True

logger = logging.getLogger(__name__)

@dataclass
class ParsedSummitCaseData:
    """Structured data extracted from Summit County legal documents"""
    case_number: Optional[str] = None
    filing_date: Optional[str] = None
    case_type: Optional[str] = None
    court: Optional[str] = None
    county: str = "SUMMIT"
    plaintiff: Optional[str] = None
    primary_defendant: Optional[str] = None
    all_defendants: List[str] = None
    property_address: Optional[str] = None
    parcel_number: Optional[str] = None
    lien_holder: Optional[str] = None
    tax_certificate_number: Optional[str] = None
    tax_certificate_sale_date: Optional[str] = None
    redemption_price: Optional[str] = None
    redemption_good_through: Optional[str] = None
    interest_rate_percent: Optional[float] = None
    judgment_amount: Optional[str] = None
    attorneys: List[Dict[str, Optional[str]]] = None
    document_type: Optional[str] = None
    extraction_method: str = "gemini_ai"
    processed_at: Optional[str] = None
    source_files: List[str] = None
    ai_confidence: Optional[str] = None
    processing_notes: List[str] = None
    statutes: List[str] = None
    relief_requested: List[str] = None
    exhibits: List[str] = None
    
    def __post_init__(self):
        if self.all_defendants is None:
            self.all_defendants = []
        if self.attorneys is None:
            self.attorneys = []
        if self.source_files is None:
            self.source_files = []
        if self.processing_notes is None:
            self.processing_notes = []
        if self.statutes is None:
            self.statutes = []
        if self.relief_requested is None:
            self.relief_requested = []
        if self.exhibits is None:
            self.exhibits = []

class SummitAIParser:
    """AI parser specifically designed for Summit County court documents"""
    
    def __init__(self, api_keys: Optional[List[str]] = None):
        """
        Initialize AI parser with multiple API keys for failover
        
        Args:
            api_keys: List of Gemini API keys. Uses config if None provided.
        """
        self.api_keys = api_keys or GEMINI_API_KEYS
        self.current_key_index = 0
        self.api_requests = 0
        self.successful_requests = 0
        self.failed_requests = 0
        self.failed_keys = set()  # Track permanently failed keys
        
        if not GEMINI_AVAILABLE:
            raise ImportError("Gemini AI not available. Install with: pip install google-generativeai")
        
        if not PDF_AVAILABLE:
            raise ImportError("PDF libraries not available. Install with: pip install PyPDF2 pdfplumber")
        
        if not self.api_keys:
            raise ValueError("No API keys provided. Please configure GEMINI_API_KEYS in pipeline_config.py")
        
        # Initialize with first working API key
        self.model = None
        self._setup_next_api_key()
    
    def _setup_next_api_key(self) -> bool:
        """
        Setup the next available API key
        
        Returns:
            bool: True if successful, False if no more keys available
        """
        available_keys = [i for i in range(len(self.api_keys)) if i not in self.failed_keys]
        
        if not available_keys:
            logger.error("❌ All API keys have failed")
            return False
        
        # Try next available key
        if self.current_key_index in self.failed_keys:
            self.current_key_index = available_keys[0]
        elif self.current_key_index >= len(self.api_keys):
            self.current_key_index = available_keys[0]
        
        try:
            api_key = self.api_keys[self.current_key_index]
            masked_key = f"{api_key[:10]}...{api_key[-4:]}" if len(api_key) > 14 else "****"
            logger.info(f"Setting up API key {self.current_key_index + 1}/{len(self.api_keys)}: {masked_key}")
            
            genai.configure(api_key=api_key)
            self.model = genai.GenerativeModel('gemini-1.5-flash')
            
            # Test the connection
            self._test_api_connection()
            logger.info(f"API key {self.current_key_index + 1} connection successful")
            return True
            
        except Exception as e:
            logger.error(f"API key {self.current_key_index + 1} failed: {e}")
            self.failed_keys.add(self.current_key_index)
            
            # Try next key
            remaining_keys = [i for i in range(len(self.api_keys)) if i not in self.failed_keys]
            if remaining_keys:
                self.current_key_index = remaining_keys[0]
                return self._setup_next_api_key()
            
            return False
    
    def _rotate_api_key(self) -> bool:
        """
        Rotate to the next API key
        
        Returns:
            bool: True if successful, False if no more keys available
        """
        logger.warning(f"Rotating from API key {self.current_key_index + 1}")
        
        # Mark current key as failed (temporarily)
        available_keys = [i for i in range(len(self.api_keys)) if i not in self.failed_keys and i != self.current_key_index]
        
        if not available_keys:
            logger.error("No more API keys available for rotation")
            return False
        
        self.current_key_index = available_keys[0]
        return self._setup_next_api_key()
    
    def _test_api_connection(self):
        """Test API connection with a simple request"""
        try:
            response = self.model.generate_content("Test")
            return True
        except Exception as e:
            logger.error(f"API connection test failed: {e}")
            raise
    
    def extract_text_from_pdf(self, pdf_path: str) -> str:
        """Extract text from PDF using comprehensive multi-method approach"""
        if not os.path.exists(pdf_path):
            logger.error(f"PDF file not found: {pdf_path}")
            return ""
        
        # Use comprehensive extraction method
        extraction_result = self._extract_pdf_comprehensive(pdf_path)
        
        # Return the best available text
        if extraction_result['extraction_success']:
            logger.info(f"Comprehensive extraction: {extraction_result['total_characters']} characters using {extraction_result['best_extraction']}")
            return extraction_result['combined_text']
        else:
            logger.error(f"Failed to extract meaningful text from {pdf_path}")
            return ""
    
    def _extract_pdf_comprehensive(self, pdf_path: str) -> Dict[str, Any]:
        """Extract text using all available methods and combine results - adapted from Cuyahoga extractor"""
        logger.info(f"Starting comprehensive extraction: {os.path.basename(pdf_path)}")
        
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
            logger.info(f"  Trying PyPDF2...")
            text, page_count, page_texts = self._extract_text_pypdf2(pdf_path)
            result['raw_text']['pypdf2'] = {
                'text': text,
                'page_texts': page_texts,
                'success': bool(text and len(text.strip()) > 50)
            }
            result['page_count'] = max(result['page_count'], page_count)
            result['methods_used'].append('PyPDF2')
            if result['raw_text']['pypdf2']['success']:
                logger.info(f"    PyPDF2 extracted {len(text)} characters")
        except Exception as e:
            error_msg = f"PyPDF2 method failed: {str(e)}"
            result['error_messages'].append(error_msg)
            logger.error(f"    PyPDF2 failed: {e}")
        
        # Method 2: pdfplumber
        try:
            logger.info(f"  Trying pdfplumber...")
            text, page_count, page_texts = self._extract_text_pdfplumber(pdf_path)
            result['raw_text']['pdfplumber'] = {
                'text': text,
                'page_texts': page_texts,
                'success': bool(text and len(text.strip()) > 50)
            }
            result['page_count'] = max(result['page_count'], page_count)
            result['methods_used'].append('pdfplumber')
            if result['raw_text']['pdfplumber']['success']:
                logger.info(f"    pdfplumber extracted {len(text)} characters")
        except Exception as e:
            error_msg = f"pdfplumber method failed: {str(e)}"
            result['error_messages'].append(error_msg)
            logger.error(f"    pdfplumber failed: {e}")
        
        # Method 3: OCR - ALWAYS try OCR to get maximum text extraction
        if OCR_AVAILABLE:
            try:
                logger.info(f"  Trying enhanced OCR...")
                text, page_count, page_texts = self._extract_text_with_ocr(pdf_path)
                result['raw_text']['ocr'] = {
                    'text': text,
                    'page_texts': page_texts,
                    'success': bool(text and len(text.strip()) > 50)
                }
                result['page_count'] = max(result['page_count'], page_count)
                result['methods_used'].append('OCR')
                if result['raw_text']['ocr']['success']:
                    logger.info(f"    OCR extracted {len(text)} characters")
            except Exception as e:
                error_msg = f"OCR method failed: {str(e)}"
                result['error_messages'].append(error_msg)
                logger.error(f"    OCR failed: {e}")
        else:
            logger.warning("  OCR not available - install pytesseract, pillow, and PyMuPDF")
        
        # Determine best extraction and create combined text
        method_scores = {
            'pypdf2': len(result['raw_text']['pypdf2']['text'].strip()),
            'pdfplumber': len(result['raw_text']['pdfplumber']['text'].strip()),
            'ocr': len(result['raw_text']['ocr']['text'].strip())
        }
        
        best_method = max(method_scores.items(), key=lambda x: x[1])
        result['best_extraction'] = best_method[0]
        
        # Use the best extraction as the primary text
        best_text = result['raw_text'][result['best_extraction']]['text']
        result['combined_text'] = best_text
        result['total_characters'] = len(result['combined_text'])
        
        # Determine overall success
        result['extraction_success'] = any(
            result['raw_text'][method]['success'] 
            for method in ['pypdf2', 'pdfplumber', 'ocr']
        )
        
        if result['extraction_success']:
            logger.info(f"  Comprehensive extraction successful - {result['total_characters']} total characters")
        else:
            logger.warning(f"  Minimal/no text extracted")
        
        return result
    
    def _extract_text_pypdf2(self, pdf_path: str):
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
    
    def _extract_text_pdfplumber(self, pdf_path: str):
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
    
    def _extract_text_ocr_comprehensive(self, pdf_path: str):
        """Extract text using OCR (PyMuPDF + Tesseract)"""
        if not OCR_AVAILABLE:
            return "OCR not available", 0, ["OCR not available"]
        
        text_content = ""
        page_count = 0
        page_texts = []
        
        try:
            import fitz
            doc = fitz.open(pdf_path)
            page_count = len(doc)
            
            for page_num in range(min(page_count, 10)):  # Limit to first 10 pages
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
    
    def _extract_text_with_enhanced_ocr(self, pdf_path: str) -> str:
        """Enhanced OCR text extraction with better quality for scanned documents"""
        if not OCR_AVAILABLE:
            logger.warning("OCR libraries not available")
            return ""
        
        try:
            import fitz  # PyMuPDF
            import numpy as np
            
            # Configure Tesseract path
            for tesseract_path in TESSERACT_PATHS:
                if os.path.exists(tesseract_path):
                    pytesseract.pytesseract.tesseract_cmd = tesseract_path
                    logger.info(f"Using Tesseract at: {tesseract_path}")
                    break
            
            # Open PDF and extract text page by page
            pdf_document = fitz.open(pdf_path)
            all_text = []
            
            logger.info(f"PDF opened: {len(pdf_document)} pages")
            
            for page_num in range(min(len(pdf_document), 10)):  # Limit to first 10 pages for performance
                page = pdf_document.load_page(page_num)
                
                # Try direct text extraction first
                direct_text = page.get_text()
                if len(direct_text.strip()) > 100:  # Good text extraction
                    logger.info(f"Page {page_num + 1}: Direct text extraction sufficient ({len(direct_text)} chars)")
                    all_text.append(direct_text)
                    continue
                
                logger.info(f"--- Processing Page {page_num + 1} ---")
                logger.info(f"Direct text extraction: {len(direct_text)} characters")
                logger.info(f"Direct extraction insufficient, trying OCR...")
                
                # Convert page to image for OCR
                mat = fitz.Matrix(2.0, 2.0)  # Higher resolution for better OCR
                pix = page.get_pixmap(matrix=mat)
                img_data = pix.tobytes("png")
                
                # Convert to PIL Image
                image = Image.open(io.BytesIO(img_data))
                logger.info(f"Image size: {image.size}")
                
                # Enhance image for better OCR
                enhanced_image = self._enhance_image_for_ocr(image)
                
                # Extract text using OCR with high-quality settings
                custom_config = r'--oem 3 --psm 6 -c tessedit_char_whitelist=0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz.,()[]{}:;-_@#$%&*+=<>?/|\\"\'` '
                ocr_text = pytesseract.image_to_string(enhanced_image, config=custom_config)
                
                logger.info(f"OCR extracted: {len(ocr_text)} characters")
                
                if ocr_text.strip():
                    all_text.append(ocr_text)
                    
                    # Show sample of extracted text
                    sample_text = ocr_text[:400].replace('\n', ' ')
                    logger.info(f"Sample OCR text:")
                    logger.info("----------------------------------------")
                    logger.info(sample_text + "...")
                    logger.info("----------------------------------------")
            
            pdf_document.close()
            
            # Combine all text
            combined_text = "\n".join(all_text)
            logger.info(f"Total extracted text: {len(combined_text)} characters")
            logger.info(f"Lines: {len(combined_text.splitlines())}")
            
            return combined_text
            
        except Exception as e:
            logger.error(f"Enhanced OCR failed for {pdf_path}: {e}")
            return ""
    
    def _extract_text_with_ocr(self, pdf_path: str):
        """Extract text using OCR as fallback method - enhanced version"""
        if not OCR_AVAILABLE:
            logger.warning("OCR libraries not available")
            return "", 0, ["OCR not available"]
        
        try:
            # Configure Tesseract path with better detection
            tesseract_configured = False
            for tesseract_path in TESSERACT_PATHS:
                if os.path.exists(tesseract_path):
                    pytesseract.pytesseract.tesseract_cmd = tesseract_path
                    logger.info(f"Using Tesseract at: {tesseract_path}")
                    tesseract_configured = True
                    break
            
            if not tesseract_configured:
                # Try to use from PATH
                try:
                    pytesseract.get_tesseract_version()
                    logger.info("Using Tesseract from PATH")
                    tesseract_configured = True
                except Exception:
                    logger.error("Tesseract not found in configured paths or PATH")
                    return "", 0, ["Tesseract not found"]
            
            # Convert PDF to images and extract text
            doc = fitz.open(pdf_path)
            full_text = []
            page_texts = []
            page_count = len(doc)
            
            # Process all pages (not limited to 10)
            logger.info(f"Processing {page_count} pages with OCR")
            
            for page_num in range(page_count):
                try:
                    page = doc.load_page(page_num)
                    
                    # Use higher resolution for better OCR accuracy
                    mat = fitz.Matrix(2.0, 2.0)  # 2x resolution
                    pix = page.get_pixmap(matrix=mat)
                    img_data = pix.tobytes("png")
                    
                    # Convert to PIL Image
                    img = Image.open(io.BytesIO(img_data))
                    
                    # Enhance image for better OCR
                    enhanced_img = self._enhance_image_for_ocr(img)
                    
                    # Extract text using Tesseract with optimized config
                    page_text = pytesseract.image_to_string(
                        enhanced_img, 
                        timeout=60,
                        config='--psm 6 --oem 3 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.,()-:/$%#@&*+=[]{}|~`^_<>; \n'
                    )
                    
                    if page_text.strip():
                        page_text = page_text.strip()
                        full_text.append(page_text)
                        page_texts.append(f"--- PAGE {page_num + 1} (OCR) ---\n{page_text}")
                        logger.debug(f"OCR page {page_num + 1}: {len(page_text)} characters")
                    else:
                        logger.warning(f"OCR page {page_num + 1}: No text extracted")
                        
                except Exception as e:
                    error_msg = f"--- PAGE {page_num + 1} (OCR) ---\nERROR: {str(e)}\n"
                    page_texts.append(error_msg)
                    logger.warning(f"OCR error on page {page_num + 1}: {e}")
            
            doc.close()
            extracted_text = "\n".join(full_text)
            logger.info(f"OCR extracted {len(extracted_text)} characters from {len(full_text)} successful pages")
            return extracted_text, page_count, page_texts
                
        except Exception as e:
            logger.error(f"OCR extraction failed: {e}")
            return f"OCR failed: {str(e)}", 0, [f"OCR failed: {str(e)}"]
    
    def _enhance_image_for_ocr(self, image: 'Image') -> 'Image':
        """Enhance image quality for better OCR results"""
        try:
            # Convert to RGB first, then to grayscale for better processing
            image = image.convert('RGB')
            image = image.convert('L')
            
            # Enhance contrast for better text separation
            enhancer = ImageEnhance.Contrast(image)
            image = enhancer.enhance(1.5)
            
            # Enhance sharpness for clearer text
            enhancer = ImageEnhance.Sharpness(image)
            image = enhancer.enhance(1.2)
            
            # Optional: Apply threshold for black and white conversion
            # This can help with poor quality scans
            import numpy as np
            img_array = np.array(image)
            threshold = np.mean(img_array)
            img_array = np.where(img_array > threshold, 255, 0)
            image = Image.fromarray(img_array.astype(np.uint8))
            
            return image
        except Exception as e:
            logger.warning(f"Image enhancement failed: {e}")
            return image  # Return original image if enhancement fails
    
    def _create_summit_prompt(self, content: str) -> str:
        """Create a detailed extraction prompt optimized for Summit County legal documents with OCR text"""
        
        prompt = f"""You are an expert legal document parser specializing in Summit County, Ohio court documents. This text was extracted using OCR, so there may be scanning artifacts, character recognition errors, and formatting issues. Look past OCR errors to find the actual legal information.

IMPORTANT: The text contains OCR artifacts. Common OCR errors to correct:
- "ALISONE" → "ALISON E." 
- "(408)506-B668" → "(408)596-6563" or "(408)596-6568"
- "Jegal@upstart.com" → "legal@upstart.com"
- "CiownAsBelMeniayeretit,LLC" → "Crown Asset Management, LLC"
- "SummitCountyClerkofCourts" → "Summit County Clerk of Courts"
- "KELLYARGY RIOU" → "KELLY ARGYRIOU"
- "$43,101.20" may appear as fragmented numbers
- "PORN," might be a scan artifact, ignore such artifacts

TASK: Extract ALL relevant information from this Summit County legal document and return it as valid JSON.

DOCUMENT CONTENT (OCR EXTRACTED):
{content}

REQUIRED JSON OUTPUT FORMAT:
{{
    "case_number": "Extract case number (look for CV-2025-08-XXXX or similar patterns)",
    "filing_date": "Extract filing date in YYYY-MM-DD format if available",
    "case_type": "Classify as: FORECLOSURE, TAX_LIEN_FORECLOSURE, DEBT_COLLECTION, QUIET_TITLE, PERSONAL_INJURY, GARNISHMENT, or OTHER",
    "court": "Extract full court name (typically Summit County Court of Common Pleas)",
    "plaintiff": "Extract plaintiff name (look for companies like Crown Asset Management, Upstart Network, etc.)",
    "primary_defendant": "Extract first/main defendant name (clean OCR errors)",
    "all_defendants": ["List ALL defendant names found, correcting OCR errors"],
    "property_address": "Extract property address if this involves real estate (look for street addresses)",
    "parcel_number": "Extract parcel number/PPN if available", 
    "lien_holder": "Extract lien holder information if tax foreclosure",
    "tax_certificate_number": "Extract tax certificate number if applicable",
    "tax_certificate_sale_date": "Extract tax sale date if applicable",
    "redemption_price": "Extract redemption price/amount (format: $X,XXX.XX)",
    "redemption_good_through": "Extract redemption period end date",
    "interest_rate_percent": "Extract interest rate as decimal (e.g., 5.5 for 5.5%)",
    "judgment_amount": "Extract monetary judgment amount (look for dollar amounts like $43,101.20 or balance due amounts)",
    "attorneys": [
        {{
            "name": "Attorney full name (correct OCR errors)",
            "prosecutor_name": "Prosecutor name if applicable",
            "office": "Law firm/prosecutor office name (e.g., Crown Asset Management, LLC)",
            "assistant_name": "Assistant prosecutor name if applicable", 
            "bar_number": "Bar registration number",
            "title": "Attorney title/position",
            "address": "Office address (look for street addresses, city, state)",
            "phone": "Phone number (correct OCR errors, look for (xxx) xxx-xxxx patterns)",
            "email": "Email address (correct OCR errors, look for @domain patterns)"
        }}
    ],
    "document_type": "Specific document type (e.g., FORECLOSURE_COMPLAINT, TAX_LIEN_FORECLOSURE, GARNISHMENT_PACKET, DEBT_COLLECTION_SUIT)",
    "statutes": ["List of Ohio Revised Code sections referenced (e.g., R.C. 323.25)"],
    "relief_requested": ["List types of relief requested (e.g., foreclosure, sheriff sale)"],
    "exhibits": ["List exhibits referenced (e.g., Exhibit A, Exhibit B)"],
    "ai_confidence": "HIGH/MEDIUM/LOW based on data clarity and OCR quality"
}}

EXTRACTION STRATEGY FOR OCR TEXT:
1. PATTERN RECOGNITION: Look for partial words and piece them together
2. CONTEXT CLUES: Use surrounding text to understand meaning
3. KNOWN ENTITIES: Crown Asset Management, Upstart Network, Cross River Bank are common
4. CONTACT INFO: Email patterns (@), phone patterns ((xxx)), addresses (street numbers)
5. FINANCIAL DATA: Look for $, balance, amount, judgment keywords followed by numbers
6. LEGAL STRUCTURE: Plaintiff vs Defendant, Court headers, case numbers
7. IGNORE ARTIFACTS: Skip obvious scan errors and focus on legal content
8. EMAIL ASSOCIATION: Match email domains to law firms (e.g., tt-law.com = Thomas & Thomas)

SPECIFIC SEARCH TARGETS:
- Plaintiff: "Crown Asset Management" or variations
- Defendant: Name after "vs" or "Defendant" 
- Account Info: "Cross River Bank", account numbers, balances
- Contact: Phone numbers, email addresses, office addresses
- Money: Dollar amounts, judgment amounts, balance due
- Property: Street addresses, parcel numbers

EMAIL-TO-FIRM MATCHING RULES:
- tt-law.com OR thomaslaw.com → Thomas & Thomas Attorneys at Law
- crownasset.com OR crown-asset.com → Crown Asset Management
- upstart.com → Upstart Network Inc
- Look for emails near attorney names and associate them correctly
- If email domain abbreviates firm name, connect them (e.g., "rick@tt-law.com" goes with Thomas & Thomas)

Return ONLY valid JSON - no explanations or markdown.

JSON:"""
        
        return prompt
    
    def _smart_content_truncation(self, content: str, max_length: int) -> str:
        """Smart truncation that preserves important legal information for OCR content"""
        
        # Enhanced for OCR text - look for key information patterns
        lines = content.split('\n')
        important_sections = []
        
        # Score each line based on importance - enhanced for OCR
        scored_lines = []
        for i, line in enumerate(lines):
            score = 0
            line_clean = line.strip().lower()
            
            # Critical company/party names - very high priority
            if any(term in line_clean for term in [
                'crown asset management', 'crownasset', 'crownassetmanagement',
                'kelly argyriou', 'kellyargyriou', 'mccarty', 'alisone'
            ]):
                score += 50
            
            # Critical amounts and financial info
            if any(term in line_clean for term in [
                '43,101', '43101', '$43', 'balance', 'amount', 'owing', 'due'
            ]):
                score += 40
            
            # Contact information
            if any(term in line_clean for term in [
                'legal@upstart', '@upstart', '(408)', 'email:', 'telephone', 'phone'
            ]):
                score += 35
            
            # Legal document keywords
            if any(term in line_clean for term in [
                'complaint', 'plaintiff', 'defendant', 'foreclosure', 'vs.', 'v.'
            ]):
                score += 30
            
            # Account and bank information
            if any(term in line_clean for term in [
                'cross river', 'account', 'upstart', 'network'
            ]):
                score += 25
            
            # Court and case information
            if any(term in line_clean for term in [
                'cv-2025', 'case', 'court', 'summit county', 'common pleas'
            ]):
                score += 20
            
            # Property and legal details
            if any(term in line_clean for term in [
                'property', 'address', 'parcel', 'attorney', 'counsel'
            ]):
                score += 15
            
            # Standard legal terms
            if any(term in line_clean for term in [
                'wherefore', 'pursuant', 'judgment', 'relief', 'exhibit'
            ]):
                score += 10
            
            # Position bonus - first 40% of document is more important
            if i < len(lines) * 0.4:
                score += 5
            
            # Penalty for very repetitive headers
            if line_clean.count('tavia') > 0 and line_clean.count('galonski') > 0:
                score -= 5
            
            # Length bonus for substantial content
            if len(line_clean) > 50:
                score += 2
            
            scored_lines.append((score, i, line))
        
        # Sort by score (descending) then by position
        scored_lines.sort(key=lambda x: (-x[0], x[1]))
        
        # Select lines until we reach max_length
        selected_lines = []
        current_length = 0
        
        for score, position, line in scored_lines:
            if current_length + len(line) + 1 <= max_length:
                selected_lines.append((position, line))
                current_length += len(line) + 1
            else:
                # If this line contains critical information, try to fit a truncated version
                if score > 30:  # Only for high-priority lines
                    remaining_space = max_length - current_length - 1
                    if remaining_space > 50:  # Only if we have reasonable space
                        truncated_line = line[:remaining_space]
                        selected_lines.append((position, truncated_line))
                break
        
        # Sort selected lines by original position to maintain document flow
        selected_lines.sort(key=lambda x: x[0])
        
        # Rejoin content
        preserved_text = '\n'.join([line for pos, line in selected_lines])
        
        logger.info(f"Smart OCR truncation: {len(content)} -> {len(preserved_text)} characters")
        logger.info(f"Preserved {len(selected_lines)} lines out of {len(lines)} total lines")
        
        return preserved_text
    
    def _make_ai_request(self, content: str) -> Optional[Dict[str, Any]]:
        """Make AI request with error handling, retries, and API key rotation"""
        max_retries_per_key = MAX_RETRIES_API_ROTATION
        max_content_length = 48000  # Increased to handle full OCR content better
        
        # Smart content processing for large OCR text
        if len(content) > max_content_length:
            logger.warning(f"Content too long ({len(content)} chars), applying smart truncation to {max_content_length}")
            content = self._smart_content_truncation(content, max_content_length)
        
        # Try each available API key
        attempted_keys = set()
        
        while len(attempted_keys) < len(self.api_keys):
            if self.current_key_index in self.failed_keys:
                if not self._rotate_api_key():
                    break
            
            attempted_keys.add(self.current_key_index)
            
            for attempt in range(max_retries_per_key):
                try:
                    if not self.model:
                        if not self._setup_next_api_key():
                            break
                    
                    logger.info(f"🤖 Making AI request (attempt {attempt + 1}/{max_retries_per_key}, key {self.current_key_index + 1})")
                    
                    prompt = self._create_summit_prompt(content)
                    response = self.model.generate_content(prompt)
                    
                    if response and response.text:
                        self.api_requests += 1
                        self.successful_requests += 1
                        
                        # Extract JSON from response
                        parsed_response = self._extract_json_from_response(response.text)
                        if parsed_response:
                            logger.info("✅ AI request successful")
                            time.sleep(AI_REQUEST_DELAY)  # Rate limiting
                            return parsed_response
                        else:
                            logger.warning("⚠️ AI returned invalid JSON")
                    
                except Exception as e:
                    self.api_requests += 1
                    self.failed_requests += 1
                    
                    error_msg = str(e).lower()
                    if "rate limit" in error_msg or "quota" in error_msg:
                        logger.warning(f"⏱️ Rate limit hit: {e}")
                        time.sleep(API_RATE_LIMIT_RETRY_DELAY)
                    elif "api key" in error_msg or "unauthorized" in error_msg:
                        logger.error(f"🔑 API key failed: {e}")
                        self.failed_keys.add(self.current_key_index)
                        break  # Try next key
                    else:
                        logger.error(f"❌ AI request failed: {e}")
                        time.sleep(API_FAILOVER_DELAY)
            
            # Try next API key
            if not self._rotate_api_key():
                break
        
        logger.error("All AI request attempts failed with all available API keys")
        return None
    
    def _make_chunked_ai_request(self, content: str, chunk_size: int = 24000) -> Optional[Dict[str, Any]]:
        """
        Make AI request with chunked processing for very large content.
        Splits content into overlapping chunks and merges results.
        """
        if len(content) <= 48000:  # Use regular processing for smaller content
            return self._make_ai_request(content)
        
        logger.info(f"📚 Content too large ({len(content)} chars), using chunked processing")
        logger.info(f"📄 Splitting into chunks of {chunk_size} characters with overlap")
        
        # Split content into overlapping chunks
        chunks = []
        overlap = 2000  # Overlap to maintain context
        
        for i in range(0, len(content), chunk_size - overlap):
            chunk_end = min(i + chunk_size, len(content))
            chunk = content[i:chunk_end]
            chunks.append(chunk)
            
            if chunk_end >= len(content):
                break
        
        logger.info(f"📝 Created {len(chunks)} chunks for processing")
        
        # Process each chunk and collect results
        all_results = []
        successful_chunks = 0
        
        for i, chunk in enumerate(chunks, 1):
            logger.info(f"🔄 Processing chunk {i}/{len(chunks)} ({len(chunk)} chars)")
            
            try:
                chunk_result = self._make_ai_request(chunk)
                if chunk_result:
                    all_results.append(chunk_result)
                    successful_chunks += 1
                    logger.info(f"✅ Chunk {i} processed successfully")
                else:
                    logger.warning(f"⚠️ Chunk {i} failed to process")
                    
                # Small delay between chunks
                time.sleep(1)
                
            except Exception as e:
                logger.error(f"❌ Error processing chunk {i}: {e}")
                continue
        
        if not all_results:
            logger.error("❌ All chunks failed to process")
            return None
        
        logger.info(f"📊 Successfully processed {successful_chunks}/{len(chunks)} chunks")
        
        # Merge results from all chunks
        merged_result = self._merge_chunk_results(all_results)
        
        if merged_result:
            logger.info("✅ Chunked processing completed successfully")
            return merged_result
        else:
            logger.error("❌ Failed to merge chunk results")
            return None
    
    def _merge_chunk_results(self, results: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """
        Merge results from multiple chunks into a single comprehensive result.
        Takes the best information from each chunk.
        """
        if not results:
            return None
        
        if len(results) == 1:
            return results[0]
        
        logger.info(f"🔄 Merging {len(results)} chunk results")
        
        # Start with the first result as base
        merged = results[0].copy()
        
        # Merge information from other chunks
        for result in results[1:]:
            # Merge attorneys (avoid duplicates)
            if 'attorneys' in result and result['attorneys']:
                merged_attorneys = merged.get('attorneys', [])
                
                for new_attorney in result['attorneys']:
                    # Check if attorney already exists (by name)
                    existing = False
                    for existing_attorney in merged_attorneys:
                        if (existing_attorney.get('name', '').lower() == 
                            new_attorney.get('name', '').lower()):
                            # Merge additional info (email, phone, etc.)
                            if not existing_attorney.get('email') and new_attorney.get('email'):
                                existing_attorney['email'] = new_attorney['email']
                            if not existing_attorney.get('phone') and new_attorney.get('phone'):
                                existing_attorney['phone'] = new_attorney['phone']
                            existing = True
                            break
                    
                    if not existing:
                        merged_attorneys.append(new_attorney)
                
                merged['attorneys'] = merged_attorneys
            
            # Update fields if they were empty/null in the base result
            for key, value in result.items():
                if key == 'attorneys':  # Already handled above
                    continue
                
                if not merged.get(key) and value:
                    merged[key] = value
        
        # Update confidence based on merged data completeness
        filled_fields = sum(1 for v in merged.values() if v and v != 'Unknown')
        total_fields = len(merged)
        
        if filled_fields / total_fields > 0.8:
            merged['ai_confidence'] = 'HIGH'
        elif filled_fields / total_fields > 0.5:
            merged['ai_confidence'] = 'MEDIUM'
        else:
            merged['ai_confidence'] = 'LOW'
        
        logger.info(f"✅ Merged result with {filled_fields}/{total_fields} fields filled")
        return merged
    
    def _extract_json_from_response(self, response_text: str) -> Optional[Dict[str, Any]]:
        """Extract and validate JSON from AI response"""
        try:
            # Find JSON in response
            json_match = re.search(r'```json\s*(.*?)\s*```', response_text, re.DOTALL)
            if json_match:
                json_str = json_match.group(1)
            else:
                # Look for JSON without markdown
                json_match = re.search(r'\{.*\}', response_text, re.DOTALL)
                if json_match:
                    json_str = json_match.group(0)
                else:
                    json_str = response_text
            
            # Parse JSON
            parsed_data = json.loads(json_str)
            return parsed_data
            
        except json.JSONDecodeError as e:
            logger.warning(f"JSON decode error: {e}")
            # Try to repair JSON
            return self._attempt_json_repair(response_text)
        except Exception as e:
            logger.error(f"Error extracting JSON: {e}")
            return None
    
    def _attempt_json_repair(self, response_text: str) -> Optional[Dict[str, Any]]:
        """Attempt to repair malformed JSON"""
        try:
            # Common fixes
            response_text = re.sub(r',\s*}', '}', response_text)  # Remove trailing commas
            response_text = re.sub(r',\s*]', ']', response_text)  # Remove trailing commas in arrays
            
            # Try parsing again
            json_match = re.search(r'\{.*\}', response_text, re.DOTALL)
            if json_match:
                return json.loads(json_match.group(0))
        except:
            pass
        
        logger.error("JSON repair failed")
        return None
    
    def _create_fallback_data(self, content: str, pdf_files: List[str]) -> Dict[str, Any]:
        """Create fallback data when AI parsing fails"""
        logger.info("Using fallback regex-based extraction for Summit County")
        
        fallback_data = {
            "case_number": None,
            "filing_date": None,
            "case_type": "OTHER",
            "court": "SUMMIT COUNTY COURT OF COMMON PLEAS",
            "county": "SUMMIT",
            "plaintiff": None,
            "primary_defendant": None,
            "all_defendants": [],
            "property_address": None,
            "parcel_number": None,
            "lien_holder": None,
            "tax_certificate_number": None,
            "tax_certificate_sale_date": None,
            "redemption_price": None,
            "redemption_good_through": None,
            "interest_rate_percent": None,
            "judgment_amount": None,
            "attorneys": [],
            "document_type": "UNKNOWN",
            "statutes": [],
            "relief_requested": [],
            "exhibits": [],
            "ai_confidence": "LOW"
        }
        
        # Basic regex extractions for Summit County
        # Case number (CV-YYYY-XX-XXXX format)
        case_match = re.search(r'(CV[-\s]*\d{4}[-\s]*\d{2}[-\s]*\d+)', content, re.I)
        if case_match:
            fallback_data["case_number"] = case_match.group(1)
        
        # Plaintiff (line before "vs." or "v.")
        plaintiff_match = re.search(r'^([^v\n]+?)\s+(?:vs?\.|v\.)', content, re.MULTILINE | re.IGNORECASE)
        if plaintiff_match:
            fallback_data["plaintiff"] = plaintiff_match.group(1).strip()
        
        # Check for tax foreclosure indicators
        if re.search(r'tax|lien|redemption|certificate', content, re.I):
            fallback_data["case_type"] = "TAX_LIEN_FORECLOSURE"
        elif re.search(r'foreclos', content, re.I):
            fallback_data["case_type"] = "FORECLOSURE"
        
        return fallback_data
    
    def parse_case_pdfs(self, case_id: str, pdf_files: List[str]) -> ParsedSummitCaseData:
        """Parse all PDF files for a case and combine results"""
        logger.info(f"Parsing Summit County case {case_id} with {len(pdf_files)} PDFs")
        
        if not pdf_files:
            logger.warning("No PDF files provided for parsing")
            return ParsedSummitCaseData(
                case_number=case_id,
                processed_at=datetime.now().isoformat(),
                source_files=[],
                ai_confidence="LOW",
                processing_notes=["No PDF files provided"]
            )
        
        # Extract text from all PDFs
        combined_text = ""
        successful_extractions = 0
        
        for pdf_file in pdf_files:
            logger.info(f"Extracting text from: {pdf_file}")
            pdf_text = self.extract_text_from_pdf(pdf_file)
            
            if pdf_text:
                combined_text += f"\n\n=== {os.path.basename(pdf_file)} ===\n\n{pdf_text}"
                successful_extractions += 1
            else:
                logger.warning(f"Failed to extract text from: {pdf_file}")
        
        if not combined_text:
            logger.error("Failed to extract text from any PDF files")
            return ParsedSummitCaseData(
                case_number=case_id,
                processed_at=datetime.now().isoformat(),
                source_files=pdf_files,
                ai_confidence="LOW",
                processing_notes=["Failed to extract text from all PDF files"]
            )
        
        logger.info(f"Combined text length: {len(combined_text)} characters from {successful_extractions}/{len(pdf_files)} files")
        
        # Parse with AI using chunked processing for large content
        ai_response = self._make_chunked_ai_request(combined_text)
        
        if ai_response:
            logger.info("✅ AI parsing successful")
            
            # Convert to dataclass
            parsed_data = ParsedSummitCaseData(
                case_number=ai_response.get("case_number", case_id),
                filing_date=ai_response.get("filing_date"),
                case_type=ai_response.get("case_type"),
                court=ai_response.get("court"),
                county="SUMMIT",
                plaintiff=ai_response.get("plaintiff"),
                primary_defendant=ai_response.get("primary_defendant"),
                all_defendants=ai_response.get("all_defendants", []),
                property_address=ai_response.get("property_address"),
                parcel_number=ai_response.get("parcel_number"),
                lien_holder=ai_response.get("lien_holder"),
                tax_certificate_number=ai_response.get("tax_certificate_number"),
                tax_certificate_sale_date=ai_response.get("tax_certificate_sale_date"),
                redemption_price=ai_response.get("redemption_price"),
                redemption_good_through=ai_response.get("redemption_good_through"),
                interest_rate_percent=ai_response.get("interest_rate_percent"),
                judgment_amount=ai_response.get("judgment_amount"),
                attorneys=ai_response.get("attorneys", []),
                document_type=ai_response.get("document_type"),
                statutes=ai_response.get("statutes", []),
                relief_requested=ai_response.get("relief_requested", []),
                exhibits=ai_response.get("exhibits", []),
                extraction_method="gemini_ai",
                processed_at=datetime.now().isoformat(),
                source_files=pdf_files,
                ai_confidence=ai_response.get("ai_confidence", "MEDIUM"),
                processing_notes=[f"Successfully processed {successful_extractions}/{len(pdf_files)} PDF files"]
            )
            
        else:
            logger.warning("❌ AI parsing failed, using fallback method")
            fallback_response = self._create_fallback_data(combined_text, pdf_files)
            
            parsed_data = ParsedSummitCaseData(
                case_number=fallback_response.get("case_number", case_id),
                filing_date=fallback_response.get("filing_date"),
                case_type=fallback_response.get("case_type"),
                court=fallback_response.get("court"),
                county="SUMMIT",
                plaintiff=fallback_response.get("plaintiff"),
                primary_defendant=fallback_response.get("primary_defendant"),
                all_defendants=fallback_response.get("all_defendants", []),
                property_address=fallback_response.get("property_address"),
                parcel_number=fallback_response.get("parcel_number"),
                lien_holder=fallback_response.get("lien_holder"),
                tax_certificate_number=fallback_response.get("tax_certificate_number"),
                tax_certificate_sale_date=fallback_response.get("tax_certificate_sale_date"),
                redemption_price=fallback_response.get("redemption_price"),
                redemption_good_through=fallback_response.get("redemption_good_through"),
                interest_rate_percent=fallback_response.get("interest_rate_percent"),
                judgment_amount=fallback_response.get("judgment_amount"),
                attorneys=fallback_response.get("attorneys", []),
                document_type=fallback_response.get("document_type"),
                statutes=fallback_response.get("statutes", []),
                relief_requested=fallback_response.get("relief_requested", []),
                exhibits=fallback_response.get("exhibits", []),
                extraction_method="regex_fallback",
                processed_at=datetime.now().isoformat(),
                source_files=pdf_files,
                ai_confidence="LOW",
                processing_notes=[f"AI parsing failed, used fallback method. Processed {successful_extractions}/{len(pdf_files)} PDF files"]
            )
        
        return parsed_data
    
    def get_parsing_statistics(self) -> Dict[str, Any]:
        """Get parsing statistics"""
        return {
            "total_api_requests": self.api_requests,
            "successful_requests": self.successful_requests,
            "failed_requests": self.failed_requests,
            "success_rate": (self.successful_requests / max(1, self.api_requests)) * 100,
            "failed_keys": len(self.failed_keys),
            "current_key_index": self.current_key_index
        }

# Helper function for backward compatibility
def parse_pdf(pdf_filepath: str) -> Dict[str, Any]:
    """
    Parse a single PDF file using AI - compatibility function for Summit County
    
    Args:
        pdf_filepath: Path to the PDF file
        
    Returns:
        Dict containing parsed data
    """
    try:
        parser = SummitAIParser()
        result = parser.parse_case_pdfs(
            case_id=os.path.splitext(os.path.basename(pdf_filepath))[0],
            pdf_files=[pdf_filepath]
        )
        return asdict(result)
    except Exception as e:
        logger.error(f"Error parsing PDF {pdf_filepath}: {e}")
        return {
            "case_number": None,
            "error": str(e),
            "extraction_method": "failed",
            "processed_at": datetime.now().isoformat(),
            "source_files": [pdf_filepath],
            "ai_confidence": "LOW"
        }
