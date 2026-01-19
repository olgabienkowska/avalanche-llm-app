"""
Local development runner for the avalanche app.
This script runs the app with an in-memory cache fallback when Redis is not available.
"""
import os
import sys

# Set environment variables for local development
os.environ['FLASK_ENV'] = 'development'

# Try to import and run the app
try:
    from avalanche_app import app
    
    print("=" * 60)
    print("🏔️  AVALANCHE RISK ANALYSIS APP - LOCAL DEV MODE")
    print("=" * 60)
    print()
    print("Starting Flask development server...")
    print("Access the app at: http://localhost:5000")
    print()
    print("Note: First request may take a few minutes while data loads")
    print("      from the LAWIS API. Subsequent requests will be fast!")
    print()
    print("Press CTRL+C to stop the server")
    print("=" * 60)
    print()
    
    # Run the app (use_reloader=False to prevent cache from being cleared on code changes)
    app.run(host='0.0.0.0', port=5000, debug=True, use_reloader=False)
    
except Exception as e:
    print(f"Error starting app: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)
