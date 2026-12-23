FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/home/app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/* && useradd -m -u 1000 app
WORKDIR /home/app/service
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.14.1+cpu torchvision==0.29.1+cpu && pip check
COPY backend/ backend/
COPY frontend/static/visual_assets/ frontend/static/visual_assets/
COPY data/dataset_info.json data/
COPY server.py model_init.py manifest.json ./
ENV MALLOC_ARENA_MAX=2 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
USER app
EXPOSE 7860
CMD ["sh","-c","exec python -m uvicorn server:app --host 0.0.0.0 --port \"${PORT:-7860}\" --workers 1 --no-access-log"]
