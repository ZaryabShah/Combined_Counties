#!/usr/bin/env python3
"""
ROBUST GEMINI AI DOCUMENT PARSER
Enhanced version with comprehensive error handling, retries, and rate limiting
"""

import os
import json
import time
import re
from datetime import datetime
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, asdict
import google.generativeai as genai

@dataclass
class DocumentData:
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
    folder_name: Optional[str] = None
    source_file: Optional[str] = None
    additional_info: Dict[str, Any] = None
    ai_confidence: Optional[str] = None
    processing_notes: List[str] = None

    def __post_init__(self):
        if self.all_defendants is None:
            self.all_defendants = []
        if self.attorneys is None:
            self.attorneys = []
        if self.additional_info is None:
            self.additional_info = {}
        if self.processing_notes is None:
            self.processing_notes = []

class RobustGeminiParser:
    """Enhanced Gemini AI parser with error handling and retries"""
    
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.api_requests = 0
        self.successful_requests = 0
        self.failed_requests = 0
        self.total_retries = 0
        
        # Configure Gemini
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel('gemini-1.5-flash')
        
        # Test API connection
        self._test_api_connection()
    
    def _test_api_connection(self):
        """Test API connection with a simple request"""
        try:
            print("🚀 Testing Gemini API connection...")
            response = self.model.generate_content("Hello, respond with 'API working'")
            if response and response.text:
                print("✅ API Connection Success: API is working")
            else:
                raise Exception("Empty response from API")
        except Exception as e:
            print(f"❌ API Connection Failed: {e}")
            raise
    
    def _make_robust_api_request(self, content: str, folder_name: str) -> Optional[Dict[str, Any]]:
        """Make API request with comprehensive error handling and retries"""
        max_retries = 5
        base_delay = 3  # seconds
        max_content_length = 50000  # Increased content length limit
        
        # Smart truncation for large documents
        if len(content) > max_content_length:
            print(f"⚠️  Content truncated to {max_content_length} characters")
            # Try to truncate at a natural break point if possible
            truncate_at = max_content_length
            # Look for a good break point in the last 2000 characters
            search_start = max(max_content_length - 2000, 0)
            content_section = content[search_start:max_content_length]
            
            # Look for natural break points
            for break_pattern in ['\n\n', '\n---', '\n===', '\nPAGE', '\n\n\n']:
                last_break = content_section.rfind(break_pattern)
                if last_break > -1:
                    truncate_at = search_start + last_break
                    break
            
            content = content[:truncate_at] + "...\n[CONTENT TRUNCATED DUE TO LENGTH]"
        
        for attempt in range(max_retries):
            try:
                print(f"🤖 Gemini AI Request: {folder_name} (Attempt {attempt + 1}/{max_retries})")
                
                # Progressive rate limiting
                if self.api_requests > 0:
                    delay = min(2 + (attempt * 0.5), 5)  # 2-5 seconds based on attempt
                    print(f"⏳ Rate limiting delay: {delay:.1f}s")
                    time.sleep(delay)
                
                # Create the extraction prompt
                prompt = self._create_comprehensive_prompt(content)
                
                # Configure generation with conservative settings
                generation_config = {
                    'temperature': 0.1,  # Very low for consistency
                    'top_p': 0.9,
                    'top_k': 40,
                    'max_output_tokens': 8192,  # Increased for detailed responses
                }
                
                # Add safety settings to avoid blocks
                safety_settings = [
                    {
                        "category": "HARM_CATEGORY_HARASSMENT",
                        "threshold": "BLOCK_NONE"
                    },
                    {
                        "category": "HARM_CATEGORY_HATE_SPEECH",
                        "threshold": "BLOCK_NONE"
                    },
                    {
                        "category": "HARM_CATEGORY_SEXUALLY_EXPLICIT",
                        "threshold": "BLOCK_NONE"
                    },
                    {
                        "category": "HARM_CATEGORY_DANGEROUS_CONTENT",
                        "threshold": "BLOCK_NONE"
                    }
                ]
                
                # Make the request
                response = self.model.generate_content(
                    prompt,
                    generation_config=generation_config,
                    safety_settings=safety_settings
                )
                
                self.api_requests += 1
                
                # Validate response
                if not response or not response.text:
                    raise Exception("Empty response from API")
                
                if hasattr(response, 'prompt_feedback') and response.prompt_feedback.block_reason:
                    raise Exception(f"Content blocked: {response.prompt_feedback.block_reason}")
                
                # Process and parse response
                response_text = response.text.strip()
                print(f"📄 Raw response length: {len(response_text)} characters")
                
                # Extract JSON from response
                parsed_data = self._extract_json_from_response(response_text)
                
                if parsed_data:
                    print(f"✅ API request successful on attempt {attempt + 1}")
                    self.successful_requests += 1
                    return parsed_data
                else:
                    raise Exception("Failed to extract valid JSON from response")
                
            except Exception as e:
                print(f"⚠️  Attempt {attempt + 1} failed: {str(e)[:200]}...")
                self.total_retries += 1
                
                if attempt < max_retries - 1:
                    delay = base_delay * (1.5 ** attempt)  # Exponential backoff
                    print(f"⏳ Retrying in {delay:.1f} seconds...")
                    time.sleep(delay)
                else:
                    print(f"❌ All {max_retries} attempts failed for {folder_name}")
                    self.failed_requests += 1
                    # Return fallback extraction
                    return self._fallback_extraction(content, folder_name)
        
        return None
    
    def _extract_json_from_response(self, response_text: str) -> Optional[Dict[str, Any]]:
        """Extract and validate JSON from AI response"""
        try:
            # Clean up the response
            response_text = response_text.strip()
            
            # Remove markdown code blocks if present
            if '```json' in response_text:
                start = response_text.find('```json') + 7
                end = response_text.find('```', start)
                if end != -1:
                    response_text = response_text[start:end].strip()
            elif '```' in response_text:
                start = response_text.find('```') + 3
                end = response_text.rfind('```')
                if end > start:
                    response_text = response_text[start:end].strip()
            
            # Find JSON object boundaries
            json_start = response_text.find('{')
            json_end = response_text.rfind('}') + 1
            
            if json_start != -1 and json_end > json_start:
                json_str = response_text[json_start:json_end]
                
                # Try to parse JSON
                parsed_data = json.loads(json_str)
                
                # Validate required structure
                if isinstance(parsed_data, dict):
                    print("✅ Valid JSON extracted and parsed")
                    return parsed_data
                else:
                    print("⚠️  Parsed data is not a dictionary")
                    return None
            else:
                print("⚠️  No JSON object boundaries found")
                return None
                
        except json.JSONDecodeError as e:
            print(f"⚠️  JSON parsing error: {e}")
            # Try to fix common JSON issues
            return self._attempt_json_repair(response_text)
        except Exception as e:
            print(f"⚠️  Unexpected error in JSON extraction: {e}")
            return None
    
    def _attempt_json_repair(self, response_text: str) -> Optional[Dict[str, Any]]:
        """Attempt to repair malformed JSON"""
        try:
            # Common fixes for malformed JSON
            response_text = response_text.replace("'", '"')  # Single to double quotes
            response_text = re.sub(r',\s*}', '}', response_text)  # Remove trailing commas
            response_text = re.sub(r',\s*]', ']', response_text)  # Remove trailing commas in arrays
            
            return json.loads(response_text)
        except:
            print("⚠️  JSON repair failed")
            return None
    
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
    "case_type": "Classify as: FORECLOSURE, DEBT_COLLECTION, QUIET_TITLE, PERSONAL_INJURY, GARNISHMENT, PRELIMINARY_JUDICIAL_REPORT, or OTHER",
    "court": "Extract full court name",
    "judge": "Extract judge name if mentioned",
    "plaintiff": "Extract plaintiff name (clean, no addresses or extra text)",
    "primary_defendant": "Extract first/main defendant name (clean)",
    "all_defendants": ["List ALL defendant names found"],
    "property_address": "Extract property address if this involves real estate",
    "parcel_number": "Extract parcel number if available", 
    "judgment_amount": "Extract monetary amount (format: $X,XXX.XX)",
    "original_loan_amount": "Extract original loan/debt amount if different from judgment",
    "interest_rate": "Extract interest rate if mentioned",
    "garnishment_details": {{
        "employer": "Employer being garnished",
        "employee": "Employee subject to garnishment",
        "weekly_amount": "Weekly garnishment amount",
        "total_owed": "Total amount owed"
    }},
    "attorneys": [
        {{
            "name": "Attorney full name",
            "bar_number": "Bar registration number",
            "email": "Email address", 
            "phone": "Phone number",
            "office": "Law firm/office name",
            "address": "Attorney office address"
        }}
    ],
    "document_type": "Specific document type (e.g., FORECLOSURE_COMPLAINT, GARNISHMENT_PACKET, PRELIMINARY_JUDICIAL_REPORT)",
    "mortgage_info": {{
        "original_mortgagor": "Original borrower name",
        "original_mortgagee": "Original lender name", 
        "recording_date": "Mortgage recording date",
        "instrument_number": "Recording instrument number"
    }},
    "additional_info": {{
        "notes": "Any other important information",
        "has_promissory_note": true/false,
        "sheriff_sale": true/false,
        "default_amount": "Amount in default if mentioned",
        "foreclosure_sale_date": "Scheduled foreclosure sale date if any",
        "service_of_process": "How defendants were served",
        "cause_of_action": "Primary legal cause of action"
    }},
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
9. For GARNISHMENT documents, focus on employer/employee details
10. For FORECLOSURE documents, include all mortgage information
11. For PRELIMINARY JUDICIAL REPORTS, extract all property and ownership details
12. CRITICAL: Search the ENTIRE document for email addresses (look for @domain.com patterns)
13. CRITICAL: Extract ALL attorney contact information including emails, phones, fax numbers
14. Look carefully through the entire document - important information may appear at the end

JSON:"""
        
        return prompt
    
    def _fallback_extraction(self, content: str, folder_name: str) -> Dict[str, Any]:
        """Fallback regex-based extraction when AI fails"""
        print(f"🔧 Using fallback extraction for {folder_name}")
        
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
            "additional_info": {"extraction_method": "fallback_regex"},
            "ai_confidence": "LOW"
        }
        
        # Basic regex extractions
        # Case number
        case_match = re.search(r'(\d{2}-\d{6})', content)
        if case_match:
            fallback_data["case_number"] = case_match.group(1)
        
        # Plaintiff (line before "vs." or "v.")
        plaintiff_match = re.search(r'^([^v\n]+?)\s+(?:vs?\.|v\.)', content, re.MULTILINE | re.IGNORECASE)
        if plaintiff_match:
            plaintiff = plaintiff_match.group(1).strip()
            # Clean up
            plaintiff = re.sub(r'\d+\s+[A-Z][a-z]+.*', '', plaintiff)  # Remove addresses
            fallback_data["plaintiff"] = plaintiff
        
        return fallback_data
    
    def extract_document_data(self, content: str, folder_name: str, source_file: str) -> DocumentData:
        """Main extraction method with comprehensive error handling"""
        
        # Get AI response
        ai_response = self._make_robust_api_request(content, folder_name)
        
        if not ai_response:
            print(f"❌ Complete failure for {folder_name} - creating minimal record")
            return DocumentData(
                folder_name=folder_name,
                source_file=source_file,
                processed_at=datetime.now().isoformat(),
                processing_notes=["AI extraction failed, minimal data only"]
            )
        
        # Convert AI response to DocumentData
        extracted_data = self._create_document_data_from_response(ai_response)
        
        # Set metadata
        extracted_data.folder_name = folder_name
        extracted_data.source_file = source_file
        extracted_data.processed_at = datetime.now().isoformat()
        
        return extracted_data
    
    def _create_document_data_from_response(self, response_data: Dict[str, Any]) -> DocumentData:
        """Convert AI response dictionary to DocumentData object"""
        
        return DocumentData(
            case_number=response_data.get('case_number'),
            filing_date=response_data.get('filing_date'),
            case_type=response_data.get('case_type'),
            court=response_data.get('court'),
            plaintiff=response_data.get('plaintiff'),
            primary_defendant=response_data.get('primary_defendant'),
            all_defendants=response_data.get('all_defendants', []),
            property_address=response_data.get('property_address'),
            parcel_number=response_data.get('parcel_number'),
            judgment_amount=response_data.get('judgment_amount'),
            attorneys=response_data.get('attorneys', []),
            document_type=response_data.get('document_type'),
            additional_info=response_data.get('additional_info', {}),
            ai_confidence=response_data.get('ai_confidence', 'UNKNOWN')
        )

class RobustDocumentProcessor:
    """Main processor with enhanced error handling"""
    
    def __init__(self, api_key: str):
        self.parser = RobustGeminiParser(api_key)
        self.stats = {
            'total_folders': 0,
            'processed_successfully': 0,
            'ai_extraction_successful': 0,
            'fallback_extractions': 0,
            'completely_failed': 0,
            'files_not_found': 0,
            'by_document_type': {}
        }
    
    def process_all_documents(self, raw_data_dir: str, output_dir: str):
        """Process all documents with comprehensive error handling"""
        
        print("🤖 ROBUST GEMINI AI DOCUMENT PARSER")
        print("=" * 80)
        print(f"📁 Source: {raw_data_dir}")
        print(f"📂 Output: {output_dir}")
        print(f"🔑 API: Google Gemini 1.5 Flash (Enhanced)")
        print("=" * 80)
        
        # Create output directories
        os.makedirs(output_dir, exist_ok=True)
        json_dir = os.path.join(output_dir, 'JSON_RESULTS')
        os.makedirs(json_dir, exist_ok=True)
        
        # Get all folders
        all_folders = [f for f in os.listdir(raw_data_dir) 
                      if os.path.isdir(os.path.join(raw_data_dir, f))]
        
        print(f"📁 Found {len(all_folders)} document folders")
        self.stats['total_folders'] = len(all_folders)
        
        all_results = []
        
        for i, folder in enumerate(sorted(all_folders), 1):
            print(f"\n📄 [{i}/{len(all_folders)}] Processing: {folder}")
            print("-" * 60)
            
            folder_path = os.path.join(raw_data_dir, folder)
            
            # Find best available text file
            text_file, file_type = self._find_best_text_file(folder_path)
            
            if not text_file:
                print(f"⚠️  No readable text files found in {folder}")
                self.stats['files_not_found'] += 1
                continue
            
            print(f"📄 Using: {file_type}")
            
            try:
                # Read content
                with open(text_file, 'r', encoding='utf-8', errors='ignore') as f:
                    content = f.read()
                
                # Remove method header if present
                if content.startswith("METHOD:"):
                    content = content.split("==================================================", 1)[-1]
                
                # Extract data
                result = self.parser.extract_document_data(content, folder, text_file)
                result_dict = asdict(result)
                all_results.append(result_dict)
                
                # Display results
                self._display_extraction_results(result)
                
                # Save individual result
                self._save_individual_result(result_dict, folder, json_dir)
                
                # Update stats
                self.stats['processed_successfully'] += 1
                if result.ai_confidence and result.ai_confidence != 'LOW':
                    self.stats['ai_extraction_successful'] += 1
                else:
                    self.stats['fallback_extractions'] += 1
                
                doc_type = result.case_type or 'OTHER'
                self.stats['by_document_type'][doc_type] = self.stats['by_document_type'].get(doc_type, 0) + 1
                
            except Exception as e:
                print(f"❌ Fatal error processing {folder}: {e}")
                self.stats['completely_failed'] += 1
        
        # Save final summary
        self._save_final_summary(all_results, output_dir)
        self._print_final_statistics()
    
    def _find_best_text_file(self, folder_path: str) -> tuple:
        """Find the best available text file in order of preference"""
        
        # Get folder name to determine document type
        folder_name = os.path.basename(folder_path)
        
        # Determine document prefix based on folder name
        if folder_name.startswith("COMPLAINT_"):
            prefixes = ["COMPLAINT"]
        elif folder_name.startswith("GARNISHMENT PACKET_"):
            prefixes = ["GARNISHMENT PACKET", "GARNISHMENT_PACKET"]
        elif folder_name.startswith("PRELIMINARY JUDICIAL REPORT_"):
            prefixes = ["PRELIMINARY JUDICIAL REPORT", "PRELIMINARY_JUDICIAL_REPORT"]
        else:
            # Fallback: try to find any text file
            for file in os.listdir(folder_path):
                if file.endswith('.txt') and not file.endswith('metadata.json'):
                    return os.path.join(folder_path, file), file
            return None, None
        
        # Build file preferences dynamically
        file_extensions = ['pdfplumber.txt', 'pypdf2.txt', 'raw_text.txt', 'ocr.txt']
        
        for prefix in prefixes:
            for ext in file_extensions:
                filename = f"{prefix}_{ext}"
                file_path = os.path.join(folder_path, filename)
                if os.path.exists(file_path):
                    return file_path, filename
        
        return None, None
        
        for filename, file_type in all_preferences:
            file_path = os.path.join(folder_path, filename)
            if os.path.exists(file_path) and os.path.getsize(file_path) > 100:  # At least 100 bytes
                return file_path, file_type
        
        return None, None
    
    def _display_extraction_results(self, result: DocumentData):
        """Display extraction results in a formatted way"""
        print(f"📋 Document Type: {result.document_type or 'Unknown'}")
        print(f"📋 Case Number: {result.case_number or 'Not found'}")
        print(f"👤 Plaintiff: {result.plaintiff or 'Not found'}")
        print(f"🎯 Primary Defendant: {result.primary_defendant or 'Not found'}")
        if result.property_address:
            print(f"🏠 Property: {result.property_address}")
        if result.judgment_amount:
            print(f"💰 Amount: {result.judgment_amount}")
        if result.ai_confidence:
            print(f"🎯 AI Confidence: {result.ai_confidence}")
        print(f"✅ SUCCESS - API Requests: {self.parser.api_requests}")
    
    def _save_individual_result(self, result_dict: dict, folder: str, json_dir: str):
        """Save individual extraction result"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        json_filename = f"{folder}_{timestamp}.json"
        json_path = os.path.join(json_dir, json_filename)
        
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(result_dict, f, indent=2, default=str, ensure_ascii=False)
    
    def _save_final_summary(self, results: list, output_dir: str):
        """Save comprehensive final summary"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        summary = {
            'processing_metadata': {
                'timestamp': datetime.now().isoformat(),
                'extraction_method': 'robust_gemini_ai',
                'api_model': 'gemini-1.5-flash',
                'total_api_requests': self.parser.api_requests,
                'successful_api_requests': self.parser.successful_requests,
                'failed_api_requests': self.parser.failed_requests,
                'total_retries': self.parser.total_retries
            },
            'statistics': self.stats,
            'success_rates': {
                'overall_processing': (self.stats['processed_successfully'] / self.stats['total_folders'] * 100) if self.stats['total_folders'] > 0 else 0,
                'ai_extraction': (self.stats['ai_extraction_successful'] / self.stats['total_folders'] * 100) if self.stats['total_folders'] > 0 else 0,
                'api_success': (self.parser.successful_requests / self.parser.api_requests * 100) if self.parser.api_requests > 0 else 0
            },
            'extracted_documents': results
        }
        
        summary_path = os.path.join(output_dir, f'ROBUST_GEMINI_SUMMARY_{timestamp}.json')
        with open(summary_path, 'w', encoding='utf-8') as f:
            json.dump(summary, f, indent=2, default=str, ensure_ascii=False)
        
        print(f"\n💾 Complete Summary: {summary_path}")
    
    def _print_final_statistics(self):
        """Print comprehensive final statistics"""
        print("\n" + "=" * 80)
        print("📊 ROBUST GEMINI AI PARSER - FINAL STATISTICS")
        print("=" * 80)
        
        total = self.stats['total_folders']
        processed = self.stats['processed_successfully']
        ai_success = self.stats['ai_extraction_successful']
        
        print(f"📁 Total Folders: {total}")
        print(f"✅ Successfully Processed: {processed}")
        print(f"🤖 AI Extraction Success: {ai_success}")
        print(f"🔧 Fallback Extractions: {self.stats['fallback_extractions']}")
        print(f"❌ Complete Failures: {self.stats['completely_failed']}")
        print(f"📄 Files Not Found: {self.stats['files_not_found']}")
        
        if total > 0:
            print(f"📈 Overall Success Rate: {processed/total*100:.1f}%")
            print(f"🎯 AI Success Rate: {ai_success/total*100:.1f}%")
        
        print(f"\n📡 API Statistics:")
        print(f"   Total Requests: {self.parser.api_requests}")
        print(f"   Successful: {self.parser.successful_requests}")
        print(f"   Failed: {self.parser.failed_requests}")
        print(f"   Total Retries: {self.parser.total_retries}")
        
        if self.parser.api_requests > 0:
            print(f"   API Success Rate: {self.parser.successful_requests/self.parser.api_requests*100:.1f}%")
        
        if self.stats['by_document_type']:
            print(f"\n📋 By Document Type:")
            for doc_type, count in sorted(self.stats['by_document_type'].items()):
                print(f"   {doc_type}: {count} documents")

def main():
    """Main function with API key"""
    
    # API Key
    # api_key = "AIzaSyD6Y5PnslnNp_yqWN46ddo-6NTl6QzeMio"  
    api_key = "AIzaSyDazFB331RBkuK0geXQoYFpB1WaGfkVjd4"

    # Paths
    current_dir = os.path.dirname(os.path.abspath(__file__))
    raw_data_dir = os.path.join(current_dir, 'RAW_PDF_DATA')
    output_dir = os.path.join(current_dir, 'ROBUST_GEMINI_RESULTS')
    
    try:
        # Create processor and run
        processor = RobustDocumentProcessor(api_key)
        processor.process_all_documents(raw_data_dir, output_dir)
        
    except Exception as e:
        print(f"❌ Fatal error: {e}")
        print("Please check your API key and internet connection.")

if __name__ == "__main__":
    main()
