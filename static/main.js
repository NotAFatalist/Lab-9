/*- Небольшой клиентский скрипт для страницы лабораторной работы №9 (вариант 10).
    Он не обязателен для работы приложения: очистка и удаление выполняются
    обычными POST-формами, а скрипт лишь просит подтверждение перед удалением. -*/

// Ждём, пока браузер построит DOM, чтобы формы точно существовали.
document.addEventListener('DOMContentLoaded', function () {
    // Находим все формы, для которых в атрибуте data-confirm задан вопрос.
    var confirmForms = document.querySelectorAll('form[data-confirm]');

    // Для каждой такой формы вешаем обработчик отправки.
    confirmForms.forEach(function (form) {
        form.addEventListener('submit', function (event) {
            // Берём текст вопроса из атрибута data-confirm.
            var question = form.getAttribute('data-confirm');

            // Если пользователь нажал «Отмена», отменяем отправку формы.
            if (!window.confirm(question)) {
                event.preventDefault();
            }
        });
    });
});
