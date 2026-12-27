FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY api.py app.py mdp.py ./
COPY data ./data
COPY results ./results

ENV DASH_DEBUG=0
EXPOSE 8050

CMD ["gunicorn", "app:server", "--bind", "0.0.0.0:8050", "--timeout", "120"]