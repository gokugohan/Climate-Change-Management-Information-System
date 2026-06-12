FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# GeoDjango native dependencies (GDAL / GEOS / PROJ)
# + WeasyPrint PDF rendering (Pango / GDK-PixBuf / fonts)
RUN apt-get update && apt-get install -y --no-install-recommends \
        binutils \
        libproj-dev \
        gdal-bin \
        libgdal-dev \
        postgresql-client \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        libgdk-pixbuf-2.0-0 \
        shared-mime-info \
        fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Collect static files during build phase (baked into the image)
RUN python manage.py collectstatic --noinput

EXPOSE 8000

# Run migrations at container startup before starting gunicorn
CMD python manage.py migrate --noinput && gunicorn ccmis.wsgi:application --bind 0.0.0.0:${PORT:-8000}

