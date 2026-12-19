FROM python:3.12.8-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir fastapi==0.115.6 "uvicorn[standard]==0.34.0" \
 && useradd --create-home --uid 10001 stub
WORKDIR /srv
COPY stub_calendar ./stub_calendar
USER stub
EXPOSE 9000
CMD ["uvicorn", "stub_calendar.main:app", "--host", "0.0.0.0", "--port", "9000"]
