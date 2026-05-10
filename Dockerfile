FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV LINGYI_ACTIVATION_AUTO_APP=0

WORKDIR /app

COPY requirements-activation.txt /app/requirements-activation.txt
RUN pip install --no-cache-dir -r /app/requirements-activation.txt

COPY src /app/src

EXPOSE 18743

CMD ["python", "-m", "uvicorn", "src.licensing.activation_server:create_app", "--factory", "--host", "0.0.0.0", "--port", "18743"]
