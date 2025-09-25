#!/usr/bin/env python3
"""
FINAL FIXED Scraper - Downloads actual PDFs to case folders
============================================================
Fixes all issues: downloads PDFs, saves in case folders, gets all HTMLs
"""

import os
import time
import re
import requests
from datetime import datetime
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from webdriver_manager.chrome import ChromeDriverManager

# Exact XPaths as provided by user
XPATHS = {
    "EMAIL_INPUT": "/html/body/div[4]/div[1]/div[2]/div[1]/form/fieldset/section[1]/label[2]/input",
    "PASSWORD_INPUT": "/html/body/div[4]/div[1]/div[2]/div[1]/form/fieldset/section[2]/label[2]/input",
    "SIGNIN_BUTTON": "/html/body/div[4]/div[1]/div[2]/div[1]/form/footer/button[1]",
    "DATE_INPUT": "/html/body/div[1]/div[2]/div/div[2]/section/div[1]/div/cjis-widget/article/div/div/div[2]/div/div/div[1]/div/div/div/form/div[2]/div[1]/input",
    "TABLE_CONTAINER": "/html/body/div[1]/div[2]/div/div[2]/section/div[2]/div/cjis-widget/article/div/div/div[2]/div[2]/div[4]/cjis-grid/div[2]",
    "SCROLL_AREA": "/html/body/div[1]/div[2]/div/div[2]/section/div[2]/div/cjis-widget/article/div/div/div[2]/div[2]/div[4]/cjis-grid/div[2]/div/div[2]/div[2]"
}

# Credentials and config
EMAIL = "attorneyservicesneo@yahoo.com"
PASSWORD = "$kylar1738"
TARGET_DATE = "09/02/2025"
WEBSITE_URL = "https://www.starkcjis.org/#/search"

# Create main directory for case data
CASES_DIR = "Cases_Data_FINAL"
os.makedirs(CASES_DIR, exist_ok=True)

def wait_for_page_load(driver, timeout=10):
    """Wait for page to completely load"""
    try:
        WebDriverWait(driver, timeout).until(
            lambda d: d.execute_script("return document.readyState") == "complete"
        )
        time.sleep(2)  # Extra stability wait
    except TimeoutException:
        print("⚠️ Page load timeout, continuing anyway...")

def wait_for_element_safely(driver, by, value, timeout=10, clickable=False):
    """Wait for element to be present and optionally clickable"""
    try:
        if clickable:
            element = WebDriverWait(driver, timeout).until(
                EC.element_to_be_clickable((by, value))
            )
        else:
            element = WebDriverWait(driver, timeout).until(
                EC.presence_of_element_located((by, value))
            )
        return element
    except TimeoutException:
        return None

def create_driver():
    """Create Chrome driver"""
    opts = webdriver.ChromeOptions()
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--window-size=1600,1000")
    opts.add_argument("--disable-web-security")
    opts.add_argument("--allow-running-insecure-content")
    
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=opts)
    driver.maximize_window()
    return driver

def login_and_search(driver):
    """Complete login and search process"""
    print("🚀 Starting login and search process...")
    
    # Step 1: Open website
    print("🌐 Opening website...")
    driver.get(WEBSITE_URL)
    wait_for_page_load(driver)
    
    # Step 2: Enter email
    print("📧 Entering email...")
    email_input = wait_for_element_safely(driver, By.XPATH, XPATHS["EMAIL_INPUT"], clickable=True)
    if not email_input:
        raise Exception("Could not find email input")
    email_input.clear()
    email_input.send_keys(EMAIL)
    email_input.send_keys(Keys.ENTER)
    time.sleep(2)
    
    # Step 3: Enter password
    print("🔑 Entering password...")
    password_input = wait_for_element_safely(driver, By.XPATH, XPATHS["PASSWORD_INPUT"], clickable=True)
    if not password_input:
        raise Exception("Could not find password input")
    password_input.clear()
    password_input.send_keys(PASSWORD)
    time.sleep(1)
    
    # Step 4: Click sign in
    print("🚀 Clicking sign in...")
    signin_button = wait_for_element_safely(driver, By.XPATH, XPATHS["SIGNIN_BUTTON"], clickable=True)
    if not signin_button:
        raise Exception("Could not find sign in button")
    signin_button.click()
    wait_for_page_load(driver, timeout=15)
    
    # Wait extra time for page to fully load after login
    print("⏳ Waiting for page to fully load after login...")
    time.sleep(5)
    
    # Step 4.1: Navigate to first xpath and click
    print("🎯 Navigating to first search filter...")
    first_filter = wait_for_element_safely(driver, By.XPATH, "/html/body/div[1]/div[2]/div/div[2]/section/div[1]/div/cjis-widget/article/div/div/div[2]/div/div/div[1]/div/form/div/section[1]/div/ul/li/input", clickable=True, timeout=30)
    if not first_filter:
        print("❌ First filter not found with full xpath, trying shorter xpath...")
        # Try a shorter, more flexible xpath
        first_filter = wait_for_element_safely(driver, By.XPATH, "//section[1]//input", clickable=True, timeout=10)
        if not first_filter:
            print("❌ Could not find first search filter with any xpath")
            print(f"📄 Current URL: {driver.current_url}")
            raise Exception("Could not find first search filter")
    first_filter.click()
    first_filter.send_keys(Keys.ENTER)
    time.sleep(1)
    
    # Step 4.2: Navigate to second xpath and navigate
    print("🎯 Navigating to second search filter...")
    second_filter = wait_for_element_safely(driver, By.XPATH, "/html/body/div[1]/div[2]/div/div[2]/section/div[1]/div/cjis-widget/article/div/div/div[2]/div/div/div[1]/div/form/div/section[2]/div/ul/li/input", clickable=True, timeout=30)
    if not second_filter:
        print("❌ Second filter not found with full xpath, trying shorter xpath...")
        # Try a shorter, more flexible xpath
        second_filter = wait_for_element_safely(driver, By.XPATH, "//section[2]//input", clickable=True, timeout=10)
        if not second_filter:
            print("❌ Could not find second search filter with any xpath")
            print(f"📄 Current URL: {driver.current_url}")
            raise Exception("Could not find second search filter")
    second_filter.click()
    time.sleep(0.5)
    # Press down arrow 2 times then enter
    second_filter.send_keys(Keys.ARROW_DOWN)
    time.sleep(0.3)
    second_filter.send_keys(Keys.ARROW_DOWN)
    time.sleep(0.3)
    second_filter.send_keys(Keys.ENTER)
    time.sleep(1)
    
    # Step 5: Enter date
    print(f"📅 Entering date: {TARGET_DATE}")
    date_input = wait_for_element_safely(driver, By.XPATH, XPATHS["DATE_INPUT"], clickable=True)
    if not date_input:
        raise Exception("Could not find date input")
    date_input.clear()
    date_input.send_keys(TARGET_DATE)
    date_input.send_keys(Keys.ENTER)
    wait_for_page_load(driver)
    
    # Step 6: Wait for table
    print("📋 Waiting for table...")
    table_container = wait_for_element_safely(driver, By.XPATH, XPATHS["TABLE_CONTAINER"], timeout=30)
    if not table_container:
        raise Exception("Could not find table")
    time.sleep(3)  # Extra wait for table to populate
    
    return True

def download_pdf_from_url(pdf_url, file_path, driver):
    """Download PDF using browser cookies for authentication"""
    try:
        # Get cookies from browser for authentication
        cookies = driver.get_cookies()
        session = requests.Session()
        
        # Add cookies to session
        for cookie in cookies:
            session.cookies.set(cookie['name'], cookie['value'])
        
        # Add headers to mimic browser
        headers = {
            'User-Agent': driver.execute_script("return navigator.userAgent;"),
            'Referer': driver.current_url,
            'Accept': 'application/pdf,*/*'
        }
        
        # Download PDF
        response = session.get(pdf_url, headers=headers, stream=True)
        
        if response.status_code == 200:
            with open(file_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            return True
        else:
            print(f"❌ HTTP {response.status_code} for {pdf_url}")
            return False
            
    except Exception as e:
        print(f"❌ Download error: {e}")
        return False

def get_completed_cases():
    """Get list of cases that already have HTML files (already processed)"""
    completed = []
    if not os.path.exists(CASES_DIR):
        return completed
    
    for folder_name in os.listdir(CASES_DIR):
        folder_path = os.path.join(CASES_DIR, folder_name)
        if os.path.isdir(folder_path):
            html_file = os.path.join(folder_path, f"{folder_name}_details.html")
            if os.path.exists(html_file):
                completed.append(folder_name)
    
    return completed

def filter_remaining_cases(all_cases):
    """Filter out cases that are already completed"""
    completed = get_completed_cases()
    remaining = [case for case in all_cases if case not in completed]
    
    if completed:
        print(f"📋 Found {len(completed)} already completed cases:")
        for case in sorted(completed):
            print(f"✅ {case} (skipping)")
        print(f"\n🎯 Processing {len(remaining)} remaining cases...")
    
    return remaining

def scroll_to_case_in_grid(driver, case_number):
    """Scroll the virtualized grid until the target case is visible in DOM"""
    print(f"🔄 Scrolling to find case: {case_number}")
    
    table_container = wait_for_element_safely(driver, By.XPATH, XPATHS["TABLE_CONTAINER"], timeout=10)
    scroll_area = wait_for_element_safely(driver, By.XPATH, XPATHS["SCROLL_AREA"], timeout=10)
    
    if not table_container or not scroll_area:
        return False
    
    # Reset scroll to top first
    driver.execute_script("arguments[0].scrollTop = 0;", scroll_area)
    time.sleep(2)
    
    max_scrolls = 100
    scroll_count = 0
    
    while scroll_count < max_scrolls:
        # Check if case is currently visible in DOM
        current_text = table_container.text
        if case_number in current_text:
            print(f"✅ Found {case_number} in current view")
            time.sleep(1)  # Extra stability wait
            return True
        
        # Scroll down
        driver.execute_script("arguments[0].scrollTop += 300;", scroll_area)
        time.sleep(1)  # Wait for virtualized content to load
        scroll_count += 1
    
    print(f"❌ Could not scroll to case {case_number}")
    return False

def click_case_by_multiple_methods(driver, case_number):
    """Try multiple methods to click on a case"""
    print(f"🎯 Trying to open case: {case_number}")
    
    # FIRST: Scroll to make sure the case is visible in the virtualized grid
    if not scroll_to_case_in_grid(driver, case_number):
        print(f"❌ Case {case_number} not found in grid")
        return False
    
    # Method 1: Find by exact case number text
    try:
        elements = driver.find_elements(By.XPATH, f"//*[text()='{case_number}']")
        for element in elements:
            try:
                if element.is_displayed() and element.is_enabled():
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
                    time.sleep(2)  # Increased wait
                    
                    # Wait for element to be clickable
                    WebDriverWait(driver, 5).until(EC.element_to_be_clickable(element))
                    element.click()
                    time.sleep(5)  # Increased wait for page load
                    wait_for_page_load(driver)
                    
                    if "detail" in driver.current_url:
                        return True
            except:
                continue
    except:
        pass
    
    # Method 2: Find by partial text containing case number
    try:
        elements = driver.find_elements(By.XPATH, f"//*[contains(text(), '{case_number}')]")
        for element in elements:
            try:
                if element.is_displayed() and element.is_enabled():
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
                    time.sleep(2)  # Increased wait
                    
                    # Wait for element to be clickable
                    WebDriverWait(driver, 5).until(EC.element_to_be_clickable(element))
                    driver.execute_script("arguments[0].click();", element)
                    time.sleep(5)  # Increased wait
                    wait_for_page_load(driver)
                    
                    if "detail" in driver.current_url:
                        return True
            except:
                continue
    except:
        pass
    
    # Method 3: Try clicking any clickable element in rows containing case number
    try:
        table = wait_for_element_safely(driver, By.XPATH, XPATHS["TABLE_CONTAINER"], timeout=10)
        if not table:
            return False
            
        rows = table.find_elements(By.XPATH, ".//div[contains(@class, 'ui-grid-row')]")
        
        for row in rows:
            if case_number in row.text:
                clickable_elements = row.find_elements(By.XPATH, ".//*[@ng-click or @onclick or @href]")
                for elem in clickable_elements:
                    try:
                        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", elem)
                        time.sleep(2)
                        
                        # Wait for element to be clickable
                        WebDriverWait(driver, 5).until(EC.element_to_be_clickable(elem))
                        elem.click()
                        time.sleep(5)  # Increased wait
                        wait_for_page_load(driver)
                        
                        if "detail" in driver.current_url:
                            return True
                    except:
                        continue
    except:
        pass
    
    print(f"❌ Could not open case {case_number}")
    return False

def process_case_completely(driver, case_number):
    """COMPLETE processing: open case, save HTML, download all PDFs"""
    print(f"\n🎯 Processing case: {case_number}")
    
    # Try to open case detail page FIRST
    if not click_case_by_multiple_methods(driver, case_number):
        print(f"❌ Could not open case {case_number}")
        return 0
    
    print(f"✅ Opened case detail page for {case_number}")
    
    # Only create folder AFTER successfully opening case
    case_folder = os.path.join(CASES_DIR, case_number)
    os.makedirs(case_folder, exist_ok=True)
    
    # ALWAYS save HTML regardless of PDFs
    try:
        html_file = os.path.join(case_folder, f"{case_number}_details.html")
        with open(html_file, 'w', encoding='utf-8') as f:
            f.write(driver.page_source)
        print(f"💾 HTML saved: {html_file}")
    except Exception as e:
        print(f"❌ Failed to save HTML: {e}")
    
    # Look for camera buttons and download PDFs
    pdf_count = 0
    for row_num in range(1, 50):  # Check up to 50 rows
        xpath = f"/html/body/div[1]/div[2]/div/div[2]/section/div[5]/div/cjis-widget/article/div/div/div[2]/table/tbody/tr[{row_num}]/td[2]"
        
        try:
            cell = driver.find_element(By.XPATH, xpath)
            
            # Check if camera button exists in this cell
            camera_buttons = cell.find_elements(By.CSS_SELECTOR, "i.fa.fa-camera")
            
            if not camera_buttons:
                continue
            
            print(f"📸 Camera button found in row {row_num}")
            
            # Click camera button
            camera_btn = camera_buttons[0]
            original_window = driver.current_window_handle
            original_handles = set(driver.window_handles)
            
            try:
                # Scroll and click with better waits
                driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", camera_btn)
                time.sleep(2)  # Increased wait
                
                # Wait for button to be clickable
                WebDriverWait(driver, 5).until(EC.element_to_be_clickable(camera_btn))
                driver.execute_script("arguments[0].click();", camera_btn)
                time.sleep(5)  # Increased wait for PDF window
                
                # Check for new window
                new_handles = set(driver.window_handles) - original_handles
                
                if new_handles:
                    new_window = list(new_handles)[0]
                    driver.switch_to.window(new_window)
                    
                    # Wait for PDF page to load
                    wait_for_page_load(driver)
                    time.sleep(3)  # Extra wait for PDF content
                    
                    pdf_url = driver.current_url
                    print(f"📄 PDF URL: {pdf_url}")
                    
                    # Download PDF to case folder
                    pdf_filename = f"{case_number}_document_row{row_num}.pdf"
                    pdf_path = os.path.join(case_folder, pdf_filename)
                    
                    if download_pdf_from_url(pdf_url, pdf_path, driver):
                        pdf_count += 1
                        print(f"✅ Downloaded: {pdf_filename}")
                    else:
                        print(f"❌ Failed to download: {pdf_filename}")
                    
                    # Close PDF window
                    driver.close()
                    driver.switch_to.window(original_window)
                
                else:
                    print(f"⚠️ No new window for row {row_num}")
            
            except Exception as e:
                print(f"❌ Error with camera in row {row_num}: {e}")
                # Ensure we're back on original window
                try:
                    driver.switch_to.window(original_window)
                except:
                    pass
        
        except NoSuchElementException:
            break
        except Exception as e:
            continue
    
    print(f"📸 Downloaded {pdf_count} PDFs for case {case_number}")
    
    # Go back to main search page with better navigation
    try:
        driver.back()
        wait_for_page_load(driver)
        # Wait for table to reload and be stable
        table_element = wait_for_element_safely(driver, By.XPATH, XPATHS["TABLE_CONTAINER"], timeout=15)
        if table_element:
            time.sleep(3)  # Extra stability wait
        else:
            raise Exception("Table not found after back navigation")
    except:
        # If back doesn't work, navigate to search page
        print("🔄 Back navigation failed, re-searching...")
        driver.get("https://www.starkcjis.org/#/search")
        wait_for_page_load(driver)
        
        # Re-enter date
        date_input = wait_for_element_safely(driver, By.XPATH, XPATHS["DATE_INPUT"], clickable=True, timeout=10)
        if date_input:
            date_input.clear()
            date_input.send_keys(TARGET_DATE)
            date_input.send_keys(Keys.ENTER)
            wait_for_page_load(driver)
            time.sleep(3)  # Wait for table to populate
    
    return pdf_count

def get_all_case_numbers(driver):
    """Get all case numbers with improved scrolling"""
    print("🔍 Extracting all case numbers...")
    
    # Wait for table to be fully loaded
    table_container = wait_for_element_safely(driver, By.XPATH, XPATHS["TABLE_CONTAINER"], timeout=15)
    scroll_area = wait_for_element_safely(driver, By.XPATH, XPATHS["SCROLL_AREA"], timeout=15)
    
    if not table_container or not scroll_area:
        print("❌ Could not find table elements")
        return []
    
    time.sleep(3)  # Wait for table to populate
    
    case_numbers = set()
    scroll_count = 0
    max_scrolls = 50
    no_new_count = 0
    
    while scroll_count < max_scrolls and no_new_count < 10:
        # Get current visible text
        current_text = table_container.text
        
        # Extract case numbers
        matches = re.findall(r'(\d{4}[A-Z]{2,4}\d+)', current_text)
        
        initial_size = len(case_numbers)
        for case_num in matches:
            if case_num not in case_numbers:
                case_numbers.add(case_num)
                print(f"➕ Found case: {case_num}")
        
        if len(case_numbers) > initial_size:
            no_new_count = 0
        else:
            no_new_count += 1
        
        # Scroll down with better timing
        driver.execute_script("arguments[0].scrollTop += 500;", scroll_area)
        time.sleep(2)  # Increased wait for scroll
        scroll_count += 1
    
    print(f"📋 Total cases found: {len(case_numbers)}")
    return list(case_numbers)

def main():
    """Main execution with complete processing"""
    print("🚀 FINAL FIXED Scraper - Downloads PDFs to Case Folders")
    print("=" * 70)
    
    driver = None
    try:
        driver = create_driver()
        
        # Login and search
        if not login_and_search(driver):
            raise Exception("Login/search failed")
        
        # Get all case numbers
        case_numbers = get_all_case_numbers(driver)
        
        if not case_numbers:
            raise Exception("No cases found")
        
        # Filter out already completed cases (resume functionality)
        remaining_cases = filter_remaining_cases(case_numbers)
        
        if not remaining_cases:
            print("🎉 All cases already completed!")
            return
        
        print(f"\n🎯 Processing {len(remaining_cases)} cases...")
        
        total_pdfs = 0
        successful_cases = 0
        
        # Process each remaining case completely
        for i, case_number in enumerate(remaining_cases, 1):
            print(f"\n{'='*50}")
            print(f"[{i}/{len(remaining_cases)}] Processing case {case_number}...")
            
            try:
                pdf_count = process_case_completely(driver, case_number)
                total_pdfs += pdf_count
                successful_cases += 1
                
                print(f"✅ Case {case_number}: {pdf_count} PDFs downloaded")
                
            except Exception as e:
                print(f"❌ Error with case {case_number}: {e}")
                continue
        
        print(f"\n🎉 FINAL RESULTS:")
        print(f"📋 Total cases found: {len(case_numbers)}")
        print(f"🔄 Cases processed this run: {successful_cases}")
        print(f"✅ Total completed cases: {len(case_numbers) - len(remaining_cases) + successful_cases}")
        print(f"📄 Total PDFs downloaded this run: {total_pdfs}")
        print(f"📁 Data saved in: {CASES_DIR}")
        
        # Create summary file
        summary_file = os.path.join(CASES_DIR, "SUMMARY.txt")
        with open(summary_file, 'w') as f:
            f.write(f"Scraping Results Summary\n")
            f.write(f"Date: {datetime.now()}\n")
            f.write(f"Search Date: {TARGET_DATE}\n")
            f.write(f"Cases Found: {len(case_numbers)}\n")
            f.write(f"Cases Processed: {successful_cases}\n")
            f.write(f"Total PDFs Downloaded: {total_pdfs}\n")
            f.write(f"\nCase Numbers:\n")
            for case_num in sorted(case_numbers):
                f.write(f"- {case_num}\n")
        
        print(f"📄 Summary saved: {summary_file}")
        
    except Exception as e:
        print(f"❌ Fatal error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        if driver:
            print("🔄 Keeping browser open for 5 seconds...")
            time.sleep(5)
            driver.quit()

if __name__ == "__main__":
    main()
