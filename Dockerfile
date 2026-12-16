# CivicPulse Phase 1: pipeline + dashboard in one image (BRD Annexure A.1, A.2).
#
# Build:      docker build -t civicpulse .
# Rebuild the warehouse from the client's raw files (mounted, never copied in):
#             docker run --rm -v "$PWD/data:/app/data" civicpulse python -m pipeline.cli rebuild
# Dashboard:  docker run --rm -p 8501:8501 -v "$PWD/data:/app/data" civicpulse
# With no data mounted the dashboard builds a synthetic sample warehouse.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY config ./config
COPY sql ./sql
COPY pipeline ./pipeline
COPY metrics ./metrics
COPY reports ./reports
COPY dashboard ./dashboard
COPY .streamlit ./.streamlit
COPY docs ./docs
COPY tests ./tests

# Raw files and the warehouse live in /app/data, mounted at run time.
VOLUME ["/app/data"]
EXPOSE 8501
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"
CMD ["python", "-m", "streamlit", "run", "dashboard/app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
