#!/usr/bin/env python3
"""
Cuyahoga County E-filing Live Parser

This script combines web scraping and HTML parsing to directly extract
submission details from the Cuyahoga County e-filing system including:
- Submission ID
- Submission Title
- Submission Date
- Submission Category
- Submission Status
- Download Documents

Author: Generated for Cuyahoga County E-filing Analysis
Date: September 14, 2025
"""

import os
import re
import json
import time
import pandas as pd
from bs4 import BeautifulSoup
from datetime import datetime
import urllib.parse
from typing import List, Dict, Any, Optional

# Selenium imports
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, WebDriverException

# Import configuration
try:
    from pipeline_config import (
        MAX_RETRIES_BROWSER, BROWSER_RETRY_DELAY, PAGE_LOAD_TIMEOUT
    )
except ImportError:
    # Fallback defaults
    MAX_RETRIES_BROWSER = 3
    BROWSER_RETRY_DELAY = 5
    PAGE_LOAD_TIMEOUT = 60


class CuyahogaLiveParser:
    """Live parser for Cuyahoga County E-filing submission data"""
    
    def __init__(self, proxy: Optional[str] = None, headless: bool = False):
        """
        Initialize the live parser
        
        Args:
            proxy (str, optional): Proxy server address (format: host:port)
            headless (bool): Whether to run browser in headless mode
        """
        self.target_url = "https://cpdocket.cp.cuyahogacounty.gov/SubmittedEfilingComplaints.aspx"
        self.proxy = proxy
        self.headless = headless
        self.driver = None
        self.submissions_data = []
        
    def setup_driver(self) -> bool:
        """
        Setup Chrome driver with proxy and anti-detection options
        
        Returns:
            bool: True if successful, False otherwise
        """
        try:
            print("Setting up Chrome driver...")
            options = Options()
            
            # Proxy configuration
            if self.proxy:
                options.add_argument(f'--proxy-server=http://{self.proxy}')
                print(f"Using proxy: {self.proxy}")
            
            # Anti-detection options
            options.add_argument('--disable-blink-features=AutomationControlled')
            options.add_experimental_option("excludeSwitches", ["enable-automation"])
            options.add_experimental_option('useAutomationExtension', False)
            options.add_argument('--disable-web-security')
            options.add_argument('--allow-running-insecure-content')
            options.add_argument('--no-sandbox')
            options.add_argument('--disable-dev-shm-usage')
            
            # User agent
            options.add_argument('--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
            
            # Headless mode
            if self.headless:
                options.add_argument('--headless')
                print("Running in headless mode")
            
            self.driver = webdriver.Chrome(options=options)
            
            # Hide webdriver property
            self.driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
            
            # Set page load timeout
            self.driver.set_page_load_timeout(60)
            
            print("✅ Chrome driver setup complete")
            return True
            
        except Exception as e:
            print(f"❌ Failed to setup Chrome driver: {e}")
            return False
    
    def navigate_to_page(self) -> bool:
        """
        Navigate to the Cuyahoga County submissions page with retry logic
        
        Returns:
            bool: True if successful, False otherwise
        """
        last_error = None
        
        for attempt in range(MAX_RETRIES_BROWSER):
            try:
                print(f"🌐 Navigating to: {self.target_url} (Attempt {attempt + 1}/{MAX_RETRIES_BROWSER})")
                self.driver.get(self.target_url)
                
                # Wait for page to load
                print("⏳ Waiting for page to load...")
                time.sleep(5)
                
                # Wait for the main form or table to be present
                try:
                    WebDriverWait(self.driver, 30).until(
                        EC.any_of(
                            EC.presence_of_element_located((By.CSS_SELECTOR, "table")),
                            EC.presence_of_element_located((By.ID, "form1")),
                            EC.presence_of_element_located((By.CSS_SELECTOR, ".aspNetHidden"))
                        )
                    )
                    print("✅ Page loaded successfully")
                    
                    # Get page info
                    current_url = self.driver.current_url
                    page_title = self.driver.title
                    
                    print(f"📊 Page Information:")
                    print(f"   Current URL: {current_url}")
                    print(f"   Page Title: {page_title}")
                    
                    return True
                    
                except TimeoutException:
                    print("⚠️ Timeout waiting for page elements, but continuing...")
                    return True
                    
            except Exception as e:
                last_error = e
                print(f"❌ Error navigating to page (attempt {attempt + 1}): {e}")
                
                if attempt < MAX_RETRIES_BROWSER - 1:
                    print(f"⏳ Retrying in {BROWSER_RETRY_DELAY} seconds...")
                    time.sleep(BROWSER_RETRY_DELAY)
                    
                    # Try to refresh or recreate driver if needed
                    try:
                        if self.driver:
                            self.driver.refresh()
                            time.sleep(3)
                    except:
                        print("🔄 Recreating driver...")
                        self.cleanup_driver()
                        if not self.setup_driver():
                            continue
                else:
                    print(f"❌ All {MAX_RETRIES_BROWSER} navigation attempts failed")
        
        print(f"❌ Final navigation error: {last_error}")
        return False
    
    def get_page_html(self) -> str:
        """
        Get the current page HTML content
        
        Returns:
            str: HTML content
        """
        try:
            html_content = self.driver.page_source
            print(f"📄 Retrieved HTML content ({len(html_content):,} characters)")
            return html_content
        except Exception as e:
            print(f"❌ Error getting page HTML: {e}")
            return ""
    
    def clean_text(self, text: str) -> str:
        """
        Clean and normalize text content
        
        Args:
            text (str): Raw text to clean
            
        Returns:
            str: Cleaned text
        """
        if not text:
            return ""
        
        # Remove extra whitespace and newlines
        cleaned = re.sub(r'\s+', ' ', text.strip())
        
        # Decode HTML entities
        cleaned = urllib.parse.unquote(cleaned)
        
        return cleaned
    
    def extract_submission_id(self, cell_text: str) -> str:
        """
        Extract submission ID from cell text
        
        Args:
            cell_text (str): Text content of the cell
            
        Returns:
            str: Extracted submission ID
        """
        # Look for patterns like 3600790, 3607643, etc.
        id_match = re.search(r'\b(36\d{5})\b', cell_text)
        if id_match:
            return id_match.group(1)
        
        # Fallback: look for any sequence of 7 digits
        id_match = re.search(r'\b(\d{7})\b', cell_text)
        if id_match:
            return id_match.group(1)
        
        return self.clean_text(cell_text)
    
    def extract_date(self, cell_text: str) -> str:
        """
        Extract and format date from cell text
        
        Args:
            cell_text (str): Text content of the cell
            
        Returns:
            str: Formatted date string
        """
        cleaned_text = self.clean_text(cell_text)
        
        # Common date patterns including time
        date_patterns = [
            r'\b(\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}:\d{2}\s+(?:AM|PM))\b',  # MM/DD/YYYY HH:MM:SS AM/PM
            r'\b(\d{1,2}/\d{1,2}/\d{4})\b',  # MM/DD/YYYY or M/D/YYYY
            r'\b(\d{1,2}-\d{1,2}-\d{4})\b',  # MM-DD-YYYY or M-D-YYYY
            r'\b(\d{4}-\d{1,2}-\d{1,2})\b',  # YYYY-MM-DD
        ]
        
        for pattern in date_patterns:
            date_match = re.search(pattern, cleaned_text)
            if date_match:
                return date_match.group(1)
        
        return cleaned_text
    
    def extract_document_filename(self, cell_html: str) -> str:
        """
        Extract document filename from download links
        
        Args:
            cell_html (str): HTML content of the cell
            
        Returns:
            str: Document filename or link text
        """
        if not cell_html:
            return ""
        
        # Parse the cell HTML to find links
        cell_soup = BeautifulSoup(cell_html, 'html.parser')
        
        # Look for download links
        links = cell_soup.find_all('a')
        filenames = []
        
        for link in links:
            href = link.get('href', '')
            text = self.clean_text(link.get_text())
            
            # Extract filename from href
            if href:
                # Look for filename in URL
                filename_match = re.search(r'/([^/]+\.(pdf|zip|doc|docx))$', href, re.IGNORECASE)
                if filename_match:
                    filenames.append(filename_match.group(1))
                elif text and text.lower() not in ['download', 'view', 'open']:
                    filenames.append(text)
            elif text:
                filenames.append(text)
        
        return '; '.join(filenames) if filenames else self.clean_text(cell_html)
    
    def parse_submissions_from_html(self, html_content: str) -> List[Dict[str, Any]]:
        """
        Parse submissions from HTML content
        
        Args:
            html_content (str): HTML content to parse
            
        Returns:
            List[Dict]: List of submission records
        """
        submissions = []
        
        if not html_content:
            print("Error: No HTML content to parse")
            return submissions
        
        print("🔍 Parsing HTML content for submissions...")
        soup = BeautifulSoup(html_content, 'html.parser')
        
        # Find the main data table
        tables = soup.find_all('table')
        
        target_table = None
        for table in tables:
            # Look for table headers that match our expected columns
            headers = table.find_all(['th', 'td'])
            header_text = ' '.join([h.get_text().strip() for h in headers[:10]])
            
            if any(keyword in header_text.lower() for keyword in ['submission', 'date', 'status', 'download']):
                target_table = table
                break
        
        if not target_table:
            print("Warning: Could not find submissions table with expected headers")
            # Fallback: use the largest table
            if tables:
                target_table = max(tables, key=lambda t: len(t.find_all('tr')))
                print(f"Using largest table with {len(target_table.find_all('tr'))} rows")
        
        if not target_table:
            print("Error: No suitable table found in HTML")
            return submissions
        
        # Extract rows
        rows = target_table.find_all('tr')
        
        if len(rows) < 2:
            print("Error: Table has insufficient rows")
            return submissions
        
        # Find header row
        header_row = None
        data_start_idx = 1
        
        for i, row in enumerate(rows[:3]):
            cells = row.find_all(['th', 'td'])
            if len(cells) >= 5:
                header_text = ' '.join([cell.get_text().strip().lower() for cell in cells])
                if any(keyword in header_text for keyword in ['submission', 'date', 'status']):
                    header_row = row
                    data_start_idx = i + 1
                    break
        
        if not header_row:
            print("Warning: Could not identify header row, using first row")
            header_row = rows[0]
            data_start_idx = 1
        
        # Extract headers
        header_cells = header_row.find_all(['th', 'td'])
        headers = [self.clean_text(cell.get_text()) for cell in header_cells]
        
        print(f"Found headers: {headers}")
        print(f"Processing {len(rows) - data_start_idx} data rows...")
        
        # Process data rows
        for row_idx, row in enumerate(rows[data_start_idx:], start=data_start_idx):
            cells = row.find_all(['th', 'td'])
            
            if len(cells) < 5:
                continue
            
            # Extract cell data
            cell_data = []
            for cell in cells:
                cell_html = str(cell)
                cell_text = self.clean_text(cell.get_text())
                cell_data.append((cell_text, cell_html))
            
            # Map to submission fields
            submission = {
                'row_number': row_idx,
                'submission_id': '',
                'submission_title': '',
                'submission_date': '',
                'submission_category': '',
                'submission_status': '',
                'download_documents': '',
                'extraction_timestamp': datetime.now().isoformat()
            }
            
            # Try to intelligently map columns
            if len(cell_data) >= 6:
                submission['submission_id'] = self.extract_submission_id(cell_data[0][0])
                submission['submission_title'] = cell_data[1][0]
                submission['submission_date'] = self.extract_date(cell_data[2][0])
                submission['submission_category'] = cell_data[3][0]
                submission['submission_status'] = cell_data[4][0]
                submission['download_documents'] = self.extract_document_filename(cell_data[5][1])
            else:
                # Fallback: fill available columns
                for i, (text, html) in enumerate(cell_data):
                    if i == 0:
                        submission['submission_id'] = self.extract_submission_id(text)
                    elif i == 1:
                        submission['submission_title'] = text
                    elif i == 2:
                        submission['submission_date'] = self.extract_date(text)
                    elif i == 3:
                        submission['submission_category'] = text
                    elif i == 4:
                        submission['submission_status'] = text
                    elif i == 5:
                        submission['download_documents'] = self.extract_document_filename(html)
            
            # Only add if we have some meaningful data
            if any([submission['submission_id'], submission['submission_title'], submission['submission_date']]):
                submissions.append(submission)
        
        print(f"✅ Successfully parsed {len(submissions)} submissions")
        return submissions
    
    def scrape_and_parse(self) -> List[Dict[str, Any]]:
        """
        Main method to scrape the website and parse submissions
        
        Returns:
            List[Dict]: List of submission records
        """
        if not self.setup_driver():
            return []
        
        try:
            if not self.navigate_to_page():
                return []
            
            # Get HTML content
            html_content = self.get_page_html()
            if not html_content:
                return []
            
            # Optional: Save HTML for debugging
            debug_file = f"debug_html_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
            try:
                with open(debug_file, 'w', encoding='utf-8') as f:
                    f.write(html_content)
                print(f"📄 Debug HTML saved to: {debug_file}")
            except:
                pass
            
            # Parse submissions
            self.submissions_data = self.parse_submissions_from_html(html_content)
            return self.submissions_data
            
        finally:
            if self.driver:
                print("🔄 Closing browser...")
                self.driver.quit()
    
    def save_to_json(self, output_path: str) -> bool:
        """Save parsed data to JSON file"""
        try:
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(self.submissions_data, f, indent=2, ensure_ascii=False)
            print(f"📁 Data saved to JSON: {output_path}")
            return True
        except Exception as e:
            print(f"❌ Error saving JSON: {str(e)}")
            return False
    
    def save_to_csv(self, output_path: str) -> bool:
        """Save parsed data to CSV file"""
        try:
            if not self.submissions_data:
                print("No data to save")
                return False
            
            df = pd.DataFrame(self.submissions_data)
            df.to_csv(output_path, index=False, encoding='utf-8')
            print(f"📁 Data saved to CSV: {output_path}")
            return True
        except Exception as e:
            print(f"❌ Error saving CSV: {str(e)}")
            return False
    
    def save_to_excel(self, output_path: str) -> bool:
        """Save parsed data to Excel file"""
        try:
            if not self.submissions_data:
                print("No data to save")
                return False
            
            df = pd.DataFrame(self.submissions_data)
            df.to_excel(output_path, index=False, engine='openpyxl')
            print(f"📁 Data saved to Excel: {output_path}")
            return True
        except Exception as e:
            print(f"❌ Error saving Excel: {str(e)}")
            return False
    
    def print_summary(self):
        """Print a summary of parsed data"""
        if not self.submissions_data:
            print("No submissions data available")
            return
        
        print(f"\n{'='*60}")
        print(f"CUYAHOGA COUNTY E-FILING SUBMISSIONS SUMMARY")
        print(f"{'='*60}")
        print(f"Total Submissions: {len(self.submissions_data)}")
        
        # Date analysis
        dates = [s.get('submission_date', '') for s in self.submissions_data if s.get('submission_date')]
        if dates:
            print(f"\nDate Range:")
            print(f"  Earliest: {min(dates)}")
            print(f"  Latest: {max(dates)}")
        
        # Count by category
        category_counts = {}
        status_counts = {}
        
        for submission in self.submissions_data:
            category = submission.get('submission_category', 'Unknown')
            status = submission.get('submission_status', 'Unknown')
            
            category_counts[category] = category_counts.get(category, 0) + 1
            status_counts[status] = status_counts.get(status, 0) + 1
        
        print(f"\nSubmission Categories:")
        for category, count in sorted(category_counts.items(), key=lambda x: x[1], reverse=True):
            print(f"  {category}: {count}")
        
        print(f"\nSubmission Statuses:")
        for status, count in sorted(status_counts.items(), key=lambda x: x[1], reverse=True):
            print(f"  {status}: {count}")
        
        # Show first few submissions
        print(f"\nFirst 5 submissions:")
        for i, submission in enumerate(self.submissions_data[:5]):
            print(f"\n{i+1}. ID: {submission.get('submission_id', 'N/A')}")
            title = submission.get('submission_title', 'N/A')
            if len(title) > 60:
                title = title[:60] + "..."
            print(f"   Title: {title}")
            print(f"   Date: {submission.get('submission_date', 'N/A')}")
            print(f"   Category: {submission.get('submission_category', 'N/A')}")
            print(f"   Status: {submission.get('submission_status', 'N/A')}")
            print(f"   Documents: {submission.get('download_documents', 'N/A')}")


def main():
    """Main function"""
    print("Cuyahoga County E-filing Live Parser")
    print("=" * 50)
    
    # Configuration
    proxy = "us-pr.oxylabs.io:10001"  # Set to None if no proxy needed
    headless = False  # Set to True for headless mode
    
    # Initialize parser
    parser = CuyahogaLiveParser(proxy=proxy, headless=headless)
    
    # Scrape and parse
    print("🚀 Starting live scraping and parsing...")
    submissions = parser.scrape_and_parse()
    
    if not submissions:
        print("❌ No submissions found or scraping failed")
        return
    
    # Print summary
    parser.print_summary()
    
    # Save data
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_name = f"cuyahoga_live_submissions_{timestamp}"
    
    print(f"\n📊 Saving data...")
    
    # Save to different formats
    json_file = f"{base_name}.json"
    parser.save_to_json(json_file)
    
    csv_file = f"{base_name}.csv"
    parser.save_to_csv(csv_file)
    
    try:
        excel_file = f"{base_name}.xlsx"
        parser.save_to_excel(excel_file)
    except ImportError:
        print("Note: Install openpyxl to save Excel files")
    
    print(f"\n✅ Parsing complete!")
    print(f"Found {len(submissions)} submissions")
    print(f"CSV saved to: {csv_file}")
    print(f"JSON saved to: {json_file}")


if __name__ == "__main__":
    main()
