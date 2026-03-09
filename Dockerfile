FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /service

COPY src/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY . /service

EXPOSE 8095

CMD ["uvicorn", "src.app.main:app", "--host", "0.0.0.0", "--port", "8095"]
