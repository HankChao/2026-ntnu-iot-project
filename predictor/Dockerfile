# 衣物乾燥預測服務。build context 是 iot_server/（要用到 ../clothes_predict 的演算法核心和種子資料）：
#   docker compose --profile predict build predictor
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1 TZ=Asia/Taipei
WORKDIR /srv/predictor

# 先只裝依賴（程式改了不用重裝）
COPY clothes_predict/pyproject.toml clothes_predict/README.md /srv/clothes_predict/
COPY clothes_predict/src /srv/clothes_predict/src
COPY predictor/pyproject.toml predictor/uv.lock predictor/README.md ./
RUN mkdir -p src/predictor && touch src/predictor/__init__.py && uv sync --frozen --no-dev --no-install-project

# 種子資料（隨機森林訓練、失水量先驗用的實驗 10 場）
COPY clothes_predict/data /srv/clothes_predict/data
COPY predictor/predictor.yaml ./
# 預先用種子資料訓練好的隨機森林：第一次啟動直接用，不用先訓練
COPY predictor/models ./models
COPY predictor/src ./src
RUN uv sync --frozen --no-dev

ENV PATH=/srv/predictor/.venv/bin:$PATH
CMD ["python", "-m", "predictor", "run"]
