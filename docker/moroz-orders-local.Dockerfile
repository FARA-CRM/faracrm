FROM moroz-fara-backend:90cb0c1
COPY backend/base/crm/chat/strategies/strategy.py /app/backend/base/crm/chat/strategies/strategy.py
COPY backend/project_setup.py /app/backend/project_setup.py
COPY backend/base/crm/moroz_orders/ /app/backend/base/crm/moroz_orders/
