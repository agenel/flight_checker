import streamlit as st
import json
import os
import pandas as pd
from datetime import datetime
import subprocess
import signal
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Page Config
st.set_page_config(
    page_title="Flight Checker Dashboard",
    page_icon="✈️",
    layout="wide"
)

CONFIG_PATH = "config.json"
HISTORY_FILE = "flights.json"

def load_config():
    if not os.path.exists(CONFIG_PATH):
        return {}
    with open(CONFIG_PATH, 'r') as f:
        return json.load(f)

def save_config(data):
    with open(CONFIG_PATH, 'w') as f:
        json.dump(data, f, indent=4)

def load_history():
    if not os.path.exists(HISTORY_FILE):
        return []
    with open(HISTORY_FILE, 'r') as f:
        try:
            return json.load(f)
        except:
            return []

# Sidebar - Status & Configuration
st.sidebar.title("Flight Checker")

# Compact Status in Sidebar
def is_service_running():
    try:
        result = subprocess.run(["pgrep", "-f", "main.py"], capture_output=True)
        return result.returncode == 0
    except:
        return False

running = is_service_running()
st.sidebar.divider()
st.sidebar.subheader("Status")
if running:
    st.sidebar.success("● Service Running")
    if st.sidebar.button("Stop Service"):
        subprocess.run(["pkill", "-f", "main.py"])
        st.rerun()
else:
    st.sidebar.error("● Service Stopped")
    if st.sidebar.button("Start Service"):
        cmd = "nohup python main.py > flight_checker.log 2>&1 &"
        subprocess.Popen(cmd, shell=True, executable="/bin/zsh")
        st.rerun()

st.sidebar.divider()

# Configuration Form (Existing)
config = load_config()
api_creds = config.get("api_creds", {})
search_params = config.get("search_params", {})
check_config = config.get("check_config", {})

with st.sidebar.expander("⚙️ Configuration", expanded=False):
    with st.form("config_form"):
        st.caption("API Credentials")
        
        # Determine current values (Env > Config > Empty)
        env_client_id = os.environ.get("AMADEUS_CLIENT_ID", "")
        env_client_secret = os.environ.get("AMADEUS_CLIENT_SECRET", "")
        
        current_client_id = env_client_id or api_creds.get("client_id", "")
        current_client_secret = env_client_secret or api_creds.get("client_secret", "")
        
        client_id = st.text_input("Client ID", value=current_client_id)
        client_secret = st.text_input("Client Secret", value=current_client_secret, type="password")
        
        if env_client_id and client_id == env_client_id:
            st.info("Loaded from .env file")
        
        st.caption("Search Params")
        origin = st.text_input("Origin", value=search_params.get("origin", "AMS"))
        # Update label to indicate multiple support
        dest_value = search_params.get("destination", "IST")
        if isinstance(dest_value, list):
            dest_value = ", ".join(dest_value)
            
        destination = st.text_input("Destinations (comma separated)", value=dest_value)
        threshold = st.number_input("Max Price (€)", value=search_params.get("max_price_threshold", 200))
        direct = st.checkbox("Direct Only", value=search_params.get("direct_flight", True))
        
        st.caption("Schedule")
        interval = st.number_input("Interval (Hrs)", min_value=1, value=check_config.get("run_interval_hours", 1))
        months = st.number_input("Months", min_value=1, max_value=12, value=check_config.get("months_to_check", 4))
        
        if st.form_submit_button("Save"):
            # Clean up destination string to list if needed
            cleaned_dest = [d.strip() for d in destination.split(",") if d.strip()]
            if len(cleaned_dest) == 1:
                cleaned_dest = cleaned_dest[0] # Save as string if single to be nice
            
            # Smart Save: If values match .env, don't save to config.json (keep it clean)
            save_id = client_id
            save_secret = client_secret
            
            if env_client_id and client_id == env_client_id:
                save_id = "" # Clear from config, use env
            if env_client_secret and client_secret == env_client_secret:
                save_secret = "" # Clear from config, use env
            
            new_config = {
                "api_creds": {"client_id": save_id, "client_secret": save_secret},
                "search_params": {
                    "origin": origin,
                    "destination": cleaned_dest,
                    "currency": "EUR",
                    "travel_class": "ECONOMY",
                    "direct_flight": direct,
                    "max_price_threshold": threshold
                },
                "check_config": {
                    "months_to_check": months,
                    "days_interval": 3,
                    "run_interval_hours": interval
                }
            }
            save_config(new_config)
            st.sidebar.success("Saved!")
            st.rerun()

# Main Area - Hero Calendar
st.title("📅 Price Calendar")

history = load_history()

if history:
    # Convert to DataFrame
    df = pd.DataFrame(history)
    
    # Backfill missing Origin/Dest for legacy data
    default_origin = search_params.get("origin", "AMS")
    # If destination is a list in config, we can't easily guess for old data, 
    # but old data was likely single dest "IST".
    default_dest_conf = search_params.get("destination", "IST")
    default_dest = default_dest_conf if isinstance(default_dest_conf, str) else default_dest_conf[0]
    
    if 'origin' not in df.columns:
        df['origin'] = default_origin
    else:
        df['origin'] = df['origin'].fillna(default_origin)
        
    if 'destination' not in df.columns:
        df['destination'] = default_dest
    else:
        df['destination'] = df['destination'].fillna(default_dest)

    # Create Route Column
    df['Route'] = df['origin'] + " ➝ " + df['destination']
    
    # Sidebar Filter
    unique_routes = df['Route'].unique()
    selected_routes = st.sidebar.multiselect("Filter Routes", unique_routes, default=unique_routes)
    
    if selected_routes:
        df = df[df['Route'].isin(selected_routes)]
    
    df['date_obj'] = pd.to_datetime(df['departure_date'])
    df['Day'] = df['date_obj'].dt.day
    df['Month'] = df['date_obj'].dt.strftime('%B') # Full Month Name
    df['MonthCode'] = df['date_obj'].dt.month
    df['Weekday'] = df['date_obj'].dt.strftime('%a') # Mon, Tue
    # Calculate week of month for the grid
    df['WeekOfMonth'] = df['date_obj'].apply(lambda d: (d.day - 1) // 7 + 1)
    
    # Custom Grid View (Faceted by Month)
    # We want a calendar grid: X=Weekday, Y=WeekOfMonth, Facet=Month
    
    import altair as alt
    
    # Define a color scale with hard thresholds if needed, or continuous
    # User asked for "color code based on price range"
    
    base = alt.Chart(df).encode(
        x=alt.X('weekday(date_obj):O', title=None),
        y=alt.Y('weekyear(date_obj):O', title=None, axis=None), # Using weekyear to separate weeks vertically
        # Better approach for calendar heatmap
    )
    
    # Let's use a standard "Calendar Heatmap" approach
    # X = Week, Y = Day of Week? Or conventional Month view blocks?
    # Conventional Month View: 
    # Facet columns: Month
    # X: Day of Week
    # Y: Week Number (relative to month? hard in Altair without transform)
    
    # Simpler: Daily Timeline
    chart = alt.Chart(df).mark_rect().encode(
        x=alt.X('date(date_obj):O', title='Day'),
        y=alt.Y('month(date_obj):O', title='Month'),
        color=alt.Color('price:Q', scale=alt.Scale(scheme='redyellowgreen', reverse=True), title='Price (€)'),
        tooltip=['departure_date', 'price', 'airline', 'Route']
    ).properties(
        width='container', 
        height=400,
        title="Flight Prices by Date"
    ).configure_axis(
        labelFontSize=12,
        titleFontSize=14
    )
    
    # Fix for future Streamlit versions (Log warning prevention)
    try:
        st.altair_chart(chart, width="stretch") # New API
    except:
        st.altair_chart(chart, use_container_width=True) # Fallback
    
    # Also show stats
    best_price = df['price'].min()
    avg_price = df['price'].mean()
    
    m1, m2, m3 = st.columns(3)
    m1.metric("Lowest Price", f"€{best_price:.2f}")
    m2.metric("Average Price", f"€{avg_price:.2f}")
    m3.metric("Flights Found", len(df))

else:
    st.info("Waiting for data... Ensure the service is running!")

# Flights Table
st.subheader("Cheap Flights Found")
# history = load_history() # Already loaded above

if history:
    # Convert to DataFrame for better display
    df = pd.DataFrame(history)
    
    # helper to format time
    def format_time(iso_str):
        try:
            return datetime.fromisoformat(iso_str).strftime("%H:%M")
        except:
            return ""

    # Ensure columns exist (backward compatibility)
    if 'departure_at' not in df.columns: df['departure_at'] = ""
    if 'arrival_at' not in df.columns: df['arrival_at'] = ""
    if 'duration' not in df.columns: df['duration'] = ""
    if 'flight_number' not in df.columns: df['flight_number'] = ""

    # Create Display Columns
    df['Time'] = df['departure_at'].apply(format_time)
    df['Arrive'] = df['arrival_at'].apply(format_time)
    
    # Generate Booking Link (Skyscanner)
    # URL: https://www.skyscanner.net/transport/flights/{origin}/{dest}/{yymmdd}
    def get_link(row):
        try:
            date_obj = datetime.strptime(row['departure_date'], "%Y-%m-%d")
            yymmdd = date_obj.strftime("%y%m%d")
            # Use row's origin/dest if available, else config defaults
            origin = row.get('origin') if pd.notna(row.get('origin')) else search_params.get("origin", "AMS")
            dest = row.get('destination') if pd.notna(row.get('destination')) else search_params.get("destination", "IST")
            
            # Handle list in config if fallback happened (edge case)
            if isinstance(dest, list): dest = dest[0]
            
            return f"https://www.skyscanner.net/transport/flights/{origin}/{dest}/{yymmdd}"
        except:
            return ""
            
    df['Book'] = df.apply(get_link, axis=1)

    # Reorder columns
    display_cols = ['departure_date', 'Route', 'Time', 'Arrive', 'duration', 'airline', 'flight_number', 'price', 'Book', 'found_at']
    # Filter only available
    display_cols = [c for c in display_cols if c in df.columns]
    
    df_display = df[display_cols].copy()
    
    # Sort by price (cheapest first)
    if not df_display.empty:
        df_display = df_display.sort_values(by="price")
    
    st.dataframe(
        df_display,
        column_config={
            "price": st.column_config.NumberColumn("Price (€)", format="%.2f €"),
            "departure_date": "Date",
            "Route": "Route",
            "Time": "Dep",
            "Arrive": "Arr",
            "duration": "Duration",
            "airline": "Airline",
            "flight_number": "Flight #",
            "Book": st.column_config.LinkColumn("Action", display_text="Book ✈️"),
            "found_at": "Found At"
        },
        use_container_width=True,
        hide_index=True
    )
else:
    st.info("No flights found yet. Wait for the background service to run or update your threshold.")

# Logs Viewer
with st.expander("View Logs"):
    if os.path.exists("flight_checker.log"):
        with open("flight_checker.log", "r") as f:
            lines = f.readlines()
            for line in lines[-20:]: # Show last 20 lines
                st.text(line.strip())
    else:
        st.warning("No log file found.")
