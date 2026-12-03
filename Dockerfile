ARG PYTHON_IMAGE=python:3.11-slim-trixie
FROM ${PYTHON_IMAGE} AS base
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

FROM base AS ocr
ARG DEBIAN_MIRROR=https://deb.debian.org
RUN sed -i "s|https://deb.debian.org/debian$|${DEBIAN_MIRROR}/debian|" /etc/apt/sources.list.d/debian.sources \
    && apt-get update && apt-get install -y --no-install-recommends libgomp1 libglib2.0-0 libgl1 \
    && rm -rf /var/lib/apt/lists/*
ARG PIP_INDEX_URL=https://pypi.org/simple
RUN --mount=type=cache,target=/root/.cache/pip pip install --timeout 150 \
    paddlepaddle==3.3.1 'paddleocr[doc-parser]==3.7.0' fastapi uvicorn
COPY ocr_service.py model_cache.py ./
CMD ["uvicorn", "ocr_service:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

FROM base AS web
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr-chi-sim tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
ENV TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata ICF_DATA=/data ICF_HOST=0.0.0.0
COPY requirements.txt .
ARG PIP_INDEX_URL=https://pypi.org/simple
RUN --mount=type=cache,target=/root/.cache/pip pip install --timeout 150 -r requirements.txt
COPY app.py writing.py documents.py paddle_client.py ./
COPY static/ static/
CMD ["python", "app.py"]
