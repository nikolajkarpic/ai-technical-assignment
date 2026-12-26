# The API and the chat in the terminal. No secrets in here: they are passed in at the start.
FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY deploy/start.sh /start.sh
COPY bigquery_runner.py executives.toml ./
COPY prompts prompts
COPY golden_bucket golden_bucket
COPY evals evals
COPY assistant assistant
ENTRYPOINT ["sh", "/start.sh"]
CMD ["python", "-m", "assistant"]
