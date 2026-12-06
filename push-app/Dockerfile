FROM python:3.12-slim
WORKDIR /app
COPY pushapp /app/pushapp
ENV PYTHONUNBUFFERED=1 TZ=Asia/Kolkata PUSH_CONFIG=/config/config.json PUSH_PORT=8097
USER 99:100
EXPOSE 8097
CMD ["python", "-m", "pushapp.server"]
