import subprocess
import logging

logger = logging.getLogger(__name__)

def send_notification(title, message, sound="default"):
    """
    Sends a macOS desktop notification using osascript.
    """
    try:
        script = f'display notification "{message}" with title "{title}" sound name "{sound}"'
        subprocess.run(["osascript", "-e", script], check=True)
        logger.info(f"Notification sent: {title} - {message}")
    except subprocess.CalledProcessError as e:
        logger.error(f"Failed to send notification: {e}")
    except Exception as e:
        logger.error(f"Unexpected error sending notification: {e}")

if __name__ == "__main__":
    # Test notification
    logging.basicConfig(level=logging.INFO)
    send_notification("Flight Checker", "Test notification for flight checker.")
