FROM moroz-fara-backend:90cb0c1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg     && rm -rf /var/lib/apt/lists/*
COPY backend/base/crm/chat_max_bot/strategies/strategy.py /app/backend/base/crm/chat_max_bot/strategies/strategy.py
COPY backend/base/crm/chat_telegram/strategies/strategy.py /app/backend/base/crm/chat_telegram/strategies/strategy.py
COPY backend/base/crm/chat/models/chat_external_message.py /app/backend/base/crm/chat/models/chat_external_message.py
COPY backend/base/crm/chat/routers/webhook.py /app/backend/base/crm/chat/routers/webhook.py
COPY backend/base/crm/chat/strategies/strategy.py /app/backend/base/crm/chat/strategies/strategy.py
COPY backend/base/crm/attachments/models/attachments.py /app/backend/base/crm/attachments/models/attachments.py
COPY backend/base/crm/attachments/routers/attachments.py /app/backend/base/crm/attachments/routers/attachments.py
COPY backend/base/crm/chat/models/chat.py /app/backend/base/crm/chat/models/chat.py
COPY backend/base/crm/chat/models/chat_external_chat.py /app/backend/base/crm/chat/models/chat_external_chat.py
COPY backend/base/crm/chat/models/chat_message.py /app/backend/base/crm/chat/models/chat_message.py
COPY backend/base/crm/chat/recordings.py /app/backend/base/crm/chat/recordings.py
COPY backend/base/crm/chat/routers/chats.py /app/backend/base/crm/chat/routers/chats.py
COPY backend/base/crm/chat/routers/messages.py /app/backend/base/crm/chat/routers/messages.py
COPY backend/base/crm/chat/schemas/chat.py /app/backend/base/crm/chat/schemas/chat.py
COPY backend/base/crm/chat_max_bot/strategies/adapter.py /app/backend/base/crm/chat_max_bot/strategies/adapter.py
COPY backend/base/crm/chat_phone/models/call.py /app/backend/base/crm/chat_phone/models/call.py
COPY backend/base/crm/chat_telegram/strategies/adapter.py /app/backend/base/crm/chat_telegram/strategies/adapter.py
COPY backend/project_setup.py /app/backend/project_setup.py
COPY backend/base/crm/moroz_letters/ /app/backend/base/crm/moroz_letters/
COPY backend/base/crm/moroz_orders/ /app/backend/base/crm/moroz_orders/
COPY backend/base/crm/video_generation/ /app/backend/base/crm/video_generation/
COPY backend/base/crm/video_minimax/ /app/backend/base/crm/video_minimax/
COPY backend/base/crm/video_kling/ /app/backend/base/crm/video_kling/
