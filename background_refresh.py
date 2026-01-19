import time
import threading
import schedule
import os
from datetime import datetime
from lawis_api import process_incident_data, extract_unique_locations

# Use local in-memory cache
from avalanche_cache_local import avalanche_cache

class BackgroundDataRefresher:
    """Background service to keep avalanche data cache warm"""
    
    def __init__(self, refresh_interval_hours=12):
        self.refresh_interval_hours = refresh_interval_hours
        self.is_running = False
        self.thread = None
        self.last_refresh = None
        self.last_refresh_duration = None
        self.refresh_errors = 0
        self.max_errors = 3
        
    def refresh_data(self):
        """Refresh avalanche data and cache it"""
        try:
            start_time = time.time()
            
            # Fetch fresh incident data
            df = process_incident_data()
            
            # Extract and cache locations data
            locations_df = extract_unique_locations()
            
            elapsed_time = time.time() - start_time
            self.last_refresh = datetime.now()
            self.last_refresh_duration = elapsed_time
            
            self.refresh_errors = 0
            
            print(f"✅ Background refresh completed in {elapsed_time:.2f}s")
            if df is not None:
                print(f"📊 Cached {len(df)} incidents")
            if locations_df is not None:
                print(f"📍 Cached {len(locations_df)} locations")
            
        except Exception as e:
            self.refresh_errors += 1
            print(f"[{datetime.now()}] Background refresh failed: {e}")
            
            if self.refresh_errors >= self.max_errors:
                old_interval = self.refresh_interval_hours
                self.refresh_interval_hours = min(24, self.refresh_interval_hours * 2)
                print(f"⚠️ Too many errors, extending refresh interval: {old_interval}h -> {self.refresh_interval_hours}h")
                
                schedule.clear()
                schedule.every(self.refresh_interval_hours).hours.do(self.refresh_data)
    
    def start(self):
        """Start the background refresh service"""
        if self.is_running:
            return
        
        self.is_running = True
        
        # Schedule refresh every X hours
        schedule.every(self.refresh_interval_hours).hours.do(self.refresh_data)
        
        # Start the scheduler in a separate thread
        self.thread = threading.Thread(target=self._run_scheduler, daemon=True)
        self.thread.start()
        
        # Do initial refresh in the background (non-blocking)
        # This allows Flask to start immediately
        initial_refresh_thread = threading.Thread(target=self.refresh_data, daemon=True)
        initial_refresh_thread.start()
        
        print(f"🚀 Background refresh service started (interval: {self.refresh_interval_hours}h)")
    
    def stop(self):
        """Stop the background refresh service"""
        self.is_running = False
        schedule.clear()
        print("Background refresh service stopped")
    
    def _run_scheduler(self):
        """Run the scheduler loop"""
        while self.is_running:
            schedule.run_pending()
            time.sleep(60)  # Check every minute
    
    def get_status(self):
        """Get the status of the background refresh service"""
        # Check cache status
        cached_data = avalanche_cache.get('processed_avalanche_data')
        locations_data = avalanche_cache.get('locations_data')
        cache_status = "Available" if cached_data is not None and locations_data is not None else "Not available"
        cache_size = len(cached_data) if cached_data is not None else 0
        
        # Calculate cache health
        cache_health = "Healthy"
        if self.refresh_errors > 0:
            cache_health = f"Warning ({self.refresh_errors} recent errors)"
        elif self.last_refresh_duration and self.last_refresh_duration > 300:  # Over 5 minutes
            cache_health = "Warning (slow refresh)"
        
        return {
            "is_running": self.is_running,
            "refresh_interval_hours": self.refresh_interval_hours,
            "last_refresh": self.last_refresh.isoformat() if self.last_refresh else None,
            "last_refresh_duration": self.last_refresh_duration,
            "next_refresh": self._get_next_refresh_time(),
            "cache_status": cache_status,
            "cache_health": cache_health,
            "cached_incidents": cache_size,
            "consecutive_errors": self.refresh_errors
        }
    
    def _get_next_refresh_time(self):
        """Get the next scheduled refresh time"""
        if not self.is_running or not self.last_refresh:
            return None
        
        next_refresh = self.last_refresh.replace(
            hour=self.last_refresh.hour + self.refresh_interval_hours
        )
        return next_refresh.isoformat()

# Global background refresher instance
background_refresher = BackgroundDataRefresher(refresh_interval_hours=12)

def start_background_refresh():
    """Start the background refresh service"""
    background_refresher.start()

def stop_background_refresh():
    """Stop the background refresh service"""
    background_refresher.stop()

def get_refresh_status():
    """Get the status of the background refresh service"""
    return background_refresher.get_status()

# For standalone testing
if __name__ == "__main__":
    print("Starting background refresh service...")
    start_background_refresh()
    
    try:
        # Keep the main thread alive
        while True:
            time.sleep(60)
    except KeyboardInterrupt:
        print("\nStopping background refresh service...")
        stop_background_refresh() 