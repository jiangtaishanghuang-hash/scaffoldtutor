# 后端镜像：只跑 uvicorn（sqlite 与进程内缓存的单实例形态）
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DB_PATH=/data/app.db

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# 只带运行期需要的目录（测试、web、文档不进镜像）
COPY api ./api
COPY agents ./agents
COPY assessments ./assessments
COPY context ./context
COPY core ./core
COPY curriculum ./curriculum
COPY evaluations ./evaluations
COPY gate ./gate
COPY infra ./infra
COPY lightweight ./lightweight
COPY mastery ./mastery
COPY plan ./plan
COPY pathplan ./pathplan
COPY plan_version ./plan_version
COPY progress ./progress
COPY reports ./reports
COPY scheduler ./scheduler
COPY submissions ./submissions
COPY models.py ./models.py
COPY workflows ./workflows
COPY skills ./skills
COPY config ./config

RUN mkdir -p /data /app/logs

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status==200 else 1)"

# sqlite 单文件 + 进程内 LRU 缓存 → worker 必须为 1
CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
