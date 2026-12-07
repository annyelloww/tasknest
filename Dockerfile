FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --system --uid 10001 tasknest \
    && mkdir /data \
    && chown tasknest /data
COPY app.py .
ENV TASKNEST_DB=/data/tasknest.db PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER tasknest
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
