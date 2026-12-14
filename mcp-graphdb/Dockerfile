FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 app
WORKDIR /srv
COPY pyproject.toml ./
COPY mcp_graphdb ./mcp_graphdb
RUN pip install --no-cache-dir .
USER app
EXPOSE 8080
CMD ["mcp-graphdb"]
