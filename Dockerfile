# syntax=docker/dockerfile:1
FROM python:3.12-slim

# Системні залежності для google-api-python-client (ssl, gcc не потрібен)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Встановлюємо залежності (припускаю, що у вас requirements.txt)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Копіюємо код
COPY app ./app

# Експонуємо порт
EXPOSE 8000

# Запуск через uvicorn
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
