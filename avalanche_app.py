from flask import Flask, render_template, request, jsonify, redirect
import google.generativeai as genai
from markupsafe import Markup
from lawis_api import process_incident_data, extract_unique_locations

# Use local in-memory cache
print("Using local in-memory cache (development mode)")
from avalanche_cache_local import avalanche_cache

from background_refresh import start_background_refresh, get_refresh_status
import re
import pandas as pd
import os
from datetime import datetime
import logging
from markdown2 import Markdown
from functools import lru_cache
import json

# Initialize Flask app
app = Flask(__name__)

# Configure Google Generative AI
# Configure Google Generative AI
import sys
GENAI_API_KEY = os.environ.get("GENAI_API_KEY")

if not GENAI_API_KEY:
    print("\n" + "!" * 80)
    print("❌ ERROR: Google AI API Key is missing!")
    print("!" * 80)
    print("\nPlease set the GENAI_API_KEY environment variable to run the app.")
    print("\nGet your key here: https://makersuite.google.com/app/apikey")
    print("\nHow to set it:")
    print("  PowerShell: $env:GENAI_API_KEY='your_api_key_here'")
    print("  CMD:        set GENAI_API_KEY=your_api_key_here")
    print("  Bash/Mac:   export GENAI_API_KEY='your_api_key_here'")
    print("\n" + "!" * 80 + "\n")
    sys.exit(1)

print(f"✅  API Key found: {'*' * 10}{GENAI_API_KEY[-4:] if GENAI_API_KEY else ''}")
genai.configure(api_key=GENAI_API_KEY)

# Set up the Generative AI model configuration
generation_config = genai.types.GenerationConfig(
    temperature=0.1,  # Lower temperature for more focused responses
    top_p=0.8,
    top_k=20,
    max_output_tokens=2048,  # Increased token limit for the detailed prompt
)

model = genai.GenerativeModel(
    model_name="gemini-2.0-flash",  # Use current stable model
    generation_config=generation_config,
)

# Initialize markdown parser with extras
markdown = Markdown(extras=['fenced-code-blocks', 'tables', 'break-on-newline'])

# Start background refresh automatically
print("🚀 Starting background data refresh...")
print("⏳ This will take a few minutes on first run to fetch data from LAWIS API...")
start_background_refresh()
print("✅ Background refresh started! Data will be loaded shortly.")

@app.before_request
def before_request():
    """Only redirect HTTP to HTTPS in production"""
    if os.environ.get('FLASK_ENV') == 'production':
        if not request.is_secure and request.environ.get('HTTP_X_FORWARDED_PROTO', 'http') == 'http':
            url = request.url.replace('http://', 'https://', 1)
            return redirect(url, code=301)

def analyze_avalanche_data(analysis_data, location):
    """Generate a prompt for avalanche risk assessment"""
    current = analysis_data['current_conditions']
    incidents = analysis_data['incidents']
    total = analysis_data['total_incidents']
    is_region = analysis_data.get('is_region', False)
    
    location_type = "region" if is_region else "location"
    prompt = f"""Analyze avalanche risk for {location} ({location_type}) based on historical data and current conditions.
Please format your response in a clear, visually appealing way using the following structure:

1. Start with a brief one-paragraph summary of the overall risk assessment.

2. Current Conditions Analysis:
   * List each condition (weather, temperature, snowfall, elevation)
   * For each, explain its specific impact on avalanche risk
   * Use bullet points for clarity

3. Historical Pattern Analysis:
   * Focus on patterns in elevation, aspect, slope angle, and avalanche types
   * Use bullet points to highlight key patterns
   * Include statistics when relevant

4. Risk Level Assessment:
   * Clearly state the risk level (very high, high, considerable, moderate, low)
   * List 3-5 key factors supporting this assessment
   * Use bullet points

5. Safety Recommendations:
   * Provide specific, actionable advice
   * Group recommendations by category (e.g., Equipment, Route Selection, Group Management)
   * Use bullet points

Use markdown formatting:
* **Bold** for important terms and risk levels
* Use bullet points (*)
* Use headings (###) for each section
* Keep paragraphs short and focused

Current Conditions:
* Weather: {current['weather'] if current['weather'] else 'Not specified'}
* Temperature: {current['temperature'] if current['temperature'] else 'Not specified'}°C
* Recent Snowfall: {current['recent_snow'] if current['recent_snow'] else 'Not specified'}cm
* Elevation: {current['elevation'] if current['elevation'] else 'Not specified'}m

Historical Data:
{total} recorded avalanche incidents in this {location_type}.

Recent Incidents:
"""

    # Add recent incidents to the prompt
    for incident in incidents[:5]:  # Include details of up to 5 most recent incidents
        # Format elevation and slope angle safely
        elevation = incident['conditions']['elevation']
        elevation_str = f"{elevation}m" if elevation != 'Unknown' else 'Unknown'
        
        slope = incident['conditions']['slope_angle']
        slope_str = f"{slope}°" if slope != 'Unknown' else 'Unknown'
        
        prompt += f"""
* Date and location: {incident['date']}, {incident.get('location_name', location)}
* Avalanche Type: {incident['type']}
* Size: {incident['size']}
* Impact: {incident['impact']['caught']} caught, {incident['impact']['buried']} buried, {incident['impact']['injured']} injured, {incident['impact']['fatal']} fatal
* Conditions: Elevation {elevation_str}, Aspect {incident['conditions']['aspect']}, Slope {slope_str}
"""
    
    return prompt

def get_risk_assessment(context):
    """Generate risk assessment based on historical data and current conditions"""
    try:
        print("\n=== Starting Risk Assessment ===")
        # Get historical incidents from context
        historical_incidents = context.get('historical_incidents', [])
        location = context.get('location', '')
        weather_conditions = context.get('weather_conditions', '')
        temperature = context.get('temperature', '')
        recent_snow = context.get('recent_snow', '')
        elevation = context.get('elevation', '')
        
        print(f"Location: {location}")
        print(f"Weather: {weather_conditions}")
        print(f"Temperature: {temperature}")
        print(f"Recent snow: {recent_snow}")
        print(f"Elevation: {elevation}")
        print(f"Number of incidents: {len(historical_incidents)}")
        
        if not historical_incidents:
            print("No historical incidents found")
            return None
            
        # Create a cache key based on the input parameters and recent incidents
        cache_key = f"risk_assessment_{location}_{weather_conditions}_{temperature}_{recent_snow}_{elevation}"
        # Add recent incidents dates to the cache key to invalidate when new incidents occur
        recent_dates = '_'.join([inc.get('report_date', '') for inc in historical_incidents[:min(3, len(historical_incidents))]])
        cache_key += f"_{recent_dates}"
        
        # Check cache first
        cached_assessment = avalanche_cache.get(cache_key)
        if cached_assessment:
            print("Using cached assessment")
            return cached_assessment  # Already a Markup object from when we cached it
        
        print("\nGenerating new assessment...")
        
        # Format incidents for analysis
        location_incidents = []
        print("Formatting incidents...")
        num_incidents = min(10, len(historical_incidents))
        
        for idx, incident in enumerate(historical_incidents[:num_incidents]):
            try:
                # Convert numeric fields safely
                try:
                    num_caught = int(incident.get('num_caught', 0))
                except (ValueError, TypeError):
                    num_caught = 0
                try:
                    num_buried = int(incident.get('num_buried', 0))
                except (ValueError, TypeError):
                    num_buried = 0
                try:
                    num_injured = int(incident.get('num_injured', 0))
                except (ValueError, TypeError):
                    num_injured = 0
                try:
                    num_fatal = int(incident.get('num_fatal', 0))
                except (ValueError, TypeError):
                    num_fatal = 0
                
                formatted_incident = {
                    'date': incident.get('report_date', 'Unknown'),
                    'type': incident.get('av_type', 'Unknown'),
                    'size': incident.get('av_size', 'Unknown'),
                    'impact': {
                        'caught': num_caught,
                        'buried': num_buried,
                        'injured': num_injured,
                        'fatal': num_fatal
                    },
                    'conditions': {
                        'elevation': incident.get('elevation', 'Unknown'),
                        'aspect': incident.get('aspect', 'Unknown'),
                        'slope_angle': incident.get('slope_angle', 'Unknown'),
                    }
                }
                location_incidents.append(formatted_incident)
            except Exception as e:
                print(f"Error formatting incident {idx + 1}: {str(e)}")
                continue
        
        print(f"Successfully formatted {len(location_incidents)} incidents")
        
        # Check if the location is a region
        locations_df = avalanche_cache.get('locations_data')
        if locations_df is None:
            locations_df = extract_unique_locations()
        
        if isinstance(locations_df, list):
            locations_df = pd.DataFrame.from_records(locations_df)
        
        is_region = False
        if locations_df is not None:
            regions = locations_df['subregions'].dropna().unique()
            for region in regions:
                if str(region) == location:
                    is_region = True
                    break
        
        # Prepare data for analysis
        analysis_data = {
            'current_conditions': {
                'weather': weather_conditions,
                'temperature': temperature,
                'recent_snow': recent_snow,
                'elevation': elevation
            },
            'incidents': location_incidents,
            'total_incidents': len(historical_incidents),
            'is_region': is_region
        }
        
        print("\nGenerating prompt...")
        prompt = analyze_avalanche_data(analysis_data, location)
        print("Prompt generated.")
        
        print("\nCalling AI model...")
        generation_config = genai.types.GenerationConfig(
            temperature=0.7,
            top_p=0.8,
            top_k=40,
            max_output_tokens=2048,
            candidate_count=1
        )
        
        model = genai.GenerativeModel('gemini-2.0-flash',
                                    generation_config=generation_config)
        
        print("About to call generate_content...")
        response = model.generate_content(prompt)
        print("generate_content call completed.")
        
        print("\n=== FULL RESPONSE DEBUG ===")
        print(f"Response object: {response}")
        print(f"Response type: {type(response)}")
        print(f"Has parts: {hasattr(response, 'parts')}")
        if hasattr(response, 'parts'):
            print(f"Number of parts: {len(response.parts)}")
            print("Parts content:")
            for i, part in enumerate(response.parts):
                print(f"Part {i}: {part}")
                if hasattr(part, 'text'):
                    print(f"Part {i} text: {part.text}")
        
        print("\nCandidates:")
        if hasattr(response, 'candidates'):
            print(f"Number of candidates: {len(response.candidates)}")
            for i, candidate in enumerate(response.candidates):
                print(f"Candidate {i}:")
                print(f"  Finish reason: {candidate.finish_reason}")
                if hasattr(candidate, 'content'):
                    print(f"  Content: {candidate.content}")
                    if hasattr(candidate.content, 'parts'):
                        print(f"  Content parts: {candidate.content.parts}")
        
        print("\nPrompt feedback:")
        if hasattr(response, 'prompt_feedback'):
            print(f"Feedback: {response.prompt_feedback}")
        
        print("=== END DEBUG ===\n")
        
        raw_text = ""
        try:
            # Safely access text. .text property fails on empty response.
            if response.parts:
                raw_text = "".join(p.text for p in response.parts)
            elif response.candidates and response.candidates[0].content.parts:
                raw_text = "".join(p.text for p in response.candidates[0].content.parts)
        except (IndexError, AttributeError) as e:
            print(f"Error accessing response parts: {e}")
            raw_text = ""
        except Exception as e:
            print(f"An unexpected error occurred while extracting text: {e}")
            raw_text = ""

        if not raw_text:
            print("Model returned empty response.")
            return "Error: The AI model returned an empty response. Please try again or adjust your query."

        print(f"\nFinal raw text obtained:\n{raw_text}\n")

        # Convert markdown to HTML
        html_content = markdown.convert(raw_text)
        
        # Cache the result
        avalanche_cache.set(cache_key, html_content)
        
        return Markup(html_content)
        
    except Exception as e:
        import traceback
        print(f"Error details: {str(e)}")  # Add detailed error logging
        print(f"Traceback: {traceback.format_exc()}")  # Add stack trace
        return f"Error generating risk assessment: {str(e)}"

@app.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        # Get form data
        location = request.form.get('location', '').strip()
        weather_conditions = request.form.get('weather_conditions', '')
        temperature = request.form.get('temperature', '')
        recent_snow = request.form.get('recent_snow', '')
        elevation = request.form.get('elevation', '')

        if not location:
            return render_template('index.html', error="Please enter a location name.")
        
        try:
            # Get cached data
            cached_data = avalanche_cache.get('processed_avalanche_data')
            if cached_data is None:
                return render_template('index.html', 
                    error="Data is being loaded. Please try again in a few minutes.")
            
            # Ensure cached_data is a list
            if not isinstance(cached_data, list):
                print(f"Unexpected cached_data type: {type(cached_data)}")
                return render_template('index.html', 
                    error="Invalid data format. Please try again later.")
            
            # Find all incidents that belong to this location or region
            matching_incidents = find_matching_incidents(location, cached_data)
            
            if not matching_incidents:
                return render_template('index.html', 
                                    error=f"No historical data found for '{location}'. Try a different location or check spelling.")
            
            # Sort incidents by date (most recent first) and limit to 15 most relevant
            matching_incidents.sort(key=lambda x: x.get('report_date', ''), reverse=True)
            matching_incidents = matching_incidents[:15]
            
            # Format incidents for display
            historical_incidents = []
            for incident in matching_incidents:
                try:
                    formatted = format_incident(incident)
                    if formatted:
                        historical_incidents.append(formatted)
                except Exception as e:
                    print(f"Error formatting incident: {str(e)}")
                    continue
            
            # Check if any parameters are provided
            has_parameters = any([weather_conditions, temperature, recent_snow, elevation])
            
            # Get AI risk assessment if any parameters are provided
            risk_assessment = None
            if has_parameters:
                try:
                    risk_assessment = get_risk_assessment({
                        'location': location,
                        'weather_conditions': weather_conditions,
                        'temperature': temperature,
                        'recent_snow': recent_snow,
                        'elevation': elevation,
                        'historical_incidents': matching_incidents
                    })
                except Exception as e:
                    print(f"Error analyzing risk: {str(e)}")
            
            return render_template('index.html', 
                                ai_assessment=risk_assessment,
                                historical_incidents=historical_incidents,
                                weather_conditions=weather_conditions,
                                temperature=temperature,
                                recent_snow=recent_snow,
                                elevation=elevation,
                                selected_location=location)
                
        except Exception as e:
            print(f"Error in index route: {str(e)}")
            return render_template('index.html', 
                error="An error occurred while processing your request. Please try again later.")
    
    # For GET requests, just show the empty form
    return render_template('index.html')

def format_incident(incident):
    """Format a single incident for display"""
    if not incident:
        return None
        
    try:
        # Extract date and format it
        report_date = incident.get('report_date', 'Unknown')
        if report_date != 'Unknown':
            try:
                date_obj = datetime.strptime(report_date, '%Y-%m-%d')
                report_date = date_obj.strftime('%d %B %Y')
            except ValueError:
                pass  # Keep original format if parsing fails
        
        # Create the formatted incident dictionary with direct field access
        formatted = {
            'date': report_date,
            'location_name': str(incident.get('location_name', 'Unknown')),
            'type': str(incident.get('av_type', 'Unknown')),
            'size': str(incident.get('av_size', 'Unknown')),
            'impact': {
                'caught': safe_int_convert(incident.get('num_caught')),
                'buried': safe_int_convert(incident.get('num_buried')),
                'injured': safe_int_convert(incident.get('num_injured')),
                'killed': safe_int_convert(incident.get('num_fatal', incident.get('num_killed', 0)))
            },
            'details': {
                'elevation': str(incident.get('elevation', 'Unknown')),
                'aspect': str(incident.get('aspect', 'Unknown')),
                'slope_angle': str(incident.get('slope_angle', 'Unknown')),
                'region': str(incident.get('region', 'Unknown')),
                'subregion': str(incident.get('subregion', 'Unknown'))
            },
            'avalanche_details': {
                'release_type': str(incident.get('av_release', 'Unknown')),
                'humidity': str(incident.get('av_humidity', 'Unknown')),
                'length': str(incident.get('av_length', 'Unknown')),
                'width': str(incident.get('av_width', 'Unknown')),
                'thickness': str(incident.get('av_thickness', 'Unknown'))
            },
            'conditions': {
                'danger_rating': str(incident.get('danger_level', 'Unknown')),
                'danger_problem': str(incident.get('danger_problem', 'Unknown')),
                'travel_mode': str(incident.get('travel_mode', 'Unknown')),
                'elevation': str(incident.get('elevation', 'Unknown')),
                'aspect': str(incident.get('aspect', 'Unknown')),
                'slope_angle': str(incident.get('slope_angle', 'Unknown'))
            },
            'group_details': {
                'size': str(incident.get('group_size', 'Unknown'))
            },
            'comments': str(incident.get('incident_comment', incident.get('meta_comment', 'Unknown')))
        }
        
        return formatted
        
    except Exception as e:
        print(f"Error formatting incident: {str(e)}")
        return None

def safe_int_convert(value):
    """Safely convert a value to integer, return 0 if not possible"""
    try:
        return int(value) if value not in (None, '', 'None') else 0
    except (ValueError, TypeError):
        return 0

@app.template_filter('bold_and_split')
def bold_and_split(text):
    """Template filter for formatting text with bold and bullet points"""
    # Ensure the text is a string
    if not isinstance(text, str):
        text = str(text) if text is not None else ""

    # Apply bold formatting by converting **text** to <strong>text</strong>
    text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)

    # Convert non-empty lines in the text to bullet points, ignoring empty lines
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) > 1:
        formatted_text = "<ul>" + "".join(f"<li>{line}</li>" for line in lines) + "</ul>"
    else:
        # Return single-line text without bullets
        formatted_text = lines[0] if lines else ""

    return Markup(formatted_text)

@app.route('/api/refresh/status')
def refresh_status():
    """Get background refresh service status"""
    try:
        status = get_refresh_status()
        return jsonify(status)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@lru_cache(maxsize=1)
def get_cached_locations_data():
    """Get and cache locations data in memory"""
    locations_df = avalanche_cache.get('locations_data')
    if locations_df is None:
        locations_df = extract_unique_locations()
    return locations_df

def prepare_location_search_cache():
    """Prepare the location search cache"""
    df = get_cached_locations_data()
    if df is not None:
        # Force evaluation of common operations
        df['subregions'].dropna().unique()
        df[['location_name', 'subregions']].dropna()
    return df

@app.route('/api/locations')
def get_location_list():
    """API endpoint to get list of locations and regions"""
    try:
        # Get locations data from cache only
        locations_data = avalanche_cache.get('locations_data')
        if locations_data is None:
            return jsonify({
                "error": "Data is being loaded. Please try again in a few minutes.",
                "suggestions": []
            }), 503
        
        # Ensure we have a list of dictionaries
        if not isinstance(locations_data, (list, pd.DataFrame)):
            print(f"Unexpected locations_data type: {type(locations_data)}")
            return jsonify({
                "error": "Invalid data format",
                "suggestions": []
            }), 500
        
        # First add regions
        locations = []
        subregions = set()
        
        # Extract unique subregions
        for item in locations_data:
            if isinstance(item, dict) and 'subregions' in item:
                regions_str = str(item['subregions'])
                if regions_str and regions_str != 'nan':
                    for region in regions_str.split(';'):
                        region = region.strip()
                        if region:
                            subregions.add(region)
        
        # Add regions to locations list
        for region in sorted(subregions):
            locations.append({
                'name': region,
                'is_region': True,
                'region': region
            })
        
        # Then add specific locations
        for item in locations_data:
            if isinstance(item, dict):
                location_name = item.get('location_name', '')
                if location_name and str(location_name).strip():
                    subregion = ''
                    if 'subregions' in item and item['subregions']:
                        subregions_list = str(item['subregions']).split(';')
                        if subregions_list:
                            subregion = subregions_list[0].strip()
                    
                    locations.append({
                        'name': str(location_name),
                        'is_region': False,
                        'region': subregion
                    })
        
        return jsonify(sorted(locations, key=lambda x: (not x['is_region'], x['name'])))
    except Exception as e:
        print(f"Error in get_location_list: {str(e)}")
        return jsonify({
            "error": "An error occurred while fetching locations",
            "suggestions": []
        }), 500

@app.route('/api/locations/search')
def search_locations():
    """API endpoint to search both subregions and locations with fuzzy matching"""
    query = request.args.get('q', '').strip().lower()
    if not query or len(query) < 2:
        return jsonify({"suggestions": []})
    
    try:
        # Use the cached locations data only
        locations_data = avalanche_cache.get('locations_data')
        if locations_data is None:
            return jsonify({
                "error": "Data is being loaded. Please try again in a few minutes.",
                "suggestions": []
            }), 503
        
        # Ensure we have a list of dictionaries
        if not isinstance(locations_data, (list, pd.DataFrame)):
            print(f"Unexpected locations_data type: {type(locations_data)}")
            return jsonify({
                "error": "Invalid data format",
                "suggestions": []
            }), 500
        
        matches = []
        subregions = {}  # Dict to store region:count mapping
        
        # First build region counts
        for item in locations_data:
            if isinstance(item, dict) and 'subregions' in item:
                regions_str = str(item['subregions'])
                if regions_str and regions_str != 'nan':
                    for region in regions_str.split(';'):
                        region = region.strip()
                        if region:
                            subregions[region] = subregions.get(region, 0) + 1
        
        # Match regions (higher priority)
        for region, count in subregions.items():
            if query in region.lower():
                matches.append({
                    'type': 'region',
                    'text': region,
                    'location_count': count,
                    'score': 5.0 if query == region.lower() else 4.0
                })
        
        # Then match locations
        for item in locations_data:
            if isinstance(item, dict):
                location_name = str(item.get('location_name', '')).strip()
                if not location_name:
                    continue
                
                subregion = ''
                if 'subregions' in item and item['subregions']:
                    subregions_list = str(item['subregions']).split(';')
                    if subregions_list:
                        subregion = subregions_list[0].strip()
                
                # Extract base location name if it includes subregion
                location_base = location_name
                if "(" in location_name and ")" in location_name:
                    location_base = location_name.split("(")[0].strip()
                
                # Calculate match score
                location_lower = location_base.lower()
                location_full_lower = location_name.lower()
                
                if query in location_lower or query in location_full_lower:
                    score = 3.0
                    if query == location_lower or query == location_full_lower:
                        score = 3.5
                    elif location_lower.startswith(query) or location_full_lower.startswith(query):
                        score = 3.2
                    
                    matches.append({
                        'type': 'location',
                        'text': location_name,
                        'subregion': subregion,
                        'score': score
                    })
        
        # Sort and deduplicate matches
        matches.sort(key=lambda x: (-x['score'], x['type'], x['text']))
        seen = set()
        unique_matches = []
        for match in matches:
            key = (match['type'], match['text'])
            if key not in seen:
                seen.add(key)
                unique_matches.append(match)
        
        return jsonify({"suggestions": unique_matches[:15]})
        
    except Exception as e:
        print(f"Error in search_locations: {e}")
        return jsonify({
            "error": "An error occurred while searching locations",
            "suggestions": []
        }), 500

def simplify_location_name(location_name):
    """Simplify and clean location names for better usability"""
    if not location_name:
        return ""
    
    # Remove common suffixes and prefixes
    name = location_name.strip()
    
    # Remove common ski area indicators
    removals = [
        " / Variante", " Variante", " - Variante",
        " Ski Area", " Ski Resort", " Resort",
        " Mountain", " Peak", " Berg", " Spitze",
        " Tal", " Valley", " Gipfel", " Summit"
    ]
    
    for removal in removals:
        if removal in name:
            name = name.replace(removal, "")
    
    # Clean up extra spaces and punctuation
    name = " ".join(name.split())
    
    return name.strip()

# Data fetching is handled by the worker process in background_refresh.py

def get_cached_data():
    """Get cached data as a list of dictionaries. Web dyno ONLY reads from cache."""
    try:
        # ONLY try to get from cache - never fetch fresh data in web dyno
        df = avalanche_cache.get('processed_avalanche_data')
        if df is None:
            print("Cache is empty - waiting for worker to populate it")
            return []
            
        if isinstance(df, pd.DataFrame):
            if df.empty:
                print("Cache contains an empty DataFrame")
                return []
            records = df.to_dict('records')
            print(f"Successfully read {len(records)} records from cache")
            return records
        elif isinstance(df, list):
            print(f"Successfully read {len(df)} records from cache")
            return df
        elif isinstance(df, str):
            try:
                data = json.loads(df)
                if isinstance(data, list):
                    print(f"Successfully read {len(data)} records from cache")
                    return data
                print("Cache contains unexpected data type (string but not a list)")
                return []
            except json.JSONDecodeError:
                print("Cache contains invalid JSON string")
                return []
        print(f"Cache contains unexpected data type: {type(df)}")
        return []
    except Exception as e:
        print(f"Error reading from cache: {str(e)}")
        return []

def get_locations():
    """Get list of all locations and regions"""
    locations_df = avalanche_cache.get('locations_data')
    if locations_df is None:
        locations_df = extract_unique_locations()
    
    if isinstance(locations_df, list):
        locations_df = pd.DataFrame(locations_df)
    
    # Combine locations and regions
    all_locations = []
    
    # Add regions
    regions = locations_df['subregions'].dropna().unique()
    all_locations.extend(sorted(regions))
    
    # Add specific locations
    locations = locations_df['location_name'].dropna().unique()
    all_locations.extend(sorted(locations))
    
    return sorted(set(all_locations))  # Remove duplicates and sort

def find_matching_incidents(location, cached_data):
    """Find incidents matching a location or region"""
    matching_incidents = []
    
    # Clean up the search location
    search_location = location.strip()
    
    # Get locations data to check if this is a region
    locations_data = avalanche_cache.get('locations_data')
    if locations_data is None:
        print("No locations data available")
        return []
    
    # Check if the location is a region
    is_region = False
    if isinstance(locations_data, list):
        for item in locations_data:
            if isinstance(item, dict) and 'subregions' in item:
                regions_str = str(item['subregions'])
                if regions_str and regions_str != 'nan':
                    regions = [r.strip() for r in regions_str.split(';')]
                    if search_location in regions:
                        is_region = True
                        break
    
    # If it's not a region, check if it's a location with subregion
    location_name = search_location
    location_subregion = None
    if not is_region and "(" in search_location and ")" in search_location:
        # Extract location name and subregion from format "Location (Subregion)"
        parts = search_location.split("(", 1)
        if len(parts) == 2:
            location_name = parts[0].strip()
            location_subregion = parts[1].split(")", 1)[0].strip()
    
    for incident in cached_data:
        # Skip if incident is not a dictionary
        if not isinstance(incident, dict):
            continue
            
        incident_location = str(incident.get('location_name', '')).strip()
        incident_subregion = str(incident.get('subregion', '')).strip()
        
        if is_region:
            # If searching for a region, match on subregion
            if incident_subregion == search_location:
                matching_incidents.append(incident)
        else:
            # If searching for a specific location
            if location_subregion:
                # Match both location name and subregion
                if incident_location == location_name and incident_subregion == location_subregion:
                    matching_incidents.append(incident)
            else:
                # Match just location name
                if incident_location == location_name:
                    matching_incidents.append(incident)
    
    return matching_incidents

@app.template_filter('format_date')
def format_date(date_str):
    """Format a date string to a more readable format"""
    try:
        if not date_str or date_str == 'Unknown':
            return 'Unknown'
        # Parse the ISO format date
        date_obj = datetime.fromisoformat(date_str.replace('Z', '+00:00'))
        # Format it nicely
        return date_obj.strftime('%B %d, %Y')
    except Exception:
        return date_str

# Add error handlers
@app.errorhandler(429)  # Rate limit exceeded
def ratelimit_handler(e):
    return render_template('index.html', error="Too many requests. Please try again later."), 429

@app.errorhandler(500)  # Server error
def internal_error(e):
    return render_template('index.html', error="An internal server error occurred. Please try again later."), 500

@app.errorhandler(404)  # Not found
def not_found(e):
    return render_template('index.html', error="The requested page was not found."), 404

if __name__ == "__main__":
    # Prepare the location search cache on startup
    print("Preparing location search cache...")
    prepare_location_search_cache()
    
    port = int(os.environ.get("PORT", 5000))
    app.run(host="127.0.0.1", port=port, debug=True)  # Enable debug mode and only listen on localhost 