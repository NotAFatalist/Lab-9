"""Лабораторная работа №9. Создание веб-приложений на Flask.

Вариант 10. Список мест работы с указанием общего стажа.

Что реализовано:
    * приложение Flask + Flask-SQLAlchemy с базой SQLite;
    * модель ``Job`` (``company`` — наименование места работы,
      ``term`` — срок работы в месяцах) и таблица ``jobs``;
    * создание таблиц при старте приложения (``db.create_all()``)
      и заполнение демонстрационными данными, если таблица пуста;
    * главная страница с формой добавления места работы (POST /add),
      лентой записей, общим стажем (сумма сроков в месяцах,
      перевод в «лет и месяцев») и средней длительностью работы;
    * очистка ленты кнопкой «Clear» (POST /clear) — дополнительное задание
      из README.md;
    * удаление отдельной записи (POST /delete/<job_id>);
    * информационная страница «О работе» (GET /about);
    * оформление: общий шаблон с шапкой, фоновый рисунок static/background.svg,
      таблица стилей static/style.css.

Как запускать:
    python app.py                       # сервер на http://127.0.0.1:5000
    flask --app app run --port 5001     # вариант запуска через Flask CLI

Переменные окружения:
    LAB9_SECRET_KEY — секретный ключ Flask (нужен для flash-сообщений);
    LAB9_PORT       — порт для запуска через ``python app.py``.
"""

from __future__ import annotations

import os
from typing import Final

from flask import Blueprint, Flask, Response, flash, redirect, render_template, request, url_for
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import Mapped, mapped_column

# ---------------------------------------------------------------------------
# Расширение и модель данных
# ---------------------------------------------------------------------------

# Экземпляр расширения создаётся без приложения и привязывается к нему
# в фабрике create_app() — так приложение проще тестировать.
db: Final[SQLAlchemy] = SQLAlchemy()

# Демонстрационные записи: пары «наименование места работы, срок в месяцах».
DEMO_JOBS: Final[tuple[tuple[str, int], ...]] = (
    ("ООО «ТехноСофт»", 18),
    ("АО «Северные сети»", 24),
    ("ИП Кузнецов А. В.", 7),
    ("ПАО «Ромашка»", 36),
)

# Максимально допустимый срок работы в месяцах (60 лет) — защита от опечаток.
MAX_TERM_MONTHS: Final[int] = 720

# Максимальная длина наименования места работы (совпадает с размером в БД).
MAX_COMPANY_LENGTH: Final[int] = 200


class Job(db.Model):
    """Место работы (одна запись ленты).

    Поля варианта 10:
        id      — первичный ключ, служебное поле;
        company — наименование места работы (строка до 200 символов);
        term    — срок работы в месяцах (положительное целое число).
    """

    # Имя таблицы в базе данных задаём явно, чтобы оно не зависело от класса.
    __tablename__ = "jobs"

    # Суррогатный первичный ключ: уникальный идентификатор записи.
    id: Mapped[int] = mapped_column(primary_key=True)

    # Наименование места работы — обязательная строка ограниченной длины.
    company: Mapped[str] = mapped_column(db.String(MAX_COMPANY_LENGTH), nullable=False)

    # Срок работы в месяцах — обязательное целое число.
    term: Mapped[int] = mapped_column(db.Integer, nullable=False)

    def __repr__(self) -> str:
        """Возвращает удобное для отладки текстовое представление записи."""
        return f"Job(id={self.id!r}, company={self.company!r}, term={self.term!r})"


# ---------------------------------------------------------------------------
# Вспомогательные функции
# ---------------------------------------------------------------------------


def plural_ru(value: int, one: str, few: str, many: str) -> str:
    """Выбирает правильную форму русского существительного после числа.

    :param value: число, с которым согласуется существительное;
    :param one: форма для чисел, оканчивающихся на 1 (1 год, 21 год);
    :param few: форма для чисел, оканчивающихся на 2–4 (2 года, 24 года);
    :param many: форма для остальных чисел (5 лет, 11 лет, 30 лет).
    """
    # Отдельно обрабатываем «подростковые» окончания 11–14: всегда «лет».
    remainder_100: int = value % 100
    if 11 <= remainder_100 <= 19:
        return many

    # Дальше смотрим только на последнюю цифру числа.
    remainder_10: int = value % 10
    if remainder_10 == 1:
        return one
    if 2 <= remainder_10 <= 4:
        return few
    return many


def format_experience(total_months: int) -> str:
    """Переводит суммарный срок в месяцах в человекочитаемую строку.

    Например, 85 месяцев превращаются в «7 лет 1 мес.», а 11 — в «11 мес.».

    :param total_months: общий стаж в месяцах (может быть нулём);
    :return: строка вида «N лет M мес.» или «9 мес.» для стажа меньше года.
    """
    # Отрицательный стаж невозможен, но на всякий случай приводим к нулю.
    total: int = max(int(total_months), 0)

    # Делим месяцы на полные годы и остаток.
    years: int = total // 12
    months: int = total % 12

    # Стаж меньше года показываем только в месяцах.
    if years == 0:
        return f"{months} мес."

    # Склоняем слово «год» по правилам русского языка.
    year_text: str = f"{years} {plural_ru(years, 'год', 'года', 'лет')}"

    # Если остаток по месяцам нулевой, показываем только годы.
    if months == 0:
        return year_text

    # Иначе добавляем остаток месяцев с правильным окончанием.
    return f"{year_text} {months} мес."


def seed_demo_data() -> None:
    """Заполняет таблицу демонстрационными данными, если она пуста.

    Функция рассчитана на вызов внутри контекста приложения, поэтому
    в ней можно пользоваться ``db.session``.

    :return: ``None``; записи добавляются напрямую в базу.
    """
    # Считаем, сколько записей уже есть в таблице.
    existing: int = db.session.scalar(db.select(db.func.count()).select_from(Job)) or 0

    # Если лента не пуста, ничего не меняем — данные пользователя не трогаем.
    if existing > 0:
        return

    # Добавляем демо-записи и сохраняем изменения одной транзакцией.
    for company, term in DEMO_JOBS:
        db.session.add(Job(company=company, term=term))
    db.session.commit()


# ---------------------------------------------------------------------------
# Голубая схема маршрутов
# ---------------------------------------------------------------------------

# Голубая схема (blueprint) позволяет держать маршруты отдельно от фабрики
# и ссылаться на них как на ``jobs.index``, ``jobs.add_job`` и т. п.
bp: Final[Blueprint] = Blueprint("jobs", __name__)


@bp.get("/")
def index() -> str:
    """Главная страница: форма добавления и лента мест работы с итогами.

    :return: отрендеренный шаблон ``jobs.html``.
    """
    # Забираем все записи, начиная с последней добавленной.
    jobs: list[Job] = list(
        db.session.scalars(db.select(Job).order_by(Job.id.desc())).all()
    )

    # Суммарный стаж считаем средствами самой СУБД: SUM(term).
    total_months: int = db.session.scalar(
        db.select(db.func.coalesce(db.func.sum(Job.term), 0))
    ) or 0

    # Количество записей тоже получаем запросом к базе (COUNT(*)).
    jobs_count: int = db.session.scalar(db.select(db.func.count()).select_from(Job)) or 0

    # Средний срок работы нужен для карточки статистики; при нуле записей — 0.
    average_months: float = round(total_months / jobs_count, 1) if jobs_count else 0.0

    # Максимальный срок нужен, чтобы нарисовать относительные полоски в списке.
    max_term: int = max((job.term for job in jobs), default=1)

    # Передаём в шаблон готовые данные, чтобы не считать ничего в HTML.
    return render_template(
        "jobs.html",
        jobs=jobs,
        total_months=total_months,
        total_experience=format_experience(total_months),
        jobs_count=jobs_count,
        average_months=average_months,
        max_term=max_term,
    )


@bp.post("/add")
def add_job() -> Response:
    """Обрабатывает отправку формы «добавить место работы» (POST /add).

    Проверяет поля, сохраняет запись в базу и возвращает пользователя
    на главную страницу (принцип PRG — Post/Redirect/Get).

    :return: перенаправление на главную страницу с flash-сообщением.
    """
    # Достаём значения полей формы и убираем лишние пробелы по краям.
    company: str = (request.form.get("company") or "").strip()
    raw_term: str = (request.form.get("term") or "").strip()

    # Проверяем, что наименование места работы заполнено.
    if not company:
        flash("Укажите наименование места работы.", "error")
        return redirect(url_for("jobs.index"))

    # Проверяем ограничение длины, совпадающее с размером поля в базе.
    if len(company) > MAX_COMPANY_LENGTH:
        flash(f"Наименование длиннее {MAX_COMPANY_LENGTH} символов.", "error")
        return redirect(url_for("jobs.index"))

    # Пробуем превратить срок работы в целое число месяцев.
    try:
        term: int = int(raw_term)
    except ValueError:
        flash("Срок работы должен быть целым числом месяцев.", "error")
        return redirect(url_for("jobs.index"))

    # Срок работы обязан быть положительным и в разумных пределах.
    if term <= 0:
        flash("Срок работы должен быть больше нуля месяцев.", "error")
        return redirect(url_for("jobs.index"))

    # Отсекаем явно ошибочные значения (больше 60 лет стажа на одном месте).
    if term > MAX_TERM_MONTHS:
        flash(f"Срок работы не может превышать {MAX_TERM_MONTHS} месяцев.", "error")
        return redirect(url_for("jobs.index"))

    # Создаём объект модели, добавляем его в сессию и фиксируем транзакцию.
    job = Job(company=company, term=term)
    db.session.add(job)
    db.session.commit()

    # Сообщаем пользователю об успехе и возвращаем его к ленте.
    flash(f"Добавлено место работы «{company}» (срок: {term} мес.).", "success")
    return redirect(url_for("jobs.index"))


@bp.post("/delete/<int:job_id>")
def delete_job(job_id: int) -> Response:
    """Удаляет одну запись ленты по её идентификатору.

    :param job_id: идентификатор записи из адреса запроса;
    :return: перенаправление на главную страницу с flash-сообщением.
    """
    # Ищем запись по первичному ключу; get() возвращает None, если её нет.
    job: Job | None = db.session.get(Job, job_id)

    # Если запись не найдена (например, её уже удалили), просто сообщаем об этом.
    if job is None:
        flash("Запись не найдена — возможно, она уже удалена.", "error")
        return redirect(url_for("jobs.index"))

    # Удаляем запись и фиксируем изменения в базе.
    db.session.delete(job)
    db.session.commit()

    # Подтверждаем удаление пользователю.
    flash(f"Запись «{job.company}» удалена.", "info")
    return redirect(url_for("jobs.index"))


@bp.post("/clear")
def clear_jobs() -> Response:
    """Очищает ленту мест работы целиком — кнопка «Clear».

    Дополнительное задание из README.md: очистка ленты, запускаемая кнопкой.

    :return: перенаправление на главную страницу с flash-сообщением.
    """
    # Сначала считаем записи, чтобы сообщить, сколько именно удалили.
    deleted_count: int = db.session.scalar(
        db.select(db.func.count()).select_from(Job)
    ) or 0

    # Удаляем все строки таблицы одним SQL-запросом DELETE.
    db.session.execute(db.delete(Job))
    db.session.commit()

    # Сообщение зависит от того, была ли лента непустой.
    if deleted_count:
        flash(f"Лента очищена, удалено записей: {deleted_count}.", "info")
    else:
        flash("Лента уже была пуста — очищать нечего.", "info")
    return redirect(url_for("jobs.index"))


@bp.get("/about")
def about() -> str:
    """Страница «О работе»: краткая справка по лабораторной и варианту.

    :return: отрендеренный шаблон ``about.html``.
    """
    # Сведения о работе собраны в одном словаре для удобства шаблона.
    info: dict[str, str] = {
        "lab": "Лабораторная работа №9. Создание веб-приложений в Flask",
        "variant": "Вариант 10 — список мест работы с указанием общего стажа",
        "student": "Дейнекин Эльдар",
        "stack": "Python 3.12, Flask 3.1, Flask-SQLAlchemy 3.1, SQLite",
        "fields": "company — наименование места работы, term — срок в месяцах",
        "total_rule": "Общий стаж = сумма поля term по всем записям, "
                      "затем перевод в годы и месяцы",
    }
    return render_template("about.html", info=info)


# ---------------------------------------------------------------------------
# Фабрика приложения
# ---------------------------------------------------------------------------


def create_app(test_config: dict[str, object] | None = None) -> Flask:
    """Создаёт и настраивает экземпляр приложения Flask.

    :param test_config: необязательный словарь настроек, который
        переопределяет базовые (используется в тестах для отдельной БД);
    :return: готовое к работе приложение Flask.
    """
    # Создаём приложение; имя модуля Flask использует для поиска шаблонов.
    app = Flask(__name__)

    # Базовая конфигурация: файл БД лежит в папке instance рядом с приложением.
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite:///work_jobs.db",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SECRET_KEY=os.environ.get("LAB9_SECRET_KEY", "lab9-variant10-dev-key"),
    )

    # Настройки тестов применяем после базовых, чтобы они их перекрывали.
    if test_config is not None:
        app.config.update(test_config)

    # Привязываем расширение к приложению (одна БД на одно приложение).
    db.init_app(app)

    # Регистрируем собственный фильтр шаблонов для красивого вывода стажа.
    app.jinja_env.filters["experience"] = format_experience

    # Подключаем маршруты, описанные в голубой схеме.
    app.register_blueprint(bp)

    # Создаём таблицы при старте и наполняем их демо-данными, если нужно.
    with app.app_context():
        db.create_all()
        seed_demo_data()

    return app


# ---------------------------------------------------------------------------
# Точка входа для запуска встроенным сервером
# ---------------------------------------------------------------------------


if __name__ == "__main__":
    # Создаём приложение с настройками по умолчанию.
    application: Flask = create_app()

    # Порт можно переопределить переменной окружения (удобно для проверки).
    port: int = int(os.environ.get("LAB9_PORT", "5000"))

    # Запускаем встроенный сервер разработки Flask.
    application.run(host="127.0.0.1", port=port, debug=False)
