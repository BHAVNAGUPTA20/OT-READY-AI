FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV OTREADY_DB_PATH=/app/data/otready.db
EXPOSE 8501 8000
# Dashboard by default; for the API run: docker run -p 8000:8000 ot-ready-ai uvicorn otready.api.main:app --host 0.0.0.0
CMD ["streamlit", "run", "app/streamlit_app.py", "--server.port=8501", "--server.address=0.0.0.0"]
