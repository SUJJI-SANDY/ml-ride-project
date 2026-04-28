import pandas as pd
import numpy as np
from sklearn.model_selection import train_test_split
from sklearn.linear_model import LinearRegression
import pickle
from math import radians, sin, cos, sqrt, atan2

# Load dataset
df = pd.read_csv("uber.csv")

# Drop nulls
df = df.dropna()

# Convert datetime
df['pickup_datetime'] = pd.to_datetime(df['pickup_datetime'])

# Extract hour
df['hour'] = df['pickup_datetime'].dt.hour

# ✅ Haversine Distance
def calculate_distance(lat1, lon1, lat2, lon2):
    R = 6371
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat/2)**2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon/2)**2
    c = 2 * atan2(sqrt(a), sqrt(1-a))
    return R * c

df['distance'] = calculate_distance(
    df['pickup_latitude'], df['pickup_longitude'],
    df['dropoff_latitude'], df['dropoff_longitude']
)

# 🔥 REMOVE OUTLIERS (VERY IMPORTANT)
df = df[(df['fare_amount'] > 10) & (df['fare_amount'] < 500)]
df = df[(df['distance'] > 0.5) & (df['distance'] < 50)]

# Features
X = df[['hour', 'distance']]
y = df['fare_amount']

# Train model
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2)

model = LinearRegression()
model.fit(X_train, y_train)

# Save model
pickle.dump(model, open('model.pkl', 'wb'))

print("✅ Clean model trained successfully!")