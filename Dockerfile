# PyTorch is used only to export/check the original trained weights at build time.
FROM python:3.11-slim AS modelbuilder
WORKDIR /app
ENV OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
RUN pip install --no-cache-dir torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir 'torch==2.6.0' 'torchvision==0.21.0' 'numpy==1.26.4' 'segmentation-models-pytorch==0.5.0' 'onnx==1.17.0' 'onnxruntime==1.20.1' 'torchxrayvision==1.5.7'
COPY models/ models/
COPY results/names.json results/names.json
COPY export_onnx.py .
RUN MEDSEG_ONNX_DIR=/exported python -u export_onnx.py

# Small runtime never installs torch, torchvision, or TotalSegmentator.
FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY requirements-cloud.txt .
RUN pip install --no-cache-dir -r requirements-cloud.txt && pip check
COPY . .
COPY --from=modelbuilder /exported /app/onnx-models
ENV MEDSEG_DATA=/data MEDSEG_ONNX_DIR=/app/onnx-models OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
EXPOSE 8000
CMD ["python","-m","uvicorn","app:app","--host","0.0.0.0","--port","8000"]
