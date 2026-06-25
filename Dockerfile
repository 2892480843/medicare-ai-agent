# 循证明鉴 backend image (API + Celery worker share this image).
# Build context = repo root (needs mvp/ + 测试数据/). Repo layout is preserved
# under /repo so batch.py's golden-CSV path (parents[3]/测试数据) resolves.
FROM python:3.11-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /repo/mvp

# dependency layer (cached unless requirements change)
COPY mvp/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

# application code + golden dataset
COPY mvp /repo/mvp
COPY 测试数据 /repo/测试数据

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=5 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health').status==200 else 1)"

# default = API server; the worker service overrides `command:` in compose
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
