#!/usr/bin/env python3
"""Fat Loss Tracker как отдельное приложение macOS.

Запускает тот же локальный сервер, что и app.py, на свободном порту 127.0.0.1
и показывает интерфейс в собственном окне (системный WebKit через pywebview).
Из этого файла PyInstaller собирает «Fat Loss Tracker.app» — см. packaging/build.sh.
"""
from __future__ import annotations

import json
import sys
import threading
import urllib.request

import app as server
from flt import __version__, store

RU = {
    "global.quitConfirmation": "Закрыть Fat Loss Tracker?",
    "global.ok": "ОК",
    "global.quit": "Завершить",
    "global.cancel": "Отмена",
    "global.saveFile": "Сохранить файл",
    "cocoa.menu.about": "О программе",
    "cocoa.menu.services": "Службы",
    "cocoa.menu.view": "Вид",
    "cocoa.menu.edit": "Правка",
    "cocoa.menu.hide": "Скрыть",
    "cocoa.menu.hideOthers": "Скрыть остальные",
    "cocoa.menu.showAll": "Показать все",
    "cocoa.menu.quit": "Завершить",
    "cocoa.menu.fullscreen": "Перейти в полноэкранный режим",
    "cocoa.menu.cut": "Вырезать",
    "cocoa.menu.copy": "Скопировать",
    "cocoa.menu.paste": "Вставить",
    "cocoa.menu.selectAll": "Выбрать все",
}


def start_server() -> str:
    srv = server.make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}/"


def selftest() -> int:
    """Проверка сборки без окна: ресурсы на месте, сервер отвечает."""
    url = start_server()
    page = urllib.request.urlopen(url, timeout=5).read().decode("utf-8")
    state = json.load(urllib.request.urlopen(url + "api/state", timeout=5))
    ok = "<title>" in page and state.get("version") == __version__
    print(f"selftest {'OK' if ok else 'FAILED'}: версия {state.get('version')}, "
          f"страница {len(page)} симв., данные: {store.DATA}")
    return 0 if ok else 1


def main() -> int:
    if "--selftest" in sys.argv:
        return selftest()
    import webview

    url = start_server()
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.create_window("Fat Loss Tracker", url, width=1320, height=900, min_size=(980, 640),
                          text_select=True, background_color="#f4f5f7")
    webview.start(localization=RU)
    return 0


if __name__ == "__main__":
    sys.exit(main())
