
FROM mcr.microsoft.com/playwright/python:v1.66.0-noble

RUN python -m pip install --no-cache-dir playwright==1.66.0

WORKDIR /workspace

COPY docker/browser/browser_service.py /opt/handover/browser_service.py

CMD ["python", "/opt/handover/browser_service.py"]
