#!/usr/bin/env python3
"""
Pipeline Configuration
======================

Configuration settings for the Cuyahoga County Master Pipeline
"""

import os

# API Configuration - Multiple keys for failover
GEMINI_API_KEYS = ["AIzaSyD6Y5PnslnNp_yqWN46ddo-6NTl6QzeMio",
                                    "AIzaSyA7N2obG9KjjKAXjiim52tcAL_bn0yZIiA",
                                    "AIzaSyANR4kz39hJfEnxtksSEJYCdQXFXV4BBIc",
                                    "AIzaSyD_MaqZ-GaufdihgFu5_BB0XBb1uQC-470",
                                    "AIzaSyD-tPFp0VP0MulTg_op6KePLKpnuGrsRJo"]

# Deprecated - use GEMINI_API_KEYS instead
GEMINI_API_KEY = GEMINI_API_KEYS[0] if GEMINI_API_KEYS else ""

# Proxy Configuration
PROXY_SERVER = "us-pr.oxylabs.io:10001"  # Replace with your proxy or set to None

# Directory Configuration
BASE_DIR = os.getcwd()
ZIP_FILES_DIR = os.path.join(BASE_DIR, "ZIP_FILES1")
EXTRACTED_DATA_DIR = os.path.join(BASE_DIR, "EXTRACTED_DATA1")
PIPELINE_DATA_DIR = os.path.join(BASE_DIR, "PIPELINE_DATA1")
UNIFIED_OUTPUT_DIR = os.path.join(BASE_DIR, "UNIFIED_CASE_OUTPUT1")

# URL Configuration
TARGET_URL = "https://cpdocket.cp.cuyahogacounty.gov/SubmittedEfilingComplaints.aspx"

# Timing Configuration
MONITORING_INTERVAL_MINUTES = 30  # How often to check for new cases
DOWNLOAD_TIMEOUT_SECONDS = 300    # Timeout per download
EXTRACTION_TIMEOUT_SECONDS = 300  # Timeout per extraction
PARSING_TIMEOUT_SECONDS = 60      # Timeout per AI parsing request

# Retry Configuration
MAX_RETRIES_DOWNLOAD = 3
MAX_RETRIES_EXTRACTION = 2
MAX_RETRIES_PARSING = 3
MAX_RETRIES_BROWSER = 3          # Browser navigation retries
MAX_RETRIES_API_ROTATION = 2     # Retries per API key before switching

# Browser Configuration
HEADLESS_MODE = False              # Run browser in headless mode
PAGE_LOAD_TIMEOUT = 60           # Browser page load timeout
BROWSER_RETRY_DELAY = 5          # Delay between browser retries (seconds)

# 7-Zip Configuration
SEVENZIP_PATHS = [
    r"C:\Program Files\7-Zip\7z.exe",
    r"C:\Program Files (x86)\7-Zip\7z.exe",
    "7z.exe"  # If in PATH
]

# Logging Configuration
LOG_LEVEL = "INFO"
LOG_FILE = "cuyahoga_master_pipeline.log"
LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"

# File Management
CLEANUP_OLD_FILES_DAYS = 30       # Clean up files older than this
MAX_DUPLICATE_FILES = 3           # Maximum duplicate files to keep

# AI Parser Configuration
MAX_CONTENT_LENGTH = 30000        # Maximum content length for AI processing
AI_REQUEST_DELAY = 2              # Delay between AI requests (seconds)
API_FAILOVER_DELAY = 5            # Delay before switching to next API key
API_RATE_LIMIT_RETRY_DELAY = 10   # Delay when rate limited

# OCR Configuration for fallback text extraction
ENABLE_OCR_FALLBACK = True        # Enable OCR when text extraction fails
TESSERACT_PATHS = [               # Tesseract executable paths
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Users\{user}\AppData\Local\Tesseract-OCR\tesseract.exe",
    "tesseract.exe"  # If in PATH
]

# Folders to ignore during processing
IGNORE_FOLDERS = ["automation_files", "automation_files_Backup", "temp"]

# Pipeline Stage Names
STAGE_DISCOVERED = "discovered"
STAGE_DOWNLOADING = "downloading"
STAGE_DOWNLOADED = "downloaded"
STAGE_EXTRACTING = "extracting"
STAGE_EXTRACTED = "extracted"
STAGE_PARSING = "parsing"
STAGE_PARSED = "parsed"
STAGE_COMPLETED = "completed"
STAGE_FAILED = "failed"

# File Patterns
PDF_EXTENSIONS = ['.pdf']
ZIP_EXTENSIONS = ['.zip']
DOCUMENT_PATTERNS = ['*_Documents*.zip']

# Error Handling
MAX_CONSECUTIVE_ERRORS = 5        # Stop pipeline after this many consecutive errors
ERROR_RETRY_DELAY = 60           # Wait time before retrying after error (seconds)

# Performance Settings
BATCH_SIZE_DOWNLOAD = 5          # Number of files to download in parallel
BATCH_SIZE_EXTRACTION = 3        # Number of files to extract in parallel
BATCH_SIZE_PARSING = 1           # Number of files to parse simultaneously (AI rate limiting)

# Validation Settings
MIN_PDF_SIZE_BYTES = 1024        # Minimum PDF file size to consider valid
MIN_TEXT_LENGTH = 50             # Minimum extracted text length to consider valid

# Output Settings
SAVE_DEBUG_HTML = True           # Save HTML dumps for debugging
SAVE_EXTRACTION_LOGS = True      # Save detailed extraction logs
SAVE_INTERMEDIATE_DATA = True    # Save intermediate processing data

# Case Classification
CASE_TYPES = [
    "FORECLOSURE",
    "DEBT_COLLECTION", 
    "QUIET_TITLE",
    "PERSONAL_INJURY",
    "GARNISHMENT",
    "JUDGMENT_LIEN",
    "OTHER"
]

# Document Types
DOCUMENT_TYPES = [
    "FORECLOSURE_COMPLAINT",
    "GARNISHMENT_PACKET",
    "JUDGMENT_LIEN_FILING",
    "DEBT_COLLECTION_SUIT",
    "MOTION",
    "PETITION",
    "OTHER"
]

# Status Validation
VALID_SUBMISSION_STATUSES = [
    "Received",
    "Processed", 
    "Pending",
    "Filed",
    "Rejected"
]
