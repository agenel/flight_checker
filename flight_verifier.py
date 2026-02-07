import logging
from amadeus import Client, ResponseError
from datetime import datetime, timedelta
import time

logger = logging.getLogger(__name__)

class FlightVerifier:
    def __init__(self, api_key, api_secret):
        try:
            self.amadeus = Client(
                client_id=api_key,
                client_secret=api_secret,
                log_level='warn' # Reduce verbosity
            )
            logger.info("Amadeus Client initialized.")
        except Exception as e:
            logger.error(f"Failed to initialize Amadeus Client: {e}")
            raise

    def find_cheapest_flights(self, origin, destination, max_price=None, non_stop=True, months=4):
        """
        Since 'Flight Inspiration' endpoints return 500 in Test env,
        we manually search specific dates (Fridays and Sundays) for the next 'months' months.
        """
        logger.info(f"Searching cheapest flights from {origin} to {destination} (Sampling Fridays/Sundays)...")
        
        valid_offers = []
        today = datetime.now()
        
        # Calculate dates to check (Fridays and Sundays for next X months)
        dates_to_check = []
        current_date = today
        end_date = today + timedelta(days=30 * months)
        
        while current_date <= end_date:
            # Monday=0, Sunday=6, Friday=4
            if current_date.weekday() in [4, 6]: # Friday or Sunday
                dates_to_check.append(current_date.strftime('%Y-%m-%d'))
            current_date += timedelta(days=1)
            
        logger.info(f"Checking {len(dates_to_check)} dates...")

        for date_str in dates_to_check:
            try:
                response = self.amadeus.shopping.flight_offers_search.get(
                    originLocationCode=origin,
                    destinationLocationCode=destination,
                    departureDate=date_str,
                    adults=1,
                    nonStop='true' if non_stop else 'false',
                    max=1
                )
                
                if response.data:
                    offer_data = response.data[0]
                    price_total = float(offer_data['price']['total'])
                    
                    if max_price and price_total > max_price:
                        pass # Skip logic moved here to avoid indenting everything
                    else:
                        # Extract Details
                        itineraries = offer_data.get('itineraries', [])
                        if not itineraries:
                            continue
                            
                        first_segment = itineraries[0]['segments'][0]
                        last_segment = itineraries[0]['segments'][-1]
                        
                        dep_at = first_segment['departure']['at'] # 2024-10-25T10:00:00
                        arr_at = last_segment['arrival']['at']
                        duration = itineraries[0]['duration'] # PT3H30M
                        carrier = first_segment['carrierCode']
                        flight_num = first_segment['number']
                        
                        offer = {
                            'origin': origin,
                            'destination': destination,
                            'departure_date': date_str,
                            'price': price_total,
                            'airline': carrier,
                            'flight_number': f"{carrier}{flight_num}",
                            'departure_at': dep_at,
                            'arrival_at': arr_at,
                            'duration': duration.replace("PT", "").lower()
                        }
                        logger.info(f"Found: {date_str} - {price_total} EUR ({carrier}{flight_num})")
                        yield offer # Yield immediately for real-time saving
                
                # Sleep to avoid hitting rate limits too hard (Increased base delay)
                time.sleep(3.0) 
                
            except ResponseError as error:
                # Handle Rate Limiting (429) specifically
                if error.response.status_code == 429:
                    logger.warning(f"Rate Limit Hit (429) checking {date_str}. Cooldown for 2 minutes...")
                    time.sleep(120) # 2 minutes cooldown
                else:
                    logger.warning(f"Error checking {date_str}: {error}")
                    # Still sleep a bit on error to be safe
                    time.sleep(5.0)
                continue
            except Exception as e:
                logger.error(f"Unexpected error checking {date_str}: {e}")
                continue

    def check_specific_date(self, origin, destination, date):
        """
        Checks Flight Offers for a specific date to get exact live pricing.
        Consumes more quota. Use sparingly.
        """
        try:
            response = self.amadeus.shopping.flight_offers_search.get(
                originLocationCode=origin,
                destinationLocationCode=destination,
                departureDate=date,
                adults=1,
                nonStop='true', # if we want direct only
                max=1
            )
            if response.data:
                # Basic parsing of the first offer
                offer = response.data[0]
                price = float(offer['price']['total'])
                return price
            return None
        except ResponseError as error:
            logger.error(f"Amadeus API Error: {error}")
            return None
