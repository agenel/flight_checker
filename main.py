import json
import time
import logging
import schedule
import os
import sys
from dotenv import load_dotenv
load_dotenv()
from datetime import datetime
from threading import Thread

# Import existing logic
from flight_verifier import FlightVerifier
from notifier import send_notification

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("flight_checker.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

CONFIG_PATH = "config.json"
HISTORY_FILE = "flights.json"

def load_config():
    if not os.path.exists(CONFIG_PATH):
        return {}
    with open(CONFIG_PATH, 'r') as f:
        return json.load(f)

def run_flight_check():
    logger.info("Running Flight Check...")
    # Load Config
    config = load_config()
    api_creds = config.get("api_creds", {})
    
    # Prioritize Environment Variables (for GitHub Actions)
    client_id = os.environ.get("AMADEUS_CLIENT_ID") or api_creds.get("client_id")
    client_secret = os.environ.get("AMADEUS_CLIENT_SECRET") or api_creds.get("client_secret")
    
    if not client_id or not client_secret:
        logger.error("Missing API Credentials in config.json or Environment Variables.")
        return

    try:
        verifier = FlightVerifier(client_id, client_secret)
        params = config.get("search_params", {})
        check_conf = config.get("check_config", {})
        
        # Extract search parameters
        origin = params.get("origin", "AMS")
        # Handle multiple destinations (comma separated string or list)
        raw_dest = params.get("destination", "IST")
        if isinstance(raw_dest, str):
            destinations = [d.strip() for d in raw_dest.split(",") if d.strip()]
        else:
            destinations = raw_dest if isinstance(raw_dest, list) else [str(raw_dest)]

        threshold = params.get("max_price_threshold", 200)
        direct = params.get("direct_flight", True)
        months = check_conf.get("months_to_check", 4)
        
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        total_found = 0

        for destination in destinations:
            logger.info(f"Checking route: {origin} -> {destination}")
            
            # Generator: Process offers one by one!
            flight_generator = verifier.find_cheapest_flights(
                origin=origin, 
                destination=destination, 
                max_price=threshold,
                non_stop=direct,
                months=months
            )
            
            for offer in flight_generator:
                total_found += 1
                offer['found_at'] = timestamp
                
                # Load current history (Reload every time to be safe/atomic-ish)
                history = []
                if os.path.exists(HISTORY_FILE):
                    try:
                        with open(HISTORY_FILE, 'r') as f:
                            history = json.load(f)
                    except:
                        history = []

                # Deduplication (Enhanced for multi-dest)
                exists = any(
                    h.get('origin') == offer['origin'] and
                    h.get('destination') == offer['destination'] and
                    h['departure_date'] == offer['departure_date'] and 
                    h['airline'] == offer['airline'] and 
                    h['price'] == offer['price'] 
                    for h in history
                )
                
                if not exists:
                    history.append(offer)
                    msg = f"Found: {origin}->{destination} on {offer['departure_date']} for €{offer['price']} ({offer['airline']})"
                    # logger.info(msg) 
                    send_notification("Cheap Flight Found!", msg)
                    
                    # Save immediately
                    with open(HISTORY_FILE, 'w') as f:
                        json.dump(history, f, indent=4)
        
        if total_found == 0:
            logger.info("No flights found below threshold this run.")
            
    except Exception as e:
        logger.error(f"Flight Check Failed: {e}")

def main():
    logger.info("Flight Checker Service Started")
    
    # Check for Single Run Mode (for GitHub Actions / Cron)
    if "--once" in sys.argv:
        logger.info("Single run mode detected.")
        run_flight_check()
        sys.exit(0)

    # Background Service Mode
    logger.info("Background Mode Enabled. Scheduling checks...")
    
    # Run immediately on startup
    run_flight_check()
    
    # Schedule
    check_conf = load_config().get("check_config", {})
    interval = check_conf.get("run_interval_hours", 6)
    
    schedule.every(interval).hours.do(run_flight_check)
    logger.info(f"Job scheduled every {interval} hours. Press Ctrl+C to exit.")
    
    try:
        while True:
            schedule.run_pending()
            time.sleep(60)
    except KeyboardInterrupt:
        logger.info("Stopping service...")

if __name__ == "__main__":
    main()
