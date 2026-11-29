# Coding Convention

- [PEP 8](https://peps.python.org/pep-0008/) є основою стилю. Відступ — чотири пробіли, максимальна довжина рядка — 88 символів. Імпорти групуємо за походженням. Для класів використовуємо `CapWords`, для функцій, методів і змінних — `snake_case`, для констант — `UPPER_CASE`.
- Предметні назви звіряємо з [глосарієм](../spec/glossary.md). Затверджені JSON-ключі, шляхи й `operationId` змінюємо лише за погодженням.
- За [PEP 257](https://peps.python.org/pep-0257/) документуємо публічні модулі, класи та функції в `src`. Починаємо з короткого речення в потрійних подвійних лапках. Для функцій і методів використовуємо наказову форму. Деталі відділяємо порожнім рядком і пояснюємо правила, побічні ефекти та умови помилок.
- У [Sphinx reStructuredText](https://www.sphinx-doc.org/en/master/usage/domains/python.html#info-field-lists) `:param name:` описує призначення аргументу, `:type name:` — його тип, `:return:` — результат, `:rtype:` — тип результату, `:raises Error:` — умову винятку. Теги типів додаємо за потреби, зокрема якщо опис має читатися окремо від сигнатури.

Команди [Ruff](https://docs.astral.sh/ruff/formatter/) з кореня репозиторію. У лабораторній використано Ruff 0.17.6.

```sh
ruff check --line-length 88 --select E,F,I,N,W,D --ignore D203,D213 --per-file-ignores "tests/*:D" src tests
ruff format --line-length 88 --check src tests
ruff format --line-length 88 src tests
```

`D203` і `D213` виключено на користь першого рядка docstring після оголошення та резюме на рядку з відкривальними лапками. Для сортування імпортів можна застосувати `ruff check --select I --fix src tests` і переглянути diff. Небезпечні автоматичні виправлення не застосовуємо.
