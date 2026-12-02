# Лабораторна робота №4: Інтеграція із зовнішніми Web API та автоматизоване тестування Python-коду

Консольна утиліта для отримання запису про вразливість за ідентифікатором CVE з NVD API 2.0 (або локального JSON-файла), перевірки структури CVSS v3.1 та формування JSON-звіту за правилом **варіанта 9**.

## Встановлення залежностей

Виконуйте команди з кореня репозиторію в активованому віртуальному середовищі (Python 3.12+):

```bash
source .venv/bin/activate
pip install -r requirements.txt
```

## Правило варіанта №9

* **Напрям відбору:** локальний вектор атаки
* **Поле CVSS v3.1 (`field`):** `attackVector`
* **Очікуване значення (`expected`):** `LOCAL`
* **Поріг базової оцінки (`threshold`):** `5.0`
* **Умова стану `review`:** `score >= 5.0` та `cvssData["attackVector"] == "LOCAL"` у вибраній оцінці CVSS v3.1.

## Запуск утиліти

### Локальний режим (без доступу до мережі)

```bash
python -m labs.lab04.main --cve CVE-2099-10001 --input labs/lab04/data/nvd_sample.json
```

### Мережевий режим (запит до NVD API 2.0)

```bash
python -m labs.lab04.main --cve CVE-2021-44228
```

За потреби можна передати ключ доступу через змінну середовища `NVD_API_KEY` (передається у HTTP-заголовку `apiKey`):

```bash
NVD_API_KEY="your_api_key" python -m labs.lab04.main --cve CVE-2021-44228
```

## Формат вихідного звіту та коди завершення

У `stdout` виводиться єдиний JSON-об'єкт із полями: `cve_id`, `variant`, `description`, `vuln_status`, `cvss_version`, `score`, `score_source`, `vector`, `rule`, `observed`, `decision` (`not_found`, `rejected`, `insufficient_data`, `review`, `other`).

* `0` — дані успішно оброблено, звіт сформовано;
* `1` — помилка мережі, HTTP-статусу, читання файла або структури JSON;
* `2` — помилка аргументів командного рядка або номера варіанта у `shared/student.py`.

## Тестування та перевірка стилю

```bash
python -m pytest labs/lab04/tests -q
ruff check labs/lab04
ruff format --check labs/lab04
```