"""Проверка «живого» сервера лабораторной работы №9 (вариант 10).

Скрипт запускает ``python app.py`` отдельным процессом (внутри вызывается
``app.run(...)``), ждёт готовности сервера, проверяет страницы обычными
HTTP-запросами через библиотеку ``requests`` и в конце останавливает сервер.

Запуск:
    python check_server.py

Порт по умолчанию — 5001, его можно изменить переменной окружения
``LAB9_CHECK_PORT``. Перед запуском проверяется, что порт свободен.
"""

from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import requests

# Адрес, на котором будет поднят тестовый сервер.
HOST: str = "127.0.0.1"
PORT: int = int(os.environ.get("LAB9_CHECK_PORT", "5001"))
BASE_URL: str = f"http://{HOST}:{PORT}"

# Папка с приложением — рядом с этим скриптом.
APP_DIR: Path = Path(__file__).resolve().parent

# Результаты проверок: пары «успех, описание».
RESULTS: list[tuple[bool, str]] = []


def check(condition: bool, title: str, detail: str = "") -> None:
    """Печатает и запоминает результат одной проверки.

    :param condition: результат проверяемого условия;
    :param title: описание проверки;
    :param detail: дополнительная информация для отчёта;
    :return: ``None``.
    """
    RESULTS.append((bool(condition), title))
    mark: str = "PASS" if condition else "FAIL"
    suffix: str = f" — {detail}" if detail else ""
    print(f"[{mark}] {title}{suffix}")


def port_is_free(host: str, port: int) -> bool:
    """Проверяет, что порт свободен и его можно занять.

    :param host: адрес проверки;
    :param port: номер порта;
    :return: ``True``, если порт свободен.
    """
    # Пробуем открыть сокет на нужном порту и сразу закрываем его.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError:
            return False
    return True


def wait_until_ready(timeout: float = 25.0) -> bool:
    """Ждёт, пока сервер начнёт отвечать на запросы.

    :param timeout: сколько секунд ждать запуска;
    :return: ``True``, если сервер ответил, иначе ``False``.
    """
    # Засекаем время старта, чтобы не ждать бесконечно.
    started_at: float = time.monotonic()
    while time.monotonic() - started_at < timeout:
        try:
            # Любой ответ сервера означает, что он поднялся.
            requests.get(f"{BASE_URL}/", timeout=2)
            return True
        except requests.RequestException:
            # Сервер ещё не готов — ждём немного и пробуем снова.
            time.sleep(0.3)
    return False


def main() -> int:
    """Поднимает сервер, проверяет его по HTTP и останавливает.

    :return: код возврата: 0 — все проверки прошли, 1 — есть ошибки.
    """
    print("Проверка живого сервера лабораторной работы №9, вариант 10")
    print(f"Python: {sys.version.split()[0]}, requests: {requests.__version__}")
    print(f"Адрес: {BASE_URL}")

    # Заранее проверяем порт, чтобы не мешать другим приложениям.
    if not port_is_free(HOST, PORT):
        print(f"Порт {PORT} занят — укажите другой через LAB9_CHECK_PORT.")
        return 1
    check(True, f"Порт {PORT} свободен перед запуском")

    # Готовим окружение: порт для app.py и UTF-8 для вывода сервера.
    env: dict[str, str] = os.environ.copy()
    env["LAB9_PORT"] = str(PORT)
    env["PYTHONIOENCODING"] = "utf-8"

    # Запускаем app.py отдельным процессом — внутри выполняется app.run(...).
    process = subprocess.Popen(
        [sys.executable, "app.py"],
        cwd=str(APP_DIR),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    try:
        # Ждём, пока Flask сообщит о готовности.
        ready: bool = wait_until_ready()
        check(ready, "Сервер app.run(...) стартовал и отвечает по HTTP")

        if not ready:
            return 1

        # --- Главная страница -------------------------------------------
        index = requests.get(f"{BASE_URL}/", timeout=5)
        index_html: str = index.text
        check(index.status_code == 200, "GET / — 200", f"код: {index.status_code}")
        check("Список мест работы" in index_html, "На странице есть заголовок и шапка")
        check("ООО «ТехноСофт»" in index_html, "Демо-данные пришли из базы SQLite")
        check("7 лет 1 мес." in index_html, "Общий стаж 85 мес. показан как «7 лет 1 мес.»")

        # --- Статика ----------------------------------------------------
        svg = requests.get(f"{BASE_URL}/static/background.svg", timeout=5)
        check(svg.status_code == 200, "GET /static/background.svg — 200", f"код: {svg.status_code}")
        check(
            svg.headers.get("Content-Type", "").startswith("image/svg+xml"),
            "Фон отдаётся как image/svg+xml",
            svg.headers.get("Content-Type", ""),
        )
        css = requests.get(f"{BASE_URL}/static/style.css", timeout=5)
        check(css.status_code == 200, "GET /static/style.css — 200", f"код: {css.status_code}")

        # --- Добавление записи через форму ------------------------------
        added = requests.post(
            f"{BASE_URL}/add",
            data={"company": "ООО «Проверка»", "term": "12"},
            allow_redirects=False,
            timeout=5,
        )
        check(added.status_code == 302, "POST /add — 302 (redirect на главную)", f"код: {added.status_code}")

        after_add: str = requests.get(f"{BASE_URL}/", timeout=5).text
        check("ООО «Проверка»" in after_add, "Новая запись сохранена в базе и видна в ленте")
        check("8 лет 1 мес." in after_add, "Общий стаж пересчитан: 97 мес. → «8 лет 1 мес.»")

        # Идентификатор новой записи — первая ссылка удаления в списке.
        match = re.search(r"/delete/(\d+)", after_add)
        new_id: str = match.group(1) if match else ""
        check(bool(new_id), "В разметке есть форма удаления с идентификатором записи", f"id={new_id}")

        # --- Удаление добавленной записи, чтобы вернуть демо-состояние ---
        if new_id:
            removed = requests.post(f"{BASE_URL}/delete/{new_id}", allow_redirects=False, timeout=5)
            check(
                removed.status_code == 302,
                f"POST /delete/{new_id} — 302",
                f"код: {removed.status_code}",
            )
            after_delete: str = requests.get(f"{BASE_URL}/", timeout=5).text
            check("ООО «Проверка»" not in after_delete, "Запись удалена из базы")
            check("7 лет 1 мес." in after_delete, "Общий стаж снова 85 мес.")

        # --- Страница «О работе» ----------------------------------------
        about = requests.get(f"{BASE_URL}/about", timeout=5)
        check(about.status_code == 200, "GET /about — 200", f"код: {about.status_code}")
        check("Вариант 10" in about.text, "На странице «О работе» указан вариант 10")
    finally:
        # Останавливаем сервер и забираем его журнал.
        process.terminate()
        try:
            server_log: str = process.communicate(timeout=10)[0] or ""
        except subprocess.TimeoutExpired:
            # Если процесс не завершился сам, снимаем его принудительно.
            process.kill()
            server_log = process.communicate()[0] or ""

    print()
    print("--- Журнал запущенного сервера " + "-" * 30)
    # Показываем только значимые строки журнала, чтобы отчёт был читаемым.
    for line in server_log.splitlines():
        if any(word in line for word in ("Serving Flask", "Running on", "127.0.0.1", "WARNING", "Error")):
            print(line)
    print(f"Сервер остановлен, код завершения процесса: {process.returncode}")

    # ------------------------------------------------------------------
    # Итоги
    # ------------------------------------------------------------------
    passed: int = sum(1 for ok, _ in RESULTS if ok)
    failed: int = len(RESULTS) - passed
    print()
    print("=" * 62)
    print(f"Итого проверок: {len(RESULTS)} | пройдено: {passed} | провалено: {failed}")
    if failed:
        print("Проваленные проверки:")
        for ok, title in RESULTS:
            if not ok:
                print(f"  · {title}")
        return 1

    print("Результат: сервер поднимается, страницы и формы работают.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
