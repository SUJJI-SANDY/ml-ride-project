from flask import Flask, render_template, request, jsonify
from geopy.geocoders import Nominatim
import datetime
from math import radians, sin, cos, sqrt, atan2
import pickle
import pandas as pd
import json
import os

app = Flask(__name__)

geolocator = Nominatim(user_agent="uber_ml_project/1.0 (contact@example.com)")
location_cache = {}

# ==================== GLOBAL RIDE STORAGE ====================
# These lists persist during runtime and store ride state
active_rides = []          # Rides currently being processed (booked/accepted)
completed_rides = []       # Rides that have been completed
feedback_list = []         # Feedback collected from customers

# Available drivers for smart assignment logic (can be extended dynamically)
available_drivers = [
    {'name': 'Jane Doe', 'rating': 4.8, 'available': True, 'location': 'NYC'},
    {'name': 'John Smith', 'rating': 4.6, 'available': True, 'location': 'NYC'},
    {'name': 'Aditi Patel', 'rating': 4.9, 'available': True, 'location': 'NYC'},
    {'name': 'nikitha', 'rating': 4.5, 'available': True, 'location': 'NYC'}  # Added based on feedback data
]
# ============================================================

# Data persistence files
RIDES_DATA_FILE = 'rides_data.json'
FEEDBACK_DATA_FILE = 'feedback_data.json'

def load_data():
    """Load persisted data from files"""
    global active_rides, completed_rides, feedback_list
    
    try:
        if os.path.exists(RIDES_DATA_FILE):
            with open(RIDES_DATA_FILE, 'r') as f:
                data = json.load(f)
                active_rides = data.get('active_rides', [])
                completed_rides = data.get('completed_rides', [])
                print(f"✅ Loaded {len(active_rides)} active rides and {len(completed_rides)} completed rides from file")
    except Exception as e:
        print(f"⚠️ Could not load rides data: {e}")
    
    try:
        if os.path.exists(FEEDBACK_DATA_FILE):
            with open(FEEDBACK_DATA_FILE, 'r') as f:
                feedback_list = json.load(f)
                print(f"✅ Loaded {len(feedback_list)} feedback entries from file")
    except Exception as e:
        print(f"⚠️ Could not load feedback data: {e}")

def save_data():
    """Save current data to files"""
    try:
        data = {
            'active_rides': active_rides,
            'completed_rides': completed_rides
        }
        with open(RIDES_DATA_FILE, 'w') as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        print(f"❌ Could not save rides data: {e}")
    
    try:
        with open(FEEDBACK_DATA_FILE, 'w') as f:
            json.dump(feedback_list, f, indent=2)
    except Exception as e:
        print(f"❌ Could not save feedback data: {e}")

# Load data on startup
load_data()

# Load the ML model
model = pickle.load(open('model.pkl', 'rb'))

# Prediction confidence for ML output
PREDICTION_CONFIDENCE = 0.92

# Surge pricing configuration
SURGE_THRESHOLD = 3  # Number of active rides to trigger surge
SURGE_MULTIPLIER = 1.5  # Fare multiplier during surge

def suggest_driver(distance):
    candidates = [d for d in available_drivers if d['available']]
    if not candidates:
        return None
    return max(candidates, key=lambda d: (d['rating'], -distance))

def calculate_driver_rating(driver_name):
    """
    Calculate average rating for a driver based on feedback
    """
    driver_feedback = [f for f in feedback_list if f['driver'] == driver_name]
    if not driver_feedback:
        return 0.0
    return sum(f['rating'] for f in driver_feedback) / len(driver_feedback)

def update_driver_ratings():
    """
    Update all driver ratings based on current feedback
    """
    for driver in available_drivers:
        current_rating = calculate_driver_rating(driver['name'])
        if current_rating > 0:
            # Blend old rating with new feedback (weighted average)
            driver['rating'] = round((driver['rating'] * 0.7 + current_rating * 0.3), 1)

def get_surge_multiplier():
    """
    Calculate surge pricing multiplier based on active rides
    """
    if len(active_rides) >= SURGE_THRESHOLD:
        return SURGE_MULTIPLIER
    return 1.0

def get_admin_analytics():
    """
    Compute comprehensive analytics for admin dashboard
    """
    total_rides = len(completed_rides)
    total_revenue = sum(ride.get('fare', 0) for ride in completed_rides)
    avg_fare = total_revenue / total_rides if total_rides > 0 else 0
    # 🔥 ADD THIS BLOCK
    total_distance = sum(ride.get('distance', 0) for ride in completed_rides)
    avg_distance = total_distance / total_rides if total_rides > 0 else 0

    # Driver performance
    driver_stats = {}
    for ride in completed_rides:
        driver = ride.get('driver_name', 'Unknown')
        if driver not in driver_stats:
            driver_stats[driver] = {'rides': 0, 'revenue': 0}
        driver_stats[driver]['rides'] += 1
        driver_stats[driver]['revenue'] += ride.get('fare', 0)

    top_driver = max(driver_stats.items(), key=lambda x: x[1]['rides'], default=('None', {'rides': 0}))

    # Feedback analysis
    if feedback_list:
        avg_rating = sum(f['rating'] for f in feedback_list) / len(feedback_list)
        rating_distribution = {}
        for i in range(1, 6):
            rating_distribution[i] = len([f for f in feedback_list if f['rating'] == i])
    else:
        avg_rating = 0
        rating_distribution = {i: 0 for i in range(1, 6)}

    return {
        'total_rides': total_rides,
        'total_revenue': round(total_revenue, 2),
        'avg_fare': round(avg_fare, 2),
        'avg_distance': round(avg_distance, 2),
        'active_rides': len(active_rides),
        'total_drivers': len(available_drivers),
        'top_driver': top_driver[0],
        'top_driver_rides': top_driver[1]['rides'],
        'avg_rating': round(avg_rating, 1),
        'rating_distribution': rating_distribution
    }


def get_coordinates(place):
    normalized = place.strip().lower()
    if not normalized:
        raise ValueError("Pickup or destination location is required.")

    if normalized in location_cache:
        return location_cache[normalized]

    try:
        location = geolocator.geocode(place, timeout=10, country_codes='us')

        if location is None:
            fallback_queries = [
                f"{place}, USA",
                f"{place}, United States",
            ]

            if 'union station' in normalized or 'national mall' in normalized:
                fallback_queries.insert(0, f"{place}, Washington, DC, USA")

            for query in fallback_queries:
                location = geolocator.geocode(query, timeout=10, country_codes='us')
                if location is not None:
                    break

        if location is None:
            raise ValueError(f"Location not found: {place}")

        coords = (location.latitude, location.longitude)
        location_cache[normalized] = coords
        return coords

    except Exception as ex:
        raise ValueError(f"Geocoding failed for '{place}': {str(ex)}")

def calculate_distance(lat1, lon1, lat2, lon2):
    R = 6371
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)

    a = sin(dlat/2)**2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon/2)**2
    c = 2 * atan2(sqrt(a), sqrt(1 - a))

    return R * c

@app.route('/')
def home():
    return render_template('index.html')

@app.route('/login')
def login():
    return render_template('login.html')

@app.route('/customer')
def customer():
    return render_template('customer.html')

@app.route('/driver')
def driver():
    return render_template('driver.html')

@app.route('/admin')
def admin():
    # Pass completed rides, feedback, and analytics to the template for display
    analytics = get_admin_analytics()
    return render_template('admin.html', rides=completed_rides, feedback=feedback_list, analytics=analytics)

@app.route('/book_ride', methods=['POST'])
def book_ride():
    """
    API endpoint to handle ride booking
    Stores ride in active_rides with all details
    """
    try:
        data = request.get_json()
        
        ride_id = data.get('id', datetime.datetime.now().timestamp())
        
        # Debug logging - confirm booking
        print(f"\n📱 [RIDE BOOKED] Ride ID: {ride_id}")
        print(f"   Customer: {data.get('customer_name', 'Unknown')}")
        print(f"   Pickup: {data.get('pickup')}")
        print(f"   Destination: {data.get('destination')}")
        print(f"   Fare: ${data.get('fare', 0)}")
        print(f"   Distance: {data.get('distance', 0)} km\n")
        
        # Create ride object
        suggested_driver = suggest_driver(float(data.get('distance', 0)))
        ride = {
            'id': ride_id,
            'customer_name': data.get('customer_name', 'Customer'),
            'driver_name': None,  # Will be assigned when driver accepts
            'suggested_driver': suggested_driver['name'] if suggested_driver else None,
            'pickup': data.get('pickup', ''),
            'destination': data.get('destination', ''),
            'fare': float(data.get('fare', 0)),
            'distance': float(data.get('distance', 0)),
            'source': data.get('pickup', ''),  # Alias for compatibility
            'status': 'booked',
            'timestamp': data.get('timestamp', datetime.datetime.now().isoformat())
        }
        
        # Add to active rides
        active_rides.append(ride)
        save_data()  # Persist data
        print(f"✓ Stored in active_rides. Total active: {len(active_rides)}")
        print(f"   Suggested driver: {ride['suggested_driver']}")
        
        return jsonify({
            'success': True,
            'ride_id': ride_id,
            'message': 'Ride booked successfully',
            'suggested_driver': ride['suggested_driver'],
            'active_rides': len(active_rides)
        }), 200
        
    except Exception as e:
        print(f"❌ Error booking ride: {str(e)}")
        return jsonify({'error': str(e)}), 400

@app.route('/accept_ride', methods=['POST'])
def accept_ride():
    """
    API endpoint to handle driver accepting a ride
    Updates ride status and assigns driver
    """
    try:
        data = request.get_json()
        ride_id = data.get('ride_id')
        driver_name = data.get('driver_name', 'Driver')
        
        # Find the ride in active_rides
        ride = next((r for r in active_rides if r['id'] == ride_id), None)
        
        if not ride:
            return jsonify({'error': 'Ride not found'}), 404
        
        # Update ride status
        ride['driver_name'] = driver_name
        ride['status'] = 'accepted'
        
        print(f"\n✅ [RIDE ACCEPTED] Ride ID: {ride_id}")
        print(f"   Driver: {driver_name}")
        print(f"   Customer: {ride['customer_name']}\n")
        
        return jsonify({
            'success': True,
            'message': 'Ride accepted',
            'ride': ride
        }), 200
        
    except Exception as e:
        print(f"❌ Error accepting ride: {str(e)}")
        return jsonify({'error': str(e)}), 400

@app.route('/predict', methods=['POST'])
def predict():
    try:
        data = request.get_json()
        pickup = data['pickup']
        drop = data['destination']

        lat1, lon1 = get_coordinates(pickup)
        lat2, lon2 = get_coordinates(drop)

        distance = calculate_distance(lat1, lon1, lat2, lon2)

        hour = datetime.datetime.now().hour

        # Use ML model to predict base fare
        base_fare = model.predict([[hour, distance]])[0]
        base_fare = max(base_fare, 5)  # minimum fare

        # Apply surge pricing
        surge_multiplier = get_surge_multiplier()
        final_fare = base_fare * surge_multiplier

        # Time estimation
        avg_speed = 40
        time_minutes = (distance / avg_speed) * 60

        print(f"\n💰 [FARE PREDICTION] Route: {pickup} → {drop}")
        print(f"   Distance: {round(distance, 2)} km | Base Fare: ${round(base_fare, 2)}")
        print(f"   Surge Multiplier: {surge_multiplier}x | Final Fare: ${round(final_fare, 2)}")
        print(f"   Active Rides: {len(active_rides)} | Confidence: {int(PREDICTION_CONFIDENCE * 100)}%\n")

        return jsonify({
            'estimated_fare': round(final_fare, 2),
            'base_fare': round(base_fare, 2),
            'surge_multiplier': surge_multiplier,
            'distance': round(distance, 2),
            'time': round(time_minutes, 2),
            'confidence': int(PREDICTION_CONFIDENCE * 100),
            'lat1': round(lat1, 4),
            'lon1': round(lon1, 4),
            'lat2': round(lat2, 4),
            'lon2': round(lon2, 4)
        })

    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/complete_ride', methods=['POST'])
def complete_ride():
    """
    API endpoint to handle ride completion
    Moves ride from active_rides to completed_rides
    CRITICAL: Ensures fare and all details are preserved
    """
    try:
        data = request.get_json()
        ride_id = data.get('id')
        
        # Find ride in active_rides
        ride = next((r for r in active_rides if r['id'] == ride_id), None)
        
        if ride:
            # Ride found in active list - move to completed
            active_rides.remove(ride)
            ride['status'] = 'completed'
            completed_rides.append(ride)
            save_data()  # Persist data
            
            print(f"\n✅ [RIDE COMPLETED] Ride ID: {ride_id}")
            print(f"   Customer: {ride.get('customer_name', 'N/A')}")
            print(f"   Driver: {ride.get('driver_name', 'N/A')}")
            print(f"   Fare: ${ride.get('fare', 0)}")
            print(f"   Route: {ride.get('pickup')} → {ride.get('destination')}")
            print(f"   Distance: {ride.get('distance', 0)} km")
            print(f"   Active Rides: {len(active_rides)} | Completed Rides: {len(completed_rides)}\n")
            
        else:
            # Ride not in active list - still accept and store it
            print(f"\n⚠️ [RIDE COMPLETED - FROM LOCALSTORAGE] Ride ID: {ride_id}")
            print(f"   Customer: {data.get('customer_name', 'N/A')}")
            print(f"   Driver: {data.get('driver_name', 'N/A')}")
            print(f"   Fare: ${data.get('fare', 0)}\n")
            
            completed_ride = {
                'id': ride_id,
                'customer_name': data.get('customer_name', 'Unknown Customer'),
                'driver_name': data.get('driver_name', 'Unknown Driver'),
                'fare': float(data.get('fare', 0)),
                'source': data.get('pickup', 'N/A'),
                'destination': data.get('destination', 'N/A'),
                'pickup': data.get('pickup', 'N/A'),
                'distance': float(data.get('distance', 0)),
                'status': 'completed',
                'timestamp': data.get('timestamp', datetime.datetime.now().isoformat()),
            }
            completed_rides.append(completed_ride)
            save_data()  # Persist data
        
        return jsonify({
            'success': True,
            'message': 'Ride completed and stored',
            'active_rides_count': len(active_rides),
            'completed_rides_count': len(completed_rides)
        }), 200
        
    except Exception as e:
        print(f"❌ Error completing ride: {str(e)}")
        return jsonify({'error': str(e)}), 400

@app.route('/get_rides', methods=['GET'])
def get_rides():
    """
    API endpoint for admin to fetch all completed rides dynamically
    Returns completed rides as JSON (for AJAX updates)
    """
    try:
        print(f"📊 Admin requested rides - Total completed: {len(completed_rides)}")
        return jsonify({
            'completed_rides': completed_rides,
            'active_rides': active_rides,
            'total_completed': len(completed_rides),
            'total_active': len(active_rides)
        }), 200
    except Exception as e:
        print(f"❌ Error fetching rides: {str(e)}")
        return jsonify({'error': str(e)}), 400

@app.route('/submit_feedback', methods=['POST'])
def submit_feedback():
    """
    Store customer feedback in backend list and update driver ratings
    """
    try:
        data = request.get_json()
        feedback = {
            'customer': data.get('customer', 'Customer'),
            'driver': data.get('driver', 'Driver'),
            'rating': int(data.get('rating', 0)),
            'comment': data.get('comment', ''),
            'ride_id': data.get('ride_id'),
            'timestamp': data.get('timestamp', datetime.datetime.now().isoformat())
        }
        feedback_list.append(feedback)
        save_data()  # Persist data

        # Update driver ratings after new feedback
        update_driver_ratings()

        print(f"\n📝 [FEEDBACK SUBMITTED] Ride ID: {feedback['ride_id']}")
        print(f"   Customer: {feedback['customer']} | Driver: {feedback['driver']} | Rating: {feedback['rating']}")
        print(f"   Comment: {feedback['comment']}")
        print(f"   Updated driver rating: {calculate_driver_rating(feedback['driver'])}\n")

        return jsonify({'success': True, 'feedback_count': len(feedback_list)}), 200
    except Exception as e:
        print(f"❌ Error submitting feedback: {str(e)}")
        return jsonify({'error': str(e)}), 400

@app.route('/get_feedback', methods=['GET'])
def get_feedback():
    """
    Return feedback list for admin or for a specific driver
    """
    try:
        driver_name = request.args.get('driver_name')
        if driver_name:
            filtered = [f for f in feedback_list if f['driver'] == driver_name]
        else:
            filtered = feedback_list
        print(f"📊 Feedback requested (driver={driver_name}) - Count: {len(filtered)}")
        return jsonify({'feedback': filtered, 'count': len(filtered)}), 200
    except Exception as e:
        print(f"❌ Error fetching feedback: {str(e)}")
        return jsonify({'error': str(e)}), 400

@app.route('/get_analytics', methods=['GET'])
def get_analytics():
    """
    Return comprehensive analytics for admin dashboard
    """
    try:
        analytics = get_admin_analytics()
        print(f"📊 Analytics requested - Total rides: {analytics['total_rides']}, Revenue: ${analytics['total_revenue']}")
        return jsonify(analytics), 200
    except Exception as e:
        print(f"❌ Error fetching analytics: {str(e)}")
        return jsonify({'error': str(e)}), 400

@app.route('/get_driver_ratings', methods=['GET'])
def get_driver_ratings():
    """
    Return current driver ratings for customer display
    """
    try:
        driver_ratings = []
        for driver in available_drivers:
            current_rating = calculate_driver_rating(driver['name'])
            effective_rating = current_rating if current_rating > 0 else driver['rating']
            driver_ratings.append({
                'name': driver['name'],
                'rating': round(effective_rating, 1),
                'available': driver['available']
            })
        return jsonify({'drivers': driver_ratings}), 200
    except Exception as e:
        print(f"❌ Error fetching driver ratings: {str(e)}")
        return jsonify({'error': str(e)}), 400

@app.route('/dashboard')
def dashboard():
    import pandas as pd
    import json

    df = pd.read_csv("uber.csv")
    df = df.dropna()

    # Convert datetime
    df['pickup_datetime'] = pd.to_datetime(df['pickup_datetime'])
    df['hour'] = df['pickup_datetime'].dt.hour

    # Distance calculation
    df['distance'] = ((df['pickup_latitude'] - df['dropoff_latitude'])**2 + 
                      (df['pickup_longitude'] - df['dropoff_longitude'])**2)**0.5

    # Graph 1: Trips per hour
    trips_hour = df.groupby('hour').size()

    # Graph 2: Avg fare per hour
    fare_hour = df.groupby('hour')['fare_amount'].mean()

    # Graph 3: Distance distribution
    distance_data = df['distance'].head(1000)

    # Graph 4: Fare vs distance
    fare_vs_distance = df[['distance','fare_amount']].head(1000)

    return render_template("dashboard.html",
        trips_hour_x=list(trips_hour.index),
        trips_hour_y=list(trips_hour.values),

        fare_hour_x=list(fare_hour.index),
        fare_hour_y=list(fare_hour.values),

        distance_data=list(distance_data),

        scatter_x=list(fare_vs_distance['distance']),
        scatter_y=list(fare_vs_distance['fare_amount'])
    )

if __name__ == '__main__':
    app.run(debug=True)
