FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libharfbuzz0b \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source files (secrets and .env are excluded via .dockerignore)
COPY . .

# Pre-extract the 28 Excel seed sheets to CSV cache (data/seed/csv/*.csv) at image build time
# so first-boot seeding uses fast low-memory pd.read_csv() instead of parsing .xlsx 28 times on 512MB RAM cloud hosts
RUN python -m scripts.export_sheets

# Run as a non-root user for container security
RUN useradd --create-home appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000
CMD ["python", "-m", "scripts.start_server"]
