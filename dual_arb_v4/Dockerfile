FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m -u 10001 bot
COPY . .
RUN mkdir -p /app/data && chown -R bot:bot /app
USER bot
ENV DATABASE_PATH=/app/data/arb.sqlite3 HOST=0.0.0.0 PORT=8000
EXPOSE 8000
CMD ["python", "run.py"]
