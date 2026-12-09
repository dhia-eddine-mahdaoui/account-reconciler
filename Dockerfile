FROM python:3.12-slim
WORKDIR /app
COPY acctrec ./acctrec
COPY sample ./sample
EXPOSE 8080
CMD ["python", "-m", "acctrec.server", "--host", "0.0.0.0", "--port", "8080"]
