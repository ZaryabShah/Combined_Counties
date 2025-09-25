#!/usr/bin/env python3
"""
Pipeline AI Parser Module
=========================

Simplified AI parser interface for the master pipeline.
Extracts core functionality from the robust Gemini parser.
"""

import os
import re
import json
import time
import logging
from datetime import datetime
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, asdict

# Import for PDF text extraction and OCR
try:
    import PyPDF2
    import pdfplumber
    PDF_AVAILABLE = True
except ImportError:
    PDF_AVAILABLE = False
    logging.warning("PDF libraries not available. Install with: pip install PyPDF2 pdfplumber")

# Import for OCR fallback
try:
    import pytesseract
    from PIL import Image, ImageDraw
    import fitz  # PyMuPDF for PDF to image conversion
    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False
    logging.warning("OCR libraries not available. Install with: pip install pytesseract pillow PyMuPDF")

# Import for Gemini AI
try:
    import google.generativeai as genai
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
class ParsedCaseData:
    """Structured data extracted from legal documents"""
    case_number: Optional[str] = None
    filing_date: Optional[str] = None
    case_type: Optional[str] = None
    court: Optional[str] = None
    county: str = "CUYAHOGA"
    plaintiff: Optional[str] = None
    primary_defendant: Optional[str] = None
    all_defendants: List[str] = None
    property_address: Optional[str] = None
    parcel_number: Optional[str] = None
    judgment_amount: Optional[str] = None
    attorneys: List[Dict[str, Optional[str]]] = None
    document_type: Optional[str] = None
    extraction_method: str = "gemini_ai"
    processed_at: Optional[str] = None
    source_files: List[str] = None
    ai_confidence: Optional[str] = None
    processing_notes: List[str] = None
    
    def __post_init__(self):
        if self.all_defendants is None:
            self.all_defendants = []
        if self.attorneys is None:
            self.attorneys = []
        if self.source_files is None:
            self.source_files = []
        if self.processing_notes is None:
            self.processing_notes = []

class PipelineAIParser:
    """Simplified AI parser for pipeline integration with multiple API key support"""
    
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
            logger.info(f"🔑 Setting up API key {self.current_key_index + 1}/{len(self.api_keys)}: {masked_key}")
            
            genai.configure(api_key=api_key)
            self.model = genai.GenerativeModel('gemini-1.5-flash')
            
            # Test the connection
            self._test_api_connection()
            logger.info(f"✅ API key {self.current_key_index + 1} connection successful")
            return True
            
        except Exception as e:
            logger.error(f"❌ API key {self.current_key_index + 1} failed: {e}")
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
        logger.warning(f"🔄 Rotating from API key {self.current_key_index + 1}")
        
        # Mark current key as failed (temporarily)
        available_keys = [i for i in range(len(self.api_keys)) if i not in self.failed_keys and i != self.current_key_index]
        
        if not available_keys:
            logger.error("❌ No more API keys available for rotation")
            return False
        
        self.current_key_index = available_keys[0]
        return self._setup_next_api_key()
    
    def _test_api_connection(self):
        """Test API connection with a simple request"""
        try:
            response = self.model.generate_content("Test")
            return True
        except Exception as e:
            logger.error(f"❌ API connection test failed: {e}")
            raise
    
    def extract_text_from_pdf(self, pdf_path: str) -> str:
        """Extract text from PDF using multiple methods including OCR fallback"""
        if not os.path.exists(pdf_path):
            logger.error(f"PDF file not found: {pdf_path}")
            return ""
        
        text_content = ""
        extraction_method = "unknown"
        
        # Method 1: Try pdfplumber first
        try:
            with pdfplumber.open(pdf_path) as pdf:
                pages_text = []
                for page in pdf.pages:
                    page_text = page.extract_text()
                    if page_text:
                        pages_text.append(page_text)
                
                if pages_text:
                    text_content = '\n\n'.join(pages_text)
                    extraction_method = "pdfplumber"
                    logger.info(f"Extracted {len(text_content)} characters using pdfplumber")
                
        except Exception as e:
            logger.warning(f"pdfplumber failed for {pdf_path}: {e}")
        
        # Method 2: Fallback to PyPDF2 if pdfplumber failed
        if not text_content:
            try:
                with open(pdf_path, 'rb') as file:
                    pdf_reader = PyPDF2.PdfReader(file)
                    pages_text = []
                    
                    for page in pdf_reader.pages:
                        page_text = page.extract_text()
                        if page_text:
                            pages_text.append(page_text)
                    
                    if pages_text:
                        text_content = '\n\n'.join(pages_text)
                        extraction_method = "PyPDF2"
                        logger.info(f"Extracted {len(text_content)} characters using PyPDF2")
                        
            except Exception as e:
                logger.error(f"PyPDF2 also failed for {pdf_path}: {e}")
        
        # Method 3: OCR fallback if text extraction failed and OCR is available
        if not text_content and OCR_AVAILABLE:
            try:
                text_content = self._extract_text_with_ocr(pdf_path)
                if text_content:
                    extraction_method = "OCR"
                    logger.info(f"Extracted {len(text_content)} characters using OCR")
            except Exception as e:
                logger.error(f"OCR extraction failed for {pdf_path}: {e}")
        
        if not text_content:
            logger.error(f"Failed to extract text from {pdf_path} using all methods")
        
        return text_content
    
    def _extract_text_with_ocr(self, pdf_path: str) -> str:
        """Extract text using OCR as fallback method"""
        if not OCR_AVAILABLE:
            logger.warning("OCR libraries not available")
            return ""
        
        try:
            # Configure Tesseract path if needed
            for tesseract_path in TESSERACT_PATHS:
                if os.path.exists(tesseract_path):
                    pytesseract.pytesseract.tesseract_cmd = tesseract_path
                    break
            
            logger.info(f"Starting OCR extraction for {os.path.basename(pdf_path)}")
            
            # Open PDF with PyMuPDF
            pdf_document = fitz.open(pdf_path)
            pages_text = []
            
            for page_num in range(len(pdf_document)):
                try:
                    # Convert page to image
                    page = pdf_document[page_num]
                    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))  # 2x scaling for better OCR
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    
                    # Enhance image for OCR
                    img = self._enhance_image_for_ocr(img)
                    
                    # Extract text with OCR
                    text = pytesseract.image_to_string(img, config='--psm 6')
                    if text.strip():
                        pages_text.append(f"=== PAGE {page_num + 1} ===\n{text.strip()}")
                    
                except Exception as e:
                    logger.warning(f"OCR failed for page {page_num + 1}: {e}")
                    continue
            
            pdf_document.close()
            
            if pages_text:
                return '\n\n'.join(pages_text)
            else:
                logger.warning("OCR extracted no text from any page")
                return ""
                
        except Exception as e:
            logger.error(f"OCR extraction failed: {e}")
            return ""
    
    def _enhance_image_for_ocr(self, image: 'Image') -> 'Image':
        """Enhance image quality for better OCR results"""
        try:
            # Convert to grayscale
            if image.mode != 'L':
                image = image.convert('L')
            
            # Enhance contrast
            from PIL import ImageEnhance
            enhancer = ImageEnhance.Contrast(image)
            image = enhancer.enhance(1.5)
            
            # Enhance sharpness
            enhancer = ImageEnhance.Sharpness(image)
            image = enhancer.enhance(2.0)
            
            return image
            
        except Exception as e:
            logger.warning(f"Image enhancement failed: {e}")
            return image
    
    def _create_comprehensive_prompt(self, content: str) -> str:
        """Create a detailed extraction prompt optimized for legal documents"""
        
        prompt = f"""You are an expert legal document parser specializing in Cuyahoga County court documents. 

TASK: Extract ALL relevant information from this legal document and return it as valid JSON.

DOCUMENT CONTENT:
{content}

REQUIRED JSON OUTPUT FORMAT:
{{
    "case_number": "Extract case number (prefer XX-XXXXXX format like 25-021639)",
    "filing_date": "Extract filing date in YYYY-MM-DD format if available",
    "case_type": "Classify as: FORECLOSURE, DEBT_COLLECTION, QUIET_TITLE, PERSONAL_INJURY, GARNISHMENT, or OTHER",
    "court": "Extract full court name",
    "plaintiff": "Extract plaintiff name (clean, no addresses or extra text)",
    "primary_defendant": "Extract first/main defendant name (clean)",
    "all_defendants": ["List ALL defendant names found"],
    "property_address": "Extract property address if this involves real estate",
    "parcel_number": "Extract parcel number if available", 
    "judgment_amount": "Extract monetary amount (format: $X,XXX.XX)",
    "attorneys": [
        {{
            "name": "Attorney full name",
            "bar_number": "Bar registration number",
            "email": "Email address", 
            "phone": "Phone number",
            "office": "Law firm/office name"
        }}
    ],
    "document_type": "Specific document type (e.g., FORECLOSURE_COMPLAINT, GARNISHMENT_PACKET)",
    "ai_confidence": "HIGH/MEDIUM/LOW based on data clarity"
}}

EXTRACTION RULES:
1. Return ONLY valid JSON - no explanations or markdown
2. Use null for missing/unavailable fields
3. Clean names by removing addresses and extra text
4. For case numbers, prioritize XX-XXXXXX format over 8-digit numbers
5. Extract actual property addresses, not attorney office addresses
6. Include ALL defendants mentioned in the document
7. For monetary amounts, choose the largest/most relevant amount
8. Be thorough - extract every piece of relevant information

JSON:"""
        
        return prompt
    
    def _make_ai_request(self, content: str) -> Optional[Dict[str, Any]]:
        """Make AI request with error handling, retries, and API key rotation"""
        max_retries_per_key = MAX_RETRIES_API_ROTATION
        max_content_length = 50000
        
        # Truncate content if too long
        if len(content) > max_content_length:
            content = content[:max_content_length] + "\n... [CONTENT TRUNCATED]"
        
        # Try each available API key
        attempted_keys = set()
        
        while len(attempted_keys) < len(self.api_keys):
            current_key_id = self.current_key_index
            if current_key_id in attempted_keys or current_key_id in self.failed_keys:
                if not self._rotate_api_key():
                    break
                current_key_id = self.current_key_index
            
            attempted_keys.add(current_key_id)
            masked_key = f"key_{current_key_id + 1}"
            
            # Try multiple attempts with current key
            for attempt in range(max_retries_per_key):
                try:
                    self.api_requests += 1
                    
                    prompt = self._create_comprehensive_prompt(content)
                    
                    logger.debug(f"Making AI request with {masked_key}, attempt {attempt + 1}/{max_retries_per_key}")
                    response = self.model.generate_content(prompt)
                    
                    if response and response.text:
                        # Extract JSON from response
                        json_data = self._extract_json_from_response(response.text)
                        if json_data:
                            self.successful_requests += 1
                            logger.info(f"✅ AI request successful with {masked_key}")
                            return json_data
                    
                    logger.warning(f"AI request attempt {attempt + 1} with {masked_key} returned no valid JSON")
                    
                except Exception as e:
                    error_msg = str(e).lower()
                    logger.error(f"AI request attempt {attempt + 1} with {masked_key} failed: {e}")
                    self.failed_requests += 1
                    
                    # Check for rate limiting or quota issues
                    if any(keyword in error_msg for keyword in ['rate', 'quota', 'limit', 'exceeded']):
                        logger.warning(f"Rate limit detected with {masked_key}, rotating to next key")
                        time.sleep(API_RATE_LIMIT_RETRY_DELAY)
                        break  # Try next key
                    
                    # Check for authentication issues
                    elif any(keyword in error_msg for keyword in ['auth', 'key', 'permission', 'forbidden']):
                        logger.error(f"Authentication error with {masked_key}, marking as failed")
                        self.failed_keys.add(current_key_id)
                        break  # Try next key
                    
                    # For other errors, retry with same key
                    elif attempt < max_retries_per_key - 1:
                        delay = AI_REQUEST_DELAY * (2 ** attempt)
                        logger.info(f"Retrying with {masked_key} in {delay} seconds...")
                        time.sleep(delay)
                    else:
                        logger.warning(f"All attempts failed with {masked_key}, trying next key")
                        break
            
            # If we get here, current key failed, try to rotate
            if not self._rotate_api_key():
                break
            
            # Small delay before trying next key
            time.sleep(API_FAILOVER_DELAY)
        
        logger.error("All AI request attempts failed with all available API keys")
        return None
    
    def _extract_json_from_response(self, response_text: str) -> Optional[Dict[str, Any]]:
        """Extract and validate JSON from AI response"""
        try:
            # Look for JSON in the response
            json_start = response_text.find('{')
            json_end = response_text.rfind('}') + 1
            
            if json_start >= 0 and json_end > json_start:
                json_str = response_text[json_start:json_end]
                return json.loads(json_str)
            else:
                logger.error("No JSON structure found in AI response")
                return None
                
        except json.JSONDecodeError as e:
            logger.error(f"JSON parsing failed: {e}")
            # Try to repair common JSON issues
            return self._attempt_json_repair(response_text)
        except Exception as e:
            logger.error(f"Unexpected error parsing AI response: {e}")
            return None
    
    def _attempt_json_repair(self, response_text: str) -> Optional[Dict[str, Any]]:
        """Attempt to repair malformed JSON"""
        try:
            # Basic repairs
            json_start = response_text.find('{')
            json_end = response_text.rfind('}') + 1
            
            if json_start >= 0 and json_end > json_start:
                json_str = response_text[json_start:json_end]
                
                # Common fixes
                json_str = re.sub(r',\s*}', '}', json_str)  # Remove trailing commas
                json_str = re.sub(r',\s*]', ']', json_str)  # Remove trailing commas in arrays
                
                return json.loads(json_str)
        except:
            pass
        
        logger.error("JSON repair failed")
        return None
    
    def _create_fallback_data(self, content: str, pdf_files: List[str]) -> Dict[str, Any]:
        """Create fallback data when AI parsing fails"""
        logger.info("Using fallback regex-based extraction")
        
        fallback_data = {
            "case_number": None,
            "filing_date": None,
            "case_type": "OTHER",
            "court": "CUYAHOGA COUNTY COMMON PLEAS COURT",
            "plaintiff": None,
            "primary_defendant": None,
            "all_defendants": [],
            "property_address": None,
            "parcel_number": None,
            "judgment_amount": None,
            "attorneys": [],
            "document_type": "UNKNOWN",
            "ai_confidence": "LOW"
        }
        
        # Basic regex extractions
        # Case number
        case_match = re.search(r'(\d{2}-\d{6})', content)
        if case_match:
            fallback_data['case_number'] = case_match.group(1)
        
        # Plaintiff (line before "vs." or "v.")
        plaintiff_match = re.search(r'^([^v\n]+?)\s+(?:vs?\.|v\.)', content, re.MULTILINE | re.IGNORECASE)
        if plaintiff_match:
            fallback_data['plaintiff'] = plaintiff_match.group(1).strip()
        
        return fallback_data
    
    def parse_case_pdfs(self, case_id: str, pdf_files: List[str]) -> ParsedCaseData:
        """Parse all PDF files for a case and combine results"""
        logger.info(f"Parsing case {case_id} with {len(pdf_files)} PDFs")
        
        if not pdf_files:
            logger.warning(f"No PDF files provided for case {case_id}")
            return ParsedCaseData(
                case_number=case_id,
                extraction_method="no_pdfs",
                processed_at=datetime.now().isoformat(),
                processing_notes=["No PDF files found"]
            )
        
        # Extract text from all PDFs
        combined_text = ""
        successful_extractions = 0
        
        for pdf_file in pdf_files:
            logger.info(f"Extracting text from: {os.path.basename(pdf_file)}")
            text = self.extract_text_from_pdf(pdf_file)
            
            if text:
                combined_text += f"\n\n=== FILE: {os.path.basename(pdf_file)} ===\n\n{text}"
                successful_extractions += 1
            else:
                logger.warning(f"No text extracted from {pdf_file}")
        
        if not combined_text:
            logger.error(f"No text extracted from any PDF for case {case_id}")
            return ParsedCaseData(
                case_number=case_id,
                extraction_method="text_extraction_failed",
                processed_at=datetime.now().isoformat(),
                source_files=pdf_files,
                processing_notes=["Text extraction failed for all PDFs"]
            )
        
        logger.info(f"Combined text length: {len(combined_text)} characters")
        
        # Parse with AI
        ai_response = self._make_ai_request(combined_text)
        
        if ai_response:
            # Convert AI response to ParsedCaseData
            parsed_data = ParsedCaseData(
                case_number=ai_response.get('case_number', case_id),
                filing_date=ai_response.get('filing_date'),
                case_type=ai_response.get('case_type'),
                court=ai_response.get('court'),
                plaintiff=ai_response.get('plaintiff'),
                primary_defendant=ai_response.get('primary_defendant'),
                all_defendants=ai_response.get('all_defendants', []),
                property_address=ai_response.get('property_address'),
                parcel_number=ai_response.get('parcel_number'),
                judgment_amount=ai_response.get('judgment_amount'),
                attorneys=ai_response.get('attorneys', []),
                document_type=ai_response.get('document_type'),
                extraction_method="gemini_ai",
                processed_at=datetime.now().isoformat(),
                source_files=pdf_files,
                ai_confidence=ai_response.get('ai_confidence', 'MEDIUM'),
                processing_notes=[f"Processed {successful_extractions}/{len(pdf_files)} PDFs successfully"]
            )
            
            logger.info(f"✅ AI parsing successful for case {case_id}")
            
        else:
            # Use fallback extraction
            fallback_data = self._create_fallback_data(combined_text, pdf_files)
            
            parsed_data = ParsedCaseData(
                case_number=fallback_data.get('case_number', case_id),
                filing_date=fallback_data.get('filing_date'),
                case_type=fallback_data.get('case_type'),
                court=fallback_data.get('court'),
                plaintiff=fallback_data.get('plaintiff'),
                primary_defendant=fallback_data.get('primary_defendant'),
                all_defendants=fallback_data.get('all_defendants', []),
                property_address=fallback_data.get('property_address'),
                parcel_number=fallback_data.get('parcel_number'),
                judgment_amount=fallback_data.get('judgment_amount'),
                attorneys=fallback_data.get('attorneys', []),
                document_type=fallback_data.get('document_type'),
                extraction_method="fallback_regex",
                processed_at=datetime.now().isoformat(),
                source_files=pdf_files,
                ai_confidence=fallback_data.get('ai_confidence', 'LOW'),
                processing_notes=[f"AI parsing failed, used fallback extraction"]
            )
            
            logger.warning(f"⚠️ Used fallback parsing for case {case_id}")
        
        return parsed_data
    
    def get_parsing_statistics(self) -> Dict[str, Any]:
        """Get parsing statistics"""
        return {
            "total_api_requests": self.api_requests,
            "successful_requests": self.successful_requests,
            "failed_requests": self.failed_requests,
            "success_rate": (self.successful_requests / max(1, self.api_requests)) * 100
        }
