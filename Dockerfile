# Use a lightweight Python base
FROM python:3.10-slim

# 1. Install FFmpeg (Crucial for your app)
RUN apt-get update && \
    apt-get install -y ffmpeg && \
    apt-get clean

# 2. Set up the app
WORKDIR /app
COPY . /app

# 3. Install Python Dependencies
RUN pip install --no-cache-dir -r requirements.txt

# 4. Run the app using Gunicorn (Production Server)
# Timeout set to 600s (10 mins) for long audio processing
CMD ["gunicorn", "app:app", "--bind", "0.0.0.0:10000", "--timeout", "600"]