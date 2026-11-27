# Small official Python image
FROM python:3.12-slim

# All app files live in /app inside the container
WORKDIR /app

# Install dependencies first (Docker caches this step)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the rest of the project (app.py, templates/, ...)
COPY . .

# Make sure the data folder exists for the JSON state file
RUN mkdir -p /app/data

EXPOSE 5000

# Start the Flask server
CMD ["python", "app.py"]