"""Проверка приложения лабораторной работы №9 (вариант 10) без реального сервера.

Скрипт создаёт приложение на временной базе SQLite и обращается к нему через
``app.test_client()``: проверяются коды ответов, содержимое HTML, работа форм
(POST /add, POST /delete, POST /clear) и фактическое состояние базы данных.

Запуск:
    python check_app.py

Скрипт печатает отчёт по каждой проверке и завершается с кодом 1,
если хотя бы одна проверка не прошла.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from app import Job, create_app, db

# Список результатов: пары «проверка пройдена, описание проверки».
RESULTS: list[tuple[bool, str]] = []


def check(condition: bool, title: str, detail: str = "") -> None:
    """Записывает и печатает результат одной проверки.

    :param condition: истинность проверяемого утверждения;
    :param title: короткое описание проверки;
    :param detail: дополнительные сведения (значения, коды ответов);
    :return: ``None``.
    """
    # Запоминаем результат, чтобы в конце посчитать статистику.
    RESULTS.append((bool(condition), title))

    # Печатаем отметку PASS/FAIL и пояснение к проверке.
    mark: str = "PASS" if condition else "FAIL"
    suffix: str = f" — {detail}" if detail else ""
    print(f"[{mark}] {title}{suffix}")


def section(title: str) -> None:
    """Печатает заголовок раздела отчёта.

    :param title: название раздела;
    :return: ``None``.
    """
    print()
    print(f"--- {title} " + "-" * max(0, 58 - len(title)))


def main() -> int:
    """Выполняет все проверки приложения.

    :return: код возврата процесса: 0 — всё прошло, 1 — есть ошибки.
    """
    print("Проверка лабораторной работы №9, вариант 10 (Flask test_client)")
    print(f"Python: {sys.version.split()[0]}")
    print(f"Файл приложения: {Path(__file__).with_name('app.py')}")

    # Временная папка: база теста не пересекается с рабочей instance/work_jobs.db.
    with tempfile.TemporaryDirectory(prefix="lab9-check-") as tmp_dir:
        db_path: Path = Path(tmp_dir) / "check.db"
        database_uri: str = f"sqlite:///{db_path.as_posix()}"

        # Создаём приложение с тестовой конфигурацией и своей базой.
        app = create_app(
            {
                "TESTING": True,
                "SQLALCHEMY_DATABASE_URI": database_uri,
                "SECRET_KEY": "check-secret",
            }
        )
        print(f"Тестовая БД: {db_path}")

        client = app.test_client()

        # ------------------------------------------------------------------
        section("1. Создание таблиц и демо-данные")
        # ------------------------------------------------------------------
        with app.app_context():
            # Проверяем, что таблица jobs создана и содержит нужные поля.
            columns: list[str] = list(Job.__table__.columns.keys())
            check(
                "company" in columns and "term" in columns,
                "В таблице jobs есть поля company и term",
                f"поля: {columns}",
            )

            # Смотрим, сколько строк создала функция seed_demo_data().
            jobs_count: int = db.session.scalar(
                db.select(db.func.count()).select_from(Job)
            ) or 0
            check(jobs_count == 4, "Демо-данные заполнены при старте", f"записей: {jobs_count}")

            # Сумма сроков демо-набора должна быть равна 85 месяцам.
            total_months: int = db.session.scalar(
                db.select(db.func.coalesce(db.func.sum(Job.term), 0))
            ) or 0
            check(total_months == 85, "Сумма term демо-набора = 85", f"SUM(term) = {total_months}")

        # ------------------------------------------------------------------
        section("2. GET / — главная страница")
        # ------------------------------------------------------------------
        response = client.get("/")
        html: str = response.get_data(as_text=True)
        check(response.status_code == 200, "GET / возвращает 200", f"код: {response.status_code}")
        check(
            response.headers["Content-Type"].startswith("text/html"),
            "GET / отдаёт HTML",
            response.headers["Content-Type"],
        )
        check("Список мест работы" in html, "В шапке есть заголовок «Список мест работы»")
        check("site-header" in html, "Шапка сайта отрисована (class=site-header)")
        check("background.svg" in html or "style.css" in html, "Подключён файл стилей с фоном")
        check("ООО «ТехноСофт»" in html, "В ленте есть демо-запись «ООО «ТехноСофт»»")
        check("7 лет 1 мес." in html, "Общий стаж показан как «7 лет 1 мес.»")
        check("всего 85 мес." in html, "Показана сумма в месяцах «всего 85 мес.»")
        check(">4<" in html, "Количество мест работы = 4")

        # ------------------------------------------------------------------
        section("3. Статика и служебные страницы")
        # ------------------------------------------------------------------
        css = client.get("/static/style.css")
        check(css.status_code == 200, "GET /static/style.css — 200", f"код: {css.status_code}")
        check("background.svg" in css.get_data(as_text=True), "CSS ссылается на фоновый рисунок")

        svg = client.get("/static/background.svg")
        check(svg.status_code == 200, "GET /static/background.svg — 200", f"код: {svg.status_code}")
        check(
            "<svg" in svg.get_data(as_text=True),
            "Фоновый файл является SVG-рисунком",
        )

        js = client.get("/static/main.js")
        check(js.status_code == 200, "GET /static/main.js — 200", f"код: {js.status_code}")

        about = client.get("/about")
        check(about.status_code == 200, "GET /about — 200", f"код: {about.status_code}")
        check("Вариант 10" in about.get_data(as_text=True), "На странице «О работе» указан вариант")

        missing = client.get("/no-such-page")
        check(missing.status_code == 404, "Несуществующая страница — 404", f"код: {missing.status_code}")

        # ------------------------------------------------------------------
        section("4. POST /add — добавление места работы")
        # ------------------------------------------------------------------
        added = client.post("/add", data={"company": "ООО «Вектор»", "term": "14"})
        check(added.status_code == 302, "POST /add возвращает 302 (redirect)", f"код: {added.status_code}")
        check(
            added.headers["Location"].endswith("/"),
            "POST /add перенаправляет на главную",
            added.headers["Location"],
        )

        page = client.get("/")
        page_html: str = page.get_data(as_text=True)
        check("ООО «Вектор»" in page_html, "Новая запись видна в ленте")
        check("8 лет 3 мес." in page_html, "Общий стаж пересчитан: 99 мес. → «8 лет 3 мес.»")
        check(">5<" in page_html, "Количество мест работы стало 5")

        with app.app_context():
            new_count: int = db.session.scalar(
                db.select(db.func.count()).select_from(Job)
            ) or 0
            check(new_count == 5, "В базе действительно 5 записей", f"записей: {new_count}")
            saved = db.session.scalar(db.select(Job).where(Job.company == "ООО «Вектор»"))
            check(
                saved is not None and saved.term == 14,
                "Запись сохранена с полем term = 14",
                f"term: {saved.term if saved else 'нет записи'}",
            )

        # ------------------------------------------------------------------
        section("5. Валидация формы")
        # ------------------------------------------------------------------
        empty = client.post("/add", data={"company": "   ", "term": "12"}, follow_redirects=True)
        empty_html: str = empty.get_data(as_text=True)
        check(empty.status_code == 200, "Пустое наименование: ответ 200 после редиректа")
        check("Укажите наименование места работы" in empty_html, "Показана ошибка про пустое наименование")

        bad_number = client.post("/add", data={"company": "Ромашка", "term": "abc"}, follow_redirects=True)
        check(
            "должен быть целым числом" in bad_number.get_data(as_text=True),
            "Срок «abc» отклонён с сообщением об ошибке",
        )

        zero = client.post("/add", data={"company": "Ромашка", "term": "0"}, follow_redirects=True)
        check(
            "должен быть больше нуля" in zero.get_data(as_text=True),
            "Срок «0» отклонён с сообщением об ошибке",
        )

        with app.app_context():
            after_invalid: int = db.session.scalar(
                db.select(db.func.count()).select_from(Job)
            ) or 0
        check(after_invalid == 5, "Невалидные данные не попали в базу", f"записей: {after_invalid}")

        # ------------------------------------------------------------------
        section("6. Экранирование HTML (XSS)")
        # ------------------------------------------------------------------
        raw_company: str = "<script>alert(1)</script>"
        client.post("/add", data={"company": raw_company, "term": "1"})
        xss_html: str = client.get("/").get_data(as_text=True)
        check("<script>alert(1)</script>" not in xss_html, "Опасный текст не вставлен как разметка")
        check("&lt;script&gt;alert(1)&lt;/script&gt;" in xss_html, "Текст экранирован в HTML")

        # Удаляем тестовую запись, чтобы не мешать дальнейшим проверкам.
        with app.app_context():
            xss_job: Job | None = db.session.scalar(
                db.select(Job).where(Job.company == raw_company)
            )
            xss_id: int = xss_job.id if xss_job else -1
        removed = client.post(f"/delete/{xss_id}")
        check(removed.status_code == 302, "POST /delete/<id> возвращает 302", f"код: {removed.status_code}")

        with app.app_context():
            job_after_delete = db.session.get(Job, xss_id)
        check(job_after_delete is None, "Запись действительно удалена из базы")

        # ------------------------------------------------------------------
        section("7. Удаление несуществующей записи и запрещённые методы")
        # ------------------------------------------------------------------
        missing_delete = client.post("/delete/999999", follow_redirects=True)
        check(
            "Запись не найдена" in missing_delete.get_data(as_text=True),
            "Сообщение о ненайденной записи показано",
        )
        check(client.get("/add").status_code == 405, "GET /add запрещён (405)")
        check(client.get("/clear").status_code == 405, "GET /clear запрещён (405)")

        # ------------------------------------------------------------------
        section("8. POST /clear — очистка ленты кнопкой Clear")
        # ------------------------------------------------------------------
        cleared = client.post("/clear", follow_redirects=True)
        cleared_html: str = cleared.get_data(as_text=True)
        check(cleared.status_code == 200, "POST /clear: ответ 200 после редиректа")
        check("Лента очищена" in cleared_html, "Показано сообщение об очистке")
        check("Пока ни одного места работы нет" in cleared_html, "Показано пустое состояние ленты")

        with app.app_context():
            final_count: int = db.session.scalar(
                db.select(db.func.count()).select_from(Job)
            ) or 0
        check(final_count == 0, "Таблица jobs пуста после очистки", f"записей: {final_count}")

        # После очистки форма должна снова работать — добавляем запись заново.
        reused = client.post("/add", data={"company": "ИП Смирнов", "term": "36"}, follow_redirects=True)
        reused_html: str = reused.get_data(as_text=True)
        check("ИП Смирнов" in reused_html, "После очистки можно добавить новую запись")
        check("3 года" in reused_html, "Стаж 36 мес. показан как «3 года»")

        # Закрываем сессию и пул соединений: на Windows открытый файл SQLite
        # не даёт удалить временную папку после окончания проверок.
        with app.app_context():
            db.session.remove()
            db.engine.dispose()

    # ----------------------------------------------------------------------
    # Итоговая статистика
    # ----------------------------------------------------------------------
    passed: int = sum(1 for ok, _ in RESULTS if ok)
    failed: int = len(RESULTS) - passed

    print()
    print("=" * 62)
    print(f"Итого проверок: {len(RESULTS)} | пройдено: {passed} | провалено: {failed}")

    # Перечисляем упавшие проверки, если они есть.
    if failed:
        print("Проваленные проверки:")
        for ok, title in RESULTS:
            if not ok:
                print(f"  · {title}")
        return 1

    print("Результат: все проверки пройдены.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
