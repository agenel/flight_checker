#!/bin/bash

# Navigate to script directory
cd "$(dirname "$0")"

# Activate Virtual Environment
source venv/bin/activate

# Check if background service is running
if pgrep -f "python main.py" > /dev/null; then
    echo "✅ Background service is already running."
else
    echo "🚀 Starting background service..."
    nohup python main.py > flight_checker.log 2>&1 &
    echo "✅ Background service started (PID $!). Logs: flight_checker.log"
fi

# Start Dashboard
echo "📊 Opening Dashboard..."
streamlit run app.py
