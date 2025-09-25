#!/usr/bin/env python3
"""
Comprehensive HTML Parser for Stark County Court Case Details
Extracts all available data from court case HTML files

Author: Generated for legal case data extraction
"""

import os
import re
import json
import csv
from datetime import datetime
from typing import Dict, List, Optional, Any, Union
from bs4 import BeautifulSoup
import argparse
import logging

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class CourtCaseHTMLParser:
    """
    Comprehensive parser for Stark County court case HTML files.
    Extracts case information, parties, attorneys, financial data, docket entries, and more.
    """
    
    def __init__(self):
        self.extracted_data = {}
        
    def parse_html_file(self, file_path: str) -> Dict[str, Any]:
        """
        Parse an HTML file and extract all available court case data.
        
        Args:
            file_path (str): Path to the HTML file
            
        Returns:
            Dict[str, Any]: Dictionary containing all extracted data
        """
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as file:
                content = file.read()
            
            soup = BeautifulSoup(content, 'html.parser')
            
            # Initialize the extracted data structure
            self.extracted_data = {
                'file_info': {
                    'source_file': os.path.basename(file_path),
                    'extraction_date': datetime.now().isoformat(),
                    'file_size_bytes': os.path.getsize(file_path)
                },
                'case_basic_info': {},
                'case_details': {},
                'financial_info': {},
                'parties': [],
                'attorneys': [],
                'docket_entries': [],
                'case_events': [],
                'documents': [],
                'json_data': {},
                'raw_text_content': [],
                'meta_information': {}
            }
            
            # Extract all data sections
            self._extract_case_basic_info(soup)
            self._extract_case_details(soup)
            self._extract_financial_information(soup)
            self._extract_parties_and_attorneys(soup)
            self._extract_docket_entries(soup)
            self._extract_embedded_json_data(soup)
            self._extract_case_events(soup)
            self._extract_documents_information(soup)
            self._extract_meta_information(soup)
            self._extract_raw_text_content(soup)
            
            logger.info(f"Successfully parsed {file_path}")
            return self.extracted_data
            
        except Exception as e:
            logger.error(f"Error parsing file {file_path}: {str(e)}")
            return {'error': str(e), 'file_path': file_path}
    
    def _extract_case_basic_info(self, soup: BeautifulSoup) -> None:
        """Extract basic case information like case number, title, court, etc."""
        try:
            # Case number
            case_number_elements = soup.find_all('h3', class_='ng-binding')
            case_numbers = [elem.get_text().strip() for elem in case_number_elements 
                          if re.match(r'\d{4}[A-Z]{2}\d+', elem.get_text().strip())]
            
            if case_numbers:
                self.extracted_data['case_basic_info']['case_number'] = case_numbers[0]
                self.extracted_data['case_basic_info']['all_case_numbers'] = list(set(case_numbers))
            
            # Case title
            title_elements = soup.find_all('h3', class_='ng-binding')
            for elem in title_elements:
                text = elem.get_text().strip()
                if ' VS ' in text or ' ET AL' in text:
                    self.extracted_data['case_basic_info']['case_title'] = text
                    break
            
            # Court information
            court_text = soup.get_text()
            if 'Stark County Common Pleas Court' in court_text:
                self.extracted_data['case_basic_info']['court'] = 'Stark County Common Pleas Court'
            
            # Judge information
            judge_match = re.search(r'Assigned to Judge (\w+)', court_text)
            if judge_match:
                self.extracted_data['case_basic_info']['judge'] = judge_match.group(1)
                
        except Exception as e:
            logger.warning(f"Error extracting basic case info: {str(e)}")
    
    def _extract_case_details(self, soup: BeautifulSoup) -> None:
        """Extract detailed case information like type, status, dates, etc."""
        try:
            # Case type
            case_type_elem = soup.find('div', string='Case Type')
            if case_type_elem:
                case_type_data = case_type_elem.find_next_sibling('div', class_='detail-data')
                if case_type_data:
                    self.extracted_data['case_details']['case_type'] = case_type_data.get_text().strip()
            
            # Filed date
            filed_date_elem = soup.find('div', string='Filed On')
            if filed_date_elem:
                filed_date_data = filed_date_elem.find_next_sibling('div', class_='detail-data')
                if filed_date_data:
                    self.extracted_data['case_details']['filed_date'] = filed_date_data.get_text().strip()
            
            # Case status
            status_elem = soup.find('div', string='Case Status')
            if status_elem:
                status_data = status_elem.find_next_sibling('div', class_='detail-data')
                if status_data:
                    self.extracted_data['case_details']['case_status'] = status_data.get_text().strip()
            
            # Next action
            next_action_elem = soup.find('div', string='Next Action')
            if next_action_elem:
                next_action_data = next_action_elem.find_next_sibling('div', class_='detail-data')
                if next_action_data:
                    self.extracted_data['case_details']['next_action'] = next_action_data.get_text().strip()
                    
        except Exception as e:
            logger.warning(f"Error extracting case details: {str(e)}")
    
    def _extract_financial_information(self, soup: BeautifulSoup) -> None:
        """Extract financial information including costs, payments, and balance."""
        try:
            # Costs
            costs_elem = soup.find('div', string='Costs')
            if costs_elem:
                costs_data = costs_elem.find_next_sibling('div', class_='detail-data')
                if costs_data:
                    costs_text = costs_data.get_text().strip()
                    self.extracted_data['financial_info']['costs'] = costs_text
                    # Extract numeric value
                    costs_match = re.search(r'\$?([\d,]+\.?\d*)', costs_text)
                    if costs_match:
                        self.extracted_data['financial_info']['costs_numeric'] = float(costs_match.group(1).replace(',', ''))
            
            # Payments
            payments_elem = soup.find('div', string='Payments')
            if payments_elem:
                payments_data = payments_elem.find_next_sibling('div', class_='detail-data')
                if payments_data:
                    payments_text = payments_data.get_text().strip()
                    self.extracted_data['financial_info']['payments'] = payments_text
                    # Extract numeric value
                    payments_match = re.search(r'\$?([\d,]+\.?\d*)', payments_text)
                    if payments_match:
                        self.extracted_data['financial_info']['payments_numeric'] = float(payments_match.group(1).replace(',', ''))
            
            # Balance
            balance_elem = soup.find('div', string='Balance')
            if balance_elem:
                balance_data = balance_elem.find_next_sibling('div', class_='detail-data')
                if balance_data:
                    balance_text = balance_data.get_text().strip()
                    self.extracted_data['financial_info']['balance'] = balance_text
                    # Extract numeric value
                    balance_match = re.search(r'\$?([\d,]+\.?\d*)', balance_text)
                    if balance_match:
                        self.extracted_data['financial_info']['balance_numeric'] = float(balance_match.group(1).replace(',', ''))
                    
                    # Check for Pay Now button
                    if 'Pay Now' in balance_text:
                        self.extracted_data['financial_info']['pay_now_available'] = True
                        
        except Exception as e:
            logger.warning(f"Error extracting financial information: {str(e)}")
    
    def _extract_parties_and_attorneys(self, soup: BeautifulSoup) -> None:
        """Extract parties and their attorneys from the parties table."""
        try:
            parties_table = soup.find('table', id='parties')
            if not parties_table:
                return
            
            # Find all party rows
            party_rows = parties_table.find('tbody').find_all('tr', class_='ng-scope')
            
            for row in party_rows:
                party_data = {}
                cells = row.find_all('td')
                
                if len(cells) >= 3:
                    # Party type (Plaintiff, Defendant, etc.)
                    party_data['type'] = cells[0].get_text().strip()
                    
                    # Party name and address
                    name_cell = cells[1]
                    name_spans = name_cell.find_all('span')
                    
                    # Extract name
                    for span in name_spans:
                        if 'ng-binding' in span.get('class', []) and span.get('aria-hidden') == 'false':
                            party_data['name'] = span.get_text().strip().replace('<br>', '').replace('\n', ' ')
                            break
                    
                    # Extract address (usually in small font)
                    address_span = name_cell.find('span', style=lambda x: x and 'font-size: 8pt' in x)
                    if address_span:
                        party_data['address'] = address_span.get_text().strip()
                    
                    # Extract attorneys
                    attorney_cell = cells[2]
                    attorneys = []
                    
                    # Find attorney links
                    attorney_links = attorney_cell.find_all('a', class_='ng-binding')
                    for link in attorney_links:
                        attorney_name = link.get_text().strip()
                        if attorney_name:
                            attorneys.append({'name': attorney_name})
                    
                    party_data['attorneys'] = attorneys
                    
                    self.extracted_data['parties'].append(party_data)
            
            # Also extract detailed attorney information from modals
            self._extract_attorney_details(soup)
                    
        except Exception as e:
            logger.warning(f"Error extracting parties and attorneys: {str(e)}")
    
    def _extract_attorney_details(self, soup: BeautifulSoup) -> None:
        """Extract detailed attorney information from modal dialogs."""
        try:
            attorney_modals = soup.find_all('div', class_='modal fade')
            
            for modal in attorney_modals:
                if 'attorneyModal' in modal.get('id', ''):
                    attorney_data = {}
                    
                    # Attorney name
                    name_elem = modal.find('h3', class_='ng-binding')
                    if name_elem:
                        attorney_data['name'] = name_elem.get_text().strip()
                    
                    # Law firm
                    firm_elem = modal.find('span', class_='ng-binding')
                    if firm_elem and firm_elem.get('aria-hidden') == 'false':
                        attorney_data['firm'] = firm_elem.get_text().strip()
                    
                    # Attorney number
                    attorney_num_label = modal.find('div', string='Attorney #')
                    if attorney_num_label:
                        attorney_num_data = attorney_num_label.find_next_sibling('div', class_='detail-data')
                        if attorney_num_data:
                            attorney_data['attorney_number'] = attorney_num_data.get_text().strip()
                    
                    # Phone
                    phone_label = modal.find('div', string='Phone')
                    if phone_label:
                        phone_data = phone_label.find_next_sibling('div', class_='detail-data')
                        if phone_data:
                            attorney_data['phone'] = phone_data.get_text().strip()
                    
                    # Fax
                    fax_label = modal.find('div', string='Fax')
                    if fax_label:
                        fax_data = fax_label.find_next_sibling('div', class_='detail-data')
                        if fax_data:
                            attorney_data['fax'] = fax_data.get_text().strip()
                    
                    # Address
                    address_label = modal.find('div', string='Address')
                    if address_label:
                        address_data = address_label.find_next_sibling('div', class_='detail-data')
                        if address_data:
                            attorney_data['address'] = address_data.get_text().strip().replace('<br>', '\n')
                    
                    if attorney_data:
                        self.extracted_data['attorneys'].append(attorney_data)
                        
        except Exception as e:
            logger.warning(f"Error extracting attorney details: {str(e)}")
    
    def _extract_docket_entries(self, soup: BeautifulSoup) -> None:
        """Extract docket entries and case timeline."""
        try:
            # Look for docket/timeline table
            docket_tables = soup.find_all('table')
            
            for table in docket_tables:
                # Check if this looks like a docket table
                headers = table.find_all('th')
                if headers:
                    header_texts = [h.get_text().strip().lower() for h in headers]
                    if any(keyword in ' '.join(header_texts) for keyword in ['date', 'entry', 'description', 'text']):
                        # This looks like a docket table
                        rows = table.find_all('tr')
                        for row in rows[1:]:  # Skip header row
                            cells = row.find_all('td')
                            if cells:
                                entry = {}
                                for i, cell in enumerate(cells):
                                    if i < len(headers):
                                        header_text = headers[i].get_text().strip().lower()
                                        cell_text = cell.get_text().strip()
                                        entry[header_text] = cell_text
                                
                                if entry:
                                    self.extracted_data['docket_entries'].append(entry)
            
            # Also look for case events in div elements with ng-bind-html
            event_divs = soup.find_all('div', {'ng-bind-html': True})
            for div in event_divs:
                event_text = div.get_text().strip()
                if event_text and len(event_text) > 20:  # Filter out short/empty entries
                    self.extracted_data['case_events'].append({
                        'text': event_text,
                        'extracted_from': 'ng-bind-html'
                    })
                    
        except Exception as e:
            logger.warning(f"Error extracting docket entries: {str(e)}")
    
    def _extract_embedded_json_data(self, soup: BeautifulSoup) -> None:
        """Extract embedded JSON data from the page."""
        try:
            # Look for JSON data in script tags or angular-json-explorer
            json_explorer = soup.find('div', class_='angular-json-explorer')
            if json_explorer:
                # Try to extract structured data from the JSON explorer
                json_text = json_explorer.get_text()
                self.extracted_data['json_data']['raw_json_explorer'] = json_text
                
                # Extract specific structured data
                self._parse_json_explorer_content(json_text)
            
            # Look for script tags with JSON data
            script_tags = soup.find_all('script')
            for script in script_tags:
                script_content = script.get_text()
                if 'case' in script_content and ('{' in script_content and '}' in script_content):
                    # Try to extract JSON objects
                    try:
                        # Simple regex to find JSON-like structures
                        json_matches = re.findall(r'\{[^{}]*\}', script_content)
                        for match in json_matches:
                            try:
                                parsed_json = json.loads(match)
                                self.extracted_data['json_data']['script_json'] = parsed_json
                                break
                            except:
                                continue
                    except:
                        pass
                        
        except Exception as e:
            logger.warning(f"Error extracting JSON data: {str(e)}")
    
    def _parse_json_explorer_content(self, json_text: str) -> None:
        """Parse the JSON explorer content to extract structured data."""
        try:
            # Extract case information
            case_match = re.search(r'case.*?full.*?"([^"]+)"', json_text)
            if case_match:
                self.extracted_data['json_data']['case_number_from_json'] = case_match.group(1)
            
            # Extract dates
            filing_date_match = re.search(r'filing.*?"([^"]+)"', json_text)
            if filing_date_match:
                self.extracted_data['json_data']['filing_date'] = filing_date_match.group(1)
            
            # Extract balance information
            balance_matches = re.findall(r'"(\d+\.?\d*)"', json_text)
            if balance_matches:
                self.extracted_data['json_data']['numeric_values'] = balance_matches
                
        except Exception as e:
            logger.warning(f"Error parsing JSON explorer content: {str(e)}")
    
    def _extract_case_events(self, soup: BeautifulSoup) -> None:
        """Extract case events and timeline information."""
        try:
            # Look for tracking numbers and service information
            text_content = soup.get_text()
            
            # Extract USPS tracking numbers
            tracking_matches = re.findall(r'USPS Tracking Number: (\d+)', text_content)
            if tracking_matches:
                self.extracted_data['case_events'].append({
                    'type': 'service_tracking',
                    'tracking_numbers': tracking_matches
                })
            
            # Extract complaint filing information
            if 'COMPLAINT FILED' in text_content:
                complaint_match = re.search(r'COMPLAINT FILED[^.]*\.', text_content)
                if complaint_match:
                    self.extracted_data['case_events'].append({
                        'type': 'complaint_filed',
                        'description': complaint_match.group(0)
                    })
                    
        except Exception as e:
            logger.warning(f"Error extracting case events: {str(e)}")
    
    def _extract_documents_information(self, soup: BeautifulSoup) -> None:
        """Extract information about case documents."""
        try:
            # Look for document links or references
            links = soup.find_all('a')
            
            for link in links:
                href = link.get('href', '')
                link_text = link.get_text().strip()
                
                # Look for document-related links
                if any(keyword in href.lower() for keyword in ['document', 'pdf', 'file']):
                    self.extracted_data['documents'].append({
                        'type': 'link',
                        'href': href,
                        'text': link_text
                    })
                
                # Look for efile links
                if 'efile' in href:
                    self.extracted_data['documents'].append({
                        'type': 'efile',
                        'href': href,
                        'text': link_text
                    })
                    
        except Exception as e:
            logger.warning(f"Error extracting documents information: {str(e)}")
    
    def _extract_meta_information(self, soup: BeautifulSoup) -> None:
        """Extract meta information from the HTML."""
        try:
            # Page title
            title = soup.find('title')
            if title:
                self.extracted_data['meta_information']['page_title'] = title.get_text().strip()
            
            # Meta tags
            meta_tags = soup.find_all('meta')
            meta_data = {}
            for meta in meta_tags:
                name = meta.get('name') or meta.get('property')
                content = meta.get('content')
                if name and content:
                    meta_data[name] = content
            
            if meta_data:
                self.extracted_data['meta_information']['meta_tags'] = meta_data
            
            # Extract page URL if available
            url_matches = re.findall(r'https?://[^\s<>"\']+', soup.get_text())
            if url_matches:
                self.extracted_data['meta_information']['urls_found'] = list(set(url_matches))
                
        except Exception as e:
            logger.warning(f"Error extracting meta information: {str(e)}")
    
    def _extract_raw_text_content(self, soup: BeautifulSoup) -> None:
        """Extract important raw text content for further analysis."""
        try:
            # Get all text content
            all_text = soup.get_text()
            
            # Extract important sections
            lines = all_text.split('\n')
            important_lines = []
            
            for line in lines:
                line = line.strip()
                if line and len(line) > 3:  # Filter out very short lines
                    # Keep lines that contain important information
                    if any(keyword in line.upper() for keyword in [
                        'CASE', 'COURT', 'JUDGE', 'PLAINTIFF', 'DEFENDANT', 
                        'ATTORNEY', 'FILED', 'STATUS', 'BALANCE', 'COMPLAINT',
                        'TRACKING', 'SERVICE', 'SUMMONS', 'INSTRUCTIONS'
                    ]):
                        important_lines.append(line)
            
            self.extracted_data['raw_text_content'] = important_lines[:100]  # Limit to first 100 important lines
            
        except Exception as e:
            logger.warning(f"Error extracting raw text content: {str(e)}")
    
    def save_to_json(self, output_file: str) -> None:
        """Save extracted data to JSON file."""
        try:
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(self.extracted_data, f, indent=2, ensure_ascii=False)
            logger.info(f"Data saved to {output_file}")
        except Exception as e:
            logger.error(f"Error saving to JSON: {str(e)}")
    
    def save_to_csv(self, output_file: str) -> None:
        """Save extracted data to CSV file (flattened structure)."""
        try:
            # Flatten the data structure for CSV
            flattened_data = self._flatten_dict(self.extracted_data)
            
            if flattened_data:
                with open(output_file, 'w', newline='', encoding='utf-8') as f:
                    writer = csv.DictWriter(f, fieldnames=flattened_data.keys())
                    writer.writeheader()
                    writer.writerow(flattened_data)
                logger.info(f"Data saved to {output_file}")
        except Exception as e:
            logger.error(f"Error saving to CSV: {str(e)}")
    
    def _flatten_dict(self, d: Dict, parent_key: str = '', sep: str = '_') -> Dict:
        """Flatten nested dictionary for CSV export."""
        items = []
        for k, v in d.items():
            new_key = f"{parent_key}{sep}{k}" if parent_key else k
            if isinstance(v, dict):
                items.extend(self._flatten_dict(v, new_key, sep=sep).items())
            elif isinstance(v, list):
                # Convert lists to string representation
                items.append((new_key, str(v)))
            else:
                items.append((new_key, v))
        return dict(items)
    
    def print_summary(self) -> None:
        """Print a summary of extracted data."""
        print("\n" + "="*60)
        print("COURT CASE DATA EXTRACTION SUMMARY")
        print("="*60)
        
        # Basic info
        basic_info = self.extracted_data.get('case_basic_info', {})
        if basic_info:
            print(f"Case Number: {basic_info.get('case_number', 'N/A')}")
            print(f"Case Title: {basic_info.get('case_title', 'N/A')}")
            print(f"Court: {basic_info.get('court', 'N/A')}")
            print(f"Judge: {basic_info.get('judge', 'N/A')}")
        
        # Case details
        details = self.extracted_data.get('case_details', {})
        if details:
            print(f"Case Type: {details.get('case_type', 'N/A')}")
            print(f"Filed Date: {details.get('filed_date', 'N/A')}")
            print(f"Status: {details.get('case_status', 'N/A')}")
        
        # Financial info
        financial = self.extracted_data.get('financial_info', {})
        if financial:
            print(f"Total Costs: {financial.get('costs', 'N/A')}")
            print(f"Payments: {financial.get('payments', 'N/A')}")
            print(f"Balance: {financial.get('balance', 'N/A')}")
        
        # Parties count
        parties_count = len(self.extracted_data.get('parties', []))
        attorneys_count = len(self.extracted_data.get('attorneys', []))
        print(f"Parties: {parties_count}")
        print(f"Attorneys: {attorneys_count}")
        
        # Docket entries
        docket_count = len(self.extracted_data.get('docket_entries', []))
        events_count = len(self.extracted_data.get('case_events', []))
        print(f"Docket Entries: {docket_count}")
        print(f"Case Events: {events_count}")
        
        print("="*60)


def main():
    """Main function to run the parser."""
    parser = argparse.ArgumentParser(description='Parse Stark County court case HTML files')
    parser.add_argument('input_file', help='Input HTML file path')
    parser.add_argument('--output-json', help='Output JSON file path')
    parser.add_argument('--output-csv', help='Output CSV file path')
    parser.add_argument('--summary', action='store_true', help='Print summary to console')
    
    args = parser.parse_args()
    
    # Create parser instance
    html_parser = CourtCaseHTMLParser()
    
    # Parse the HTML file
    extracted_data = html_parser.parse_html_file(args.input_file)
    
    # Handle errors
    if 'error' in extracted_data:
        print(f"Error parsing file: {extracted_data['error']}")
        return
    
    # Save outputs
    if args.output_json:
        html_parser.save_to_json(args.output_json)
    
    if args.output_csv:
        html_parser.save_to_csv(args.output_csv)
    
    # Print summary if requested
    if args.summary or (not args.output_json and not args.output_csv):
        html_parser.print_summary()
    
    # If no specific output format requested, create default files
    if not args.output_json and not args.output_csv and not args.summary:
        base_name = os.path.splitext(os.path.basename(args.input_file))[0]
        default_json = f"{base_name}_parsed_data.json"
        default_csv = f"{base_name}_parsed_data.csv"
        
        html_parser.save_to_json(default_json)
        html_parser.save_to_csv(default_csv)
        
        print(f"\nDefault output files created:")
        print(f"JSON: {default_json}")
        print(f"CSV: {default_csv}")


if __name__ == "__main__":
    main()
