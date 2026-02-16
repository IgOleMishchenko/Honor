#!/bin/bash

echo "Starting AAMA (Atomic Accreditation Monitor Assistant) services..."

# Start the backend service
echo "Starting backend service..."
cd /workspace
uvicorn aama.main:app --host 0.0.0.0 --port 8000 --reload &

# Wait a moment for the backend to start
sleep 5

# Start the frontend service
echo "Starting frontend service..."
cd /workspace
python -m aama.frontend.app &

# Wait for both services to be running
echo "Services started. Backend available at http://localhost:8000, Frontend available at http://localhost:7860"
echo "Press Ctrl+C to stop the services."

# Keep the script running
wait