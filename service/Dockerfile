FROM public.ecr.aws/lambda/python:3.13
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
COPY requirements.txt .
RUN pip install --only-binary=:all: --no-cache-dir -r requirements.txt
COPY model.py optimize.py SILERO-LICENSE.txt ./
RUN python model.py && python optimize.py && python -c "import av, onnx_asr, cbor2"
COPY common/ common/
COPY api/ api/
COPY worker/ worker/
CMD ["worker.bootstrap.handle"]
