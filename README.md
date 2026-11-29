# Personal Finance System

Настільний застосунок для обліку особистих доходів і витрат у гривнях. Підтримує категорії, транзакції, пошук за описом, фільтри та фінансовий підсумок. Цільова платформа поточного циклу — Windows 11.

## Стек і архітектура

`src/client` (Flet 0.28.3) → HTTP/JSON через httpx 0.28.1 → `src/api` (FastAPI 0.162.4, Uvicorn 0.54.0) → `src/services` → `src/repositories` (стандартний `sqlite3`). Сервер виконує перевірку, розрахунки й зберігання. Клієнт звертається до сервера через REST API.

Перевірене середовище — Python 3.13.2. Версії залежностей, включно з pytest 9.0.1, зафіксовано в [requirements.txt](requirements.txt). Ruff 0.17.6 і Sphinx 8.2.3 встановлюються окремо для розробки й документації.

## Встановлення та запуск на Windows 11

Відкрийте PowerShell у корені репозиторію. Для локального середовища використовуйте той самий інтерпретатор у всіх командах.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn src.main:app --host 127.0.0.1 --port 8000
```

Залиште сервер запущеним. У другому терміналі, також із кореня репозиторію, відкрийте настільний клієнт.

```powershell
.\.venv\Scripts\python.exe -m src.client
```

Типова адреса сервера для клієнта — `http://127.0.0.1:8000`. Для іншої адреси перед запуском клієнта задайте `$env:PFS_API_URL = 'http://127.0.0.1:8080'` і запустіть Uvicorn на відповідному порту. Значення задається без суфікса `/api`. Сервер за замовчуванням використовує `data/personal_finance.sqlite3` для даних і `logs/app.log` для журналу. Інтерактивний Swagger UI доступний на сервері за шляхом `/docs`.

## Перевірки

```powershell
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider
.\.venv\Scripts\python.exe -m pip install Ruff==0.17.6 Sphinx==8.2.3
.\.venv\Scripts\ruff.exe check --line-length 88 --select E,F,I,N,W,D --ignore D203,D213 --per-file-ignores "tests/*:D" src tests
.\.venv\Scripts\ruff.exe format --line-length 88 --check src tests
```

## Документація

- [Посібник користувача](docs/user-guide.md) описує роботу з настільним інтерфейсом.
- [Python-довідник](docs/python-reference/index.html) відкривається локально в браузері. Потрібні стилі та скрипти містяться поруч у `_static`.
- Для REST API використовуйте [OpenAPI](spec/openapi.json), [модель ресурсів](docs/api-resource-model.md), [контракти операцій](docs/api-operation-contracts.md), [схеми](docs/api-schemas.md) та [сценарії](docs/api-test-scenarios.md).
- [SRS](spec/srs.md), [адендум №5](spec/addendum-lab5.md), [адендум №6](spec/addendum-lab6.md) і [Coding Convention](docs/coding-convention.md) фіксують вимоги та правила проєкту.

Джерела Sphinx розташовані в `docs/sphinx`. Команди нижче збирають singlehtml у тимчасовому каталозі й публікують HTML та ресурси після успішної генерації.

```powershell
$pfsDocs = Join-Path ([System.IO.Path]::GetTempPath()) ("pfs-sphinx-" + [guid]::NewGuid())
.\.venv\Scripts\python.exe -B -m sphinx -b singlehtml -W -d "$pfsDocs\doctrees" docs/sphinx "$pfsDocs\html"
if ($LASTEXITCODE -eq 0) {
    $pfsOutput = 'docs/python-reference'
    New-Item -ItemType Directory -Force "$pfsOutput\_static" | Out-Null
    Copy-Item "$pfsDocs\html\index.html" $pfsOutput -Force
    $pfsAssets = 'basic.css', 'classic.css', 'pygments.css', 'documentation_options.js',
        'doctools.js', 'sphinx_highlight.js'
    foreach ($pfsAsset in $pfsAssets) {
        Copy-Item "$pfsDocs\html\_static\$pfsAsset" "$pfsOutput\_static" -Force
    }
}
```
