#!/bin/bash

# Sanal ortamı kontrol et
if [ ! -d "venv" ]; then
    echo "Sanal ortam (venv) bulunamadı. Lütfen önce venv oluşturun ve paketleri yükleyin."
    exit 1
fi

# Uygulamayı çalıştır
echo "Uygulama başlatılıyor (FastAPI)..."
./venv/bin/python3 -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
