# Brewed — Livelihoods & Small Business

Verification-first, double-opt-in 15-minute coffee-chat matching for small-business
owners, creators, students and early-career talent in India.

## Run with Docker
docker compose up --build
Then open http://localhost:5000

## Run with Python
pip install Flask==3.0.3
python app.py
Then open http://localhost:5000

## Notes
- No API key needed. Without one, the app shows "Key not set — running local demo mode".
- Verification is simulated in this prototype (a real launch would add phone OTP and ID checks).
- Data is saved to data/brewed_state.json.