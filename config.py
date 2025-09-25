# Combined Counties Configuration
# ================================

# Master Controller Settings
SCHEDULED_TIMES = ["08:00", "18:00"]  # 8 AM and 6 PM daily
CHECK_INTERVAL_MINUTES = 1  # How often to check for scheduled runs

# County Pipeline Timeouts (in seconds)
CUYAHOGA_TIMEOUT = 1800  # 30 minutes
STARK_TIMEOUT = 3600     # 60 minutes  
SUMMIT_TIMEOUT = 2400    # 40 minutes

# Results Configuration
RESULTS_RETENTION_DAYS = 30  # Keep results for 30 days
MAX_DAILY_RUNS = 3          # Maximum runs per day

# Logging Configuration
LOG_LEVEL = "INFO"
LOG_RETENTION_DAYS = 7

# Error Handling
MAX_RETRIES_PER_COUNTY = 1
CONTINUE_ON_COUNTY_FAILURE = True

# API Keys (will be read from environment or county configs)
USE_COUNTY_API_KEYS = True

# Notification Settings (future enhancement)
ENABLE_EMAIL_NOTIFICATIONS = False
EMAIL_ON_SUCCESS = False
EMAIL_ON_FAILURE = True
