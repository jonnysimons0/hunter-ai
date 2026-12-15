FROM python:3.12-slim
WORKDIR /app
COPY hunter.py dashboard.html ./
ENV HOST=0.0.0.0 PORT=8080 DATA_DIR=/data PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python", "hunter.py"]
