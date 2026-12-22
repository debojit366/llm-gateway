FROM node:24-slim AS frontend
WORKDIR /ui
COPY llm-gateway-ui/package*.json ./
RUN npm ci
COPY llm-gateway-ui/ ./
RUN npm run build

FROM python:3.11-slim AS backend

WORKDIR /code

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY ./requirements.txt /code/requirements.txt

RUN pip install --no-cache-dir --upgrade -r /code/requirements.txt
RUN python -m spacy download en_core_web_sm --no-cache-dir


COPY ./app /code/app

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM backend AS render
COPY --from=frontend /ui/dist /code/frontend
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-10000}\""]
