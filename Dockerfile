FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai \
    DATA_DIR=/app/data \
    ADMIN_DIR=/app/admin \
    DISPLAY_DIR=/app/display

WORKDIR /app

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn -r /app/backend/requirements.txt \
    || pip install --no-cache-dir -r /app/backend/requirements.txt

COPY backend /app/backend
COPY admin /app/admin
COPY display /app/display
COPY cli /app/cli
COPY bin /app/bin
RUN chmod +x /app/bin/homy

EXPOSE 8000

CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
