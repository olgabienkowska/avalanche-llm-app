# Avalanche Risk Analysis App

AI-powered avalanche risk assessment tool that analyzes historical avalanche data and provides location-specific risk insights using Google's Gemini AI.

![Avalanche Risk Assessment](https://img.shields.io/badge/Status-Active-success)
![Python](https://img.shields.io/badge/Python-3.11-blue)
![Flask](https://img.shields.io/badge/Flask-3.0-green)

## Overview

This application fetches historical avalanche incident data from the [LAWIS API](https://lawis.at) (Austrian/European avalanche warning service) and uses Google's Gemini AI to provide:

- **Location-specific risk assessments** for mountain regions and ski areas
- **Historical incident analysis** with detailed conditions (elevation, aspect, slope angle)
- **AI-generated safety recommendations** based on current conditions
- **Pattern recognition** of avalanche types, triggers, and seasonal trends

## Features

- 🏔️ **2,000+ avalanche incidents** from the last 2 years across European Alps
- 🤖 **AI-powered risk analysis** using Google Gemini 2.5 Flash
- 📍 **Location search** with autocomplete for regions and specific locations
- 📊 **Detailed incident data** including casualties, avalanche type, and conditions
- ⚡ **Fast response times** with intelligent caching
- 🔄 **Auto-refresh** data every 12 hours in the background

## Prerequisites

- **Python 3.11+**
- **Google AI API Key** - Get one at [Google AI Studio](https://makersuite.google.com/app/apikey)

## Installation

1. **Clone the repository**
   ```bash
   git clone <your-repo-url>
   cd avalanche-risk-analysis
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Set up environment variables**
   
   Create a `.env` file or set the environment variable:
   ```bash
   # Windows PowerShell
   $env:GENAI_API_KEY="your_google_ai_api_key_here"
   
   # Linux/Mac
   export GENAI_API_KEY="your_google_ai_api_key_here"
   ```

## Running the Application

Simply run:

```bash
python run_local.py
```

Then open your browser to: **http://localhost:5000**

### First Run

On the first run, the app will load historical avalanche data from the LAWIS API:
- ⏳ **Initial load time:** 3-5 minutes
- 📊 **Data fetched:** ~2 years of incidents from Austria, Switzerland, Italy, and surrounding regions
- 💾 **Cached in memory** for instant subsequent requests
- 🔄 **Auto-refreshes** every 12 hours in the background

You'll see progress in the terminal:
```
Processing incident 1/400...
Processing incident 50/400...
...
✅ Data cached successfully!
```

Once you see "Data cached successfully!", the app is ready to use!

## How to Use

1. **Search for a Location**
   - Start typing in the search box (e.g., "Innsbruck", "Arlberg", "Stubai")
   - Select from dropdown suggestions (regions in blue, specific locations below)

2. **Enter Current Conditions (Optional)**
   - Weather conditions
   - Temperature (°C)
   - Recent snowfall (cm)
   - Elevation (m)

3. **Get Analysis**
   - Click "Show Data" to view:
     - Historical incidents for that location
     - AI-generated risk assessment (if conditions provided)
     - Safety recommendations

## Project Structure

```
├── run_local.py                 # Local development runner - START HERE
├── avalanche_app.py             # Main Flask application
├── lawis_api.py                 # LAWIS API integration
├── background_refresh.py        # Background data refresh service
├── avalanche_cache_local.py     # In-memory cache implementation
├── requirements.txt             # Python dependencies
├── README.md                    # This file
└── templates/
    └── index.html              # Web interface
```

## Configuration

Edit `lawis_api.py` to customize data range:

```python
# Line 24 - Change start date to load more/less data
query_params = {"language": language, "startDate": "2024-01-01"}
```

Options:
- `"2024-01-01"` - Last 2 years (~400 incidents, 3-5 min load)
- `"2022-01-01"` - Last 4 years (~800 incidents, 6-10 min load)
- `"2018-01-01"` - All available data (~1,760 incidents, 15-20 min load)

## Data Source

Data is fetched from the [LAWIS API](https://lawis.at/lawis_api/public/) - the official avalanche incident database for the European Alps, maintained by avalanche warning services in Austria, Switzerland, Italy, and other Alpine countries.

## Safety Disclaimer

⚠️ **This tool is for educational and research purposes only.**

Never rely solely on AI-generated assessments for safety-critical decisions. Always:
- Check official avalanche bulletins
- Consult with local mountain guides or avalanche professionals
- Use proper avalanche safety equipment
- Get proper training before entering avalanche terrain

## Technologies Used

- **Backend:** Flask, Python 3.11
- **AI:** Google Gemini 2.5 Flash
- **Data Source:** LAWIS API (lawis.at)
- **Caching:** In-memory (local) / Redis (production)
- **XML Parsing:** ElementTree for CAAML format

## Troubleshooting
 
### ❌ ERROR: Google AI API Key is missing!
If you see this error when running the app, you haven't set your API key environment variable.
 
**Fix:**
```powershell
$env:GENAI_API_KEY="your_actual_key_here"
python run_local.py
```
 
### 🔄 Data Loading Takes Too Long
The initial data load fetches ~500 incidents from the external LAWIS API. This normally takes 3-5 minutes depending on your internet connection.
- **Wait:** It only happens once per session (or every 12 hours).
- **Check Internet:** Ensure you have a stable connection.
- **Restart:** If it hangs for >10 mins, press `CTRL+C` and try again.
 
## Security Note
This application requires a Google AI API key.
- **NEVER** commit your API key to GitHub.
- **NEVER** edit the python files to hardcode `api_key = "..."`.
- Always use environment variables as shown above.
- The repository code has been scanned to ensure no keys are hardcoded.
 
## Acknowledgments

- LAWIS (Lawinenwarndienst) for providing the avalanche incident API
- Google for the Gemini AI API
- All avalanche warning services contributing to the LAWIS database