import requests
import pandas as pd
import xml.etree.ElementTree as ET
import time
import os

# Use local in-memory cache
from avalanche_cache_local import avalanche_cache

from collections import defaultdict
from typing import Dict, Set, Any

BASE_URL = "https://lawis.at/lawis_api/public/incident"

# Define languages to fetch data for
languages = ["en", "de"]

# Function to fetch incidents for a specific language
def fetch_incidents(language):
    query_params = {"language": language, "startDate": "2024-01-01"}
    headers = {
        "Accept": "application/json",
        "User-Agent": "AvalancheApp/1.0"  # Add user agent
    }
    
    # Increase timeout for international connections
    try:
        response = requests.get(
            BASE_URL,
            params=query_params,
            headers=headers,
            timeout=60,  # Increased timeout
            verify=True  # Ensure SSL verification
        )
        response.raise_for_status()
        return response.json()
    except requests.exceptions.Timeout:
        print(f"Connection to {BASE_URL} timed out. This might be due to your geographical location being far from the server.")
        raise
    except requests.exceptions.SSLError:
        print("SSL verification failed. This might be due to regional certificate issues.")
        raise
    except requests.exceptions.ConnectionError:
        print(f"Could not connect to {BASE_URL}. This might be due to regional access restrictions.")
        raise
    except Exception as e:
        print(f"Error fetching data: {str(e)}")
        raise

# Function to fetch and parse XML data from the caaml link
def fetch_and_parse_caaml(caaml_url):
    try:
        # Increase timeout for international connections
        response = requests.get(
            caaml_url,
            timeout=30,  # Increased timeout
            headers={"User-Agent": "AvalancheApp/1.0"},  # Add user agent
            verify=True  # Ensure SSL verification
        )
        response.raise_for_status()
        root = ET.fromstring(response.content)

        namespaces = {
            "caaml": "http://caaml.org/Schemas/V5.0/Profiles/AvAccidents",
            "gml": "http://www.opengis.net/gml",
            "xlink": "http://www.w3.org/1999/xlink",
            "xsi": "http://www.w3.org/2001/XMLSchema-instance",
            "lawis": "https://www.lawis.at/snowprofile/1.0"
        }

        # Extract information
        gml_pos = root.findtext(".//gml:pos", namespaces=namespaces)
        latitude = None
        longitude = None
        
        if gml_pos:
            coords = gml_pos.split()
            if len(coords) >= 2:
                longitude = coords[0]
                latitude = coords[1]

        data = {
            "report_date": root.findtext(".//caaml:dateTimeReport", namespaces=namespaces),
            "operator_name": root.findtext(".//caaml:Operation/caaml:name", namespaces=namespaces),
            "meta_comment": root.findtext(".//caaml:MetaData/caaml:comment", namespaces=namespaces),
            "incident_comment": root.findtext(".//caaml:AvIncidentMeasurements/caaml:comment", namespaces=namespaces),
            "email": root.findtext(".//lawis:email", namespaces=namespaces),
            "country": root.findtext(".//caaml:country", namespaces=namespaces),
            "state": root.findtext(".//caaml:stateProvince", namespaces=namespaces),
            "subregion": root.findtext(".//lawis:subregion", namespaces=namespaces),
            "location_name": root.findtext(".//caaml:ObsPoint/caaml:name", namespaces=namespaces),
            "latitude": latitude,
            "longitude": longitude,
            "danger_rating_description": root.findtext(".//lawis:dangerRatingDescription", namespaces=namespaces),
            "danger_problem": root.findtext(".//lawis:dangerProblem", namespaces=namespaces),
            "av_length": root.findtext(".//lawis:avLength", namespaces=namespaces),
            "av_width": root.findtext(".//lawis:avWidth", namespaces=namespaces),
            "av_thickness": root.findtext(".//lawis:avBreakHeight", namespaces=namespaces),
            "av_type": root.findtext(".//lawis:avType", namespaces=namespaces),
            "av_size": root.findtext(".//lawis:avSize", namespaces=namespaces),
            "av_release": root.findtext(".//lawis:avRelease", namespaces=namespaces),
            "av_humidity": root.findtext(".//lawis:avHumidity", namespaces=namespaces),
            "travel_mode": root.findtext(".//caaml:travelMode", namespaces=namespaces),
            "group_size": root.findtext(".//caaml:groupSize", namespaces=namespaces),
            "num_caught": root.findtext(".//caaml:numCaughtOnly", namespaces=namespaces),
            "num_buried": root.findtext(".//caaml:numBuried", namespaces=namespaces),
            "num_injured": root.findtext(".//caaml:numInjuredOnly", namespaces=namespaces),
            "num_fatal": root.findtext(".//caaml:numFatal", namespaces=namespaces),
            "equip_transceiver": root.findtext(".//caaml:equipTransceiver", namespaces=namespaces),
            "equip_balloon_pack": root.findtext(".//caaml:equipBalloonPack", namespaces=namespaces),
            "elevation": root.findtext(".//caaml:validElevation/caaml:ElevationPosition/caaml:position", namespaces=namespaces),
            "aspect": root.findtext(".//caaml:validAspect/caaml:AspectPosition/caaml:position", namespaces=namespaces),
            "slope_angle": root.findtext(".//caaml:validSlopeAngle/caaml:SlopeAnglePosition/caaml:position", namespaces=namespaces),
        }
        return data
    except requests.exceptions.Timeout:
        print(f"Connection to {caaml_url} timed out. This might be due to your geographical location being far from the server.")
        return {}
    except requests.exceptions.SSLError:
        print("SSL verification failed. This might be due to regional certificate issues.")
        return {}
    except requests.exceptions.ConnectionError:
        print(f"Could not connect to {caaml_url}. This might be due to regional access restrictions.")
        return {}
    except Exception as e:
        print(f"Error fetching or parsing XML from {caaml_url}: {e}")
        return {}

# Function to process incident data and return a DataFrame
def process_incident_data():
    """Process incident data from LAWIS API and return a DataFrame"""
    start_time = time.time()
    print(f"Starting data fetch at {time.strftime('%H:%M:%S')}...")

    
    # Check Redis cache first - this is the key optimization!
    cached_data = avalanche_cache.get('processed_avalanche_data')
    if cached_data is not None:
        print(f"✅ Using cached data from Redis (instant load)")
        print(f"📊 Cached data contains {len(cached_data)} incidents")
        return cached_data
    
    print("🔄 Cache miss - fetching fresh data from LAWIS API...")
    print("⏳ This will take several minutes on first run, but will be cached for 24 hours")
    
    all_incidents = []
    
    for lang in languages:
        try:
            print(f"Fetching {lang} incidents...")
            incidents = fetch_incidents(lang)
            for incident in incidents:
                incident["language"] = lang  # Add the language field
            all_incidents.extend(incidents)
            print(f"Found {len(incidents)} {lang} incidents")
        except Exception as e:
            print(f"Error fetching data for language {lang}: {e}")
            continue

    # Process the data into a flat structure for a DataFrame
    processed_data = []
    print(f"Processing {len(all_incidents)} total incidents...")
    
    for i, incident in enumerate(all_incidents):
        if i % 10 == 0:  # Progress indicator every 10 incidents
            print(f"Processing incident {i+1}/{len(all_incidents)}...")
            
        location = incident.get("location", {})
        danger = incident.get("danger", {}).get("rating", {})
        caaml_url = incident.get("caaml", "Unknown")

        # Fetch additional data from the caaml link (this is the slow part)
        caaml_data = fetch_and_parse_caaml(caaml_url) if caaml_url != "Unknown" else {}

        # Combine the data
        processed_data.append({
            "id": incident.get("id", "Unknown"),
            "date": incident.get("date", "Unknown"),
            "language": incident.get("language", "Unknown"),
            "danger_level": danger.get("level", "Unknown"),
            "location_name": location.get("name", "Unknown"),
            "elevation": location.get("elevation", "Unknown"),
            "longitude": location.get("longitude", "Unknown"),
            "latitude": location.get("latitude", "Unknown"),
            "slope_angle": location.get("slope_angle", "Unknown"),
            "aspect": location.get("aspect", {}).get("text", "Unknown"),
            "country": location.get("country", {}).get("text", "Unknown"),
            "region": location.get("region", {}).get("text", "Unknown"),
            "subregion": location.get("subregion", {}).get("text", "Unknown"),
            "href": incident.get("href", "Unknown"),
            "caaml": caaml_url,
            **caaml_data  # Include additional data from the XML
        })

    # Create DataFrame
    df = pd.DataFrame(processed_data)
    elapsed_time = time.time() - start_time
    print(f"✅ Data processing completed in {elapsed_time:.2f} seconds")
    print(f"📊 Processed {len(df)} incidents")
    
    # Cache the processed data in Redis for 24 hours (86400 seconds)
    print("💾 Caching processed data in Redis for 24 hours...")
    avalanche_cache.set('processed_avalanche_data', df, ttl=86400)
    print("✅ Data cached successfully! Next run will be instant.")
    
    return df

def extract_unique_locations():
    """Extract all unique locations from the API and cache them"""
    # Create a dictionary to store location information
    locations: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
        'location_name': '',
        'subregions': set(),
        'states': set(),
        'incident_count': 0
    })
    
    # Fetch data for both languages
    for lang in languages:
        print(f"\nFetching {lang} data...")
        query_params = {"language": lang, "startDate": "2024-01-01"}
        headers = {"Accept": "application/json"}
        
        try:
            response = requests.get(BASE_URL, params=query_params, headers=headers, timeout=30)
            response.raise_for_status()
            try:
                incidents = response.json()
                print(f"Found {len(incidents)} incidents for {lang}")
            except requests.exceptions.JSONDecodeError as e:
                print(f"Error decoding JSON response for {lang}: {str(e)}")
                print(f"Response content: {response.text[:200]}...")
                continue
        except requests.exceptions.RequestException as e:
            print(f"Error fetching {lang} data from API: {str(e)}")
            continue
        
        # Process each incident
        for incident in incidents:
            location = incident.get('location', {})
            location_name = location.get('name', '')
            subregion = location.get('subregion', {}).get('text', '')
            state = location.get('stateProvince', {}).get('text', '')
            
            # Create a full location name that includes subregion and state
            full_location_name = location_name
            if subregion:
                full_location_name = f"{location_name} ({subregion})"
            if state:
                full_location_name = f"{full_location_name}, {state}"
            
            if location_name:
                locations[full_location_name]['location_name'] = full_location_name
                if subregion:
                    locations[full_location_name]['subregions'].add(subregion)
                if state:
                    locations[full_location_name]['states'].add(state)
                locations[full_location_name]['incident_count'] += 1
    
    # Convert the dictionary to a list of dictionaries
    locations_list = []
    for loc_data in locations.values():
        locations_list.append({
            'location_name': loc_data['location_name'],
            'subregions': '; '.join(sorted(loc_data['subregions'])),
            'states': '; '.join(sorted(loc_data['states'])),
            'incident_count': loc_data['incident_count']
        })
    
    # Create DataFrame and cache it
    df = pd.DataFrame(locations_list)
    avalanche_cache.set('locations_data', df, ttl=86400)  # Cache for 24 hours
    print(f"\nCached {len(df)} unique locations")
    return df
