FROM python:3.12-slim

WORKDIR /app

# Сначала ставим библиотеки (так Docker кэширует этот шаг)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Потом копируем код
COPY app.py .

CMD ["python", "app.py"]
