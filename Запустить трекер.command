#!/bin/bash
# Двойной клик в Finder: запускает трекер из исходников и открывает его в браузере.
# Обычным пользователям нужен готовый образ FatLossTracker-<версия>.dmg (см. README).
cd "$(dirname "$0")" || exit 1
exec python3 app.py
