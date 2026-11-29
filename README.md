# TaskFlow API

Учебный backend для проектов и задач. FastAPI публикует OpenAPI и Swagger UI, PostgreSQL хранит данные, Redis кэширует календарь праздников. Docker Compose запускает сервисы, миграции, мониторинг и резервное копирование. Jenkins проверяет код и инфраструктуру, публикует образ и доставляет его на отдельный стенд.

## Локальный запуск

Нужны Docker Engine с Linux-контейнерами и Docker Compose v2.24 или новее.

1. Скопируйте `.env.example` в `.env` командой `cp .env.example .env` в Bash или `Copy-Item .env.example .env` в PowerShell.
2. Впишите в `.env` два разных случайных пароля для `POSTGRES_PASSWORD` и `GRAFANA_ADMIN_PASSWORD`.
3. Запустите из корня проекта:

```sh
docker compose up -d --build --wait --wait-timeout 180
docker compose ps -a
```

Для следующих запусков достаточно `docker compose up -d`. Compose автоматически читает `docker-compose.override.yml`, который добавляет локальную сборку. Контейнер `migrate` применяет миграции и штатно завершается с кодом 0. API и бэкапы стартуют после миграций. Данные PostgreSQL, архивы и данные мониторинга лежат в именованных томах.

| Адрес | Назначение |
| --- | --- |
| http://127.0.0.1:8000/docs | Swagger UI |
| http://127.0.0.1:8000/openapi.json | Спецификация OpenAPI |
| http://127.0.0.1:8000/health/live | Процесс отвечает |
| http://127.0.0.1:8000/health/ready | Проверка подключения к PostgreSQL |
| http://127.0.0.1:8000/metrics | Метрики Prometheus |
| http://127.0.0.1:9090/targets | Состояние сбора метрик |
| http://127.0.0.1:3000 | Grafana, пользователь `admin` |

Grafana использует имя пользователя `admin` и пароль из `GRAFANA_ADMIN_PASSWORD`. Compose проверяет наличие обоих паролей до запуска. PostgreSQL и Grafana применяют стартовые пароли при инициализации пустых томов. Для действующих экземпляров используйте их штатные процедуры смены пароля.

```sh
docker compose logs -f api
docker compose logs migrate
docker compose down
```

Обычный `down` сохраняет данные. Параметр `-v` удаляет тома, включая БД и архивы.

## API

Все бизнес-маршруты начинаются с `/api/v1`.

| Метод | Маршрут | Что делает |
| --- | --- | --- |
| POST, GET | `/projects` | Создаёт проект или возвращает список |
| GET, PATCH, DELETE | `/projects/{project_id}` | Читает, изменяет или удаляет проект вместе с задачами |
| GET | `/projects/{project_id}/stats` | Считает задачи по статусам, просрочку и процент выполнения |
| POST, GET | `/tasks` | Создаёт задачу или возвращает список с фильтрами |
| GET, PATCH, DELETE | `/tasks/{task_id}` | Читает, изменяет или удаляет задачу |
| GET | `/holidays/{year}/{country}` | Возвращает праздники из Nager.Date v4 |

- Статусы — `todo`, `in_progress`, `done`. Приоритеты — `low`, `medium`, `high`. При создании задачи используются `todo` и `medium`.
- В списке задач можно одновременно передать `status`, `priority`, `project_id` и `overdue`. Оба списка сортируются по возрастанию ID и принимают `offset` и `limit`. По умолчанию лимит 50, максимум 100.
- `due_date` передаётся в формате `YYYY-MM-DD`. Просрочка считается со следующего календарного дня по UTC для задач в `todo` или `in_progress`. Для задач без срока и выполненных задач `overdue=false`.
- Процент выполнения равен `done / total × 100` с округлением до двух знаков. У пустого проекта он равен 0.
- В `PATCH` можно передать только поля, которые нужно изменить. `null` очищает описание или срок. `POST` возвращает 201, успешный `DELETE` возвращает 204, отсутствующий ресурс — 404, ошибка валидации — 422.
- Для праздников код страны состоит из двух букв без учёта регистра. Кэш живёт 24 часа по умолчанию, ключ включает версию формата, год и код страны. При сбое Redis API пробует обратиться к Nager.Date напрямую. Таймаут провайдера, ошибочный ответ или несовместимый JSON дают 502. Неизвестная страна даёт 404. Для заполнения кэша серверу нужен доступ к `nagerholidays.com` по HTTPS. [Документация Nager.Date v4](https://github.com/nager/Nager.Date/blob/main/doc/examples/rest-api.md)

### Сценарий для защиты

На первом запуске с новой базой миграция создаёт 20 демонстрационных проектов и 1 000 задач (по 50 на проект). В Swagger можно сразу посмотреть `GET /api/v1/projects`, отфильтровать задачи через `GET /api/v1/tasks?overdue=true` и проверить статистику. В базах, где первая миграция уже применялась, демоданные автоматически не добавляются.

1. Откройте Swagger и создайте проект через `POST /api/v1/projects` с телом `{"name":"Демонстрация TaskFlow"}`. Возьмите `id` из ответа.
2. Через `POST /api/v1/tasks` создайте задачу `{"project_id":1,"title":"Подготовить демо","priority":"high","due_date":"2024-01-01"}`, подставив ID проекта. В ответе будет `overdue: true`.
3. Выполните `GET /api/v1/tasks?project_id=1&priority=high&overdue=true` со своим ID, затем запросите статистику проекта.
4. Обновите задачу через `PATCH /api/v1/tasks/{task_id}` с телом `{"status":"done"}`. Проверьте, что задача исчезла из списка просроченных, а процент выполнения стал 100.
5. Дважды вызовите `GET /api/v1/holidays/2026/US`. Проверьте ключ и оставшийся TTL через `docker compose exec redis redis-cli TTL taskflow:holidays:v4:2026:US`.
6. Откройте Grafana → Dashboards → TaskFlow → TaskFlow API. После нескольких запросов и двух сборов метрик дашборд покажет RPS, p95, долю HTTP 5xx и доступность цели. Prometheus опрашивает API каждые 10 секунд. ID ресурсов группируются по шаблону маршрута.
7. Запустите smoke-тест и покажите результаты Jenkins: тесты JUnit, JSON Trivy, журналы Compose и HTML-отчёт JMeter.

## Разработка и тестирование

Python 3.12. Создайте виртуальное окружение и выполните команды из корня проекта.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m ruff check .
python -m ruff format --check .
python -m pytest -q
```

В PowerShell активируйте окружение через `.\.venv\Scripts\Activate.ps1` или вызывайте `.\.venv\Scripts\python.exe`. По умолчанию pytest использует временную SQLite с включёнными внешними ключами, применяет Alembic до `head`, сверяет миграцию с моделями и выполняет `downgrade base`. Выделенная база PostgreSQL и Redis подключаются переменными `TEST_DATABASE_URL` и `TEST_REDIS_URL`. Используйте только тестовые экземпляры, поскольку suite создаёт и удаляет таблицы и тестовые данные. Пайплайн Jenkins запускает автотесты и отдельно проверяет Compose с PostgreSQL и Redis. Сетевые ответы Nager.Date в тестах подменяются контролируемыми данными. Тесты порогов JMeter работают с небольшим входным CSV, который создаётся внутри теста.

```sh
python scripts/smoke.py http://127.0.0.1:8000
docker compose exec api alembic current
docker compose exec api alembic check
```

`app/routes/` содержит HTTP-обработчики, `app/models.py` — модели, `app/schemas.py` — входные и выходные схемы, `migrations/` — историю схемы. Для новых миграций настройте `DATABASE_URL` на отдельную тестовую БД и выполните `alembic revision --autogenerate -m "description"`. Проверьте сгенерированный SQL и прогоните upgrade, downgrade и тесты до публикации.

## Резервное копирование и восстановление

Контейнер `backup` делает первый дамп при старте и повторяет его каждые 24 часа. Интервал задаётся в секундах через `BACKUP_INTERVAL_SECONDS`, срок хранения — в днях через `BACKUP_RETENTION_DAYS` (по умолчанию 7). `pg_dump` пишет custom-архив во временный файл, затем `pg_restore --list` проверяет его структуру. Готовый файл публикуется атомарным переименованием. При ошибке сервис повторяет попытку через 30 секунд. Журналы доступны через `docker compose logs backup`.

```sh
docker compose exec -T backup sh /scripts/backup.sh --once
docker compose exec -T backup ls -l /backups
# CMD выводит точное имя файла. Подставьте его в команды ниже.
docker compose cp backup:/backups/taskflow-YYYYMMDDTHHMMSSZ-ID.dump ./snapshot.dump
```

Восстановление заменяет содержимое объектов из архива. Сначала сохраните текущий снимок, остановите API, проверьте имя и версию схемы архива, затем запустите транзакционное восстановление.

```sh
docker compose exec -T backup sh /scripts/backup.sh --once
docker compose stop api
docker compose exec -T backup sh /scripts/restore.sh --confirm taskflow-YYYYMMDDTHHMMSSZ-ID.dump
# Если восстановление завершилось успешно и архив старше версии приложения:
docker compose run --rm --no-deps migrate
docker compose up -d --no-deps --wait api
python scripts/smoke.py http://127.0.0.1:8000
```

Для архивов с другой структурой схемы сначала восстановите их в отдельную чистую БД и проверьте совместимость. Том архивов расположен на той же машине, что и PostgreSQL. Для восстановления после потери диска копируйте готовые архивы на отдельное хранилище. Стадия Jenkins `Compose and backup` проверяет восстановление удалённой тестовой записи из реального PostgreSQL.

## Jenkins CI/CD и GitHub

В корне лежит `Jenkinsfile`. Стандартный прогон делает checkout, запускает Ruff и pytest, собирает образ, сканирует его Trivy и проверяет запуск Compose и восстановление бэкапа. Затем Jenkins может опубликовать образ в GitHub Container Registry (GHCR) с тегом SHA коммита, развернуть его на сервере и запустить smoke-тест и JMeter. Ошибка на любом этапе останавливает следующие стадии. Trivy сохраняет в отчёте находки HIGH и CRITICAL. Уязвимости CRITICAL и найденные секреты блокируют пайплайн. Уязвимости HIGH выводятся в отчёт и лог.

### Первый прогон CI

1. Создайте репозиторий на GitHub и отправьте туда проект. В Jenkins установите плагины **Pipeline**, **Git**, **JUnit**, **Credentials Binding** и **SSH Credentials**.
2. Зарегистрируйте Linux-агент с меткой `taskflow-build`. На нём нужны Git, Python 3.12 с `venv`, Docker с Compose v2, Bash, SSH-клиент и `tar`. Пользователь агента должен иметь доступ к Docker. Jenkins запускает Trivy из официального контейнера и передаёт архив через стандартный ввод. Для стадии Compose на Windows используйте WSL 2 backend в Docker Desktop и включите интеграцию для дистрибутива агента: эта стадия монтирует файлы из рабочей папки Jenkins. [Docker Desktop и WSL](https://docs.docker.com/desktop/features/wsl/)
3. Создайте в Jenkins задачу типа **Pipeline**. Выберите **Pipeline script from SCM → Git**, укажите URL GitHub, ветку `*/main` и Script Path `Jenkinsfile`. Для приватного GitHub-репозитория выберите отдельные Credentials с правом чтения кода.
4. Нажмите **Build Now**. После первого прогона Jenkins проверяет изменения в репозитории примерно каждые пять минут. Результаты pytest видны в **Test Result**, отчёт Trivy и журналы Compose — в артефактах сборки. [Документация Jenkins Pipeline](https://www.jenkins.io/doc/book/pipeline/jenkinsfile/)

### Деплой на той же машине через WSL

В настройках узла `taskflow-build` добавьте в **Node Properties → Environment variables** две переменные:

- `TASKFLOW_DEPLOY_ENABLED=true`
- `TASKFLOW_DEPLOY_MODE=wsl`

Должны быть настроены адрес `TASKFLOW_GHCR_IMAGE` и Credentials `taskflow-ghcr-push`, которые уже использует публикация. Jenkins скачает образ из GHCR и запустит его как отдельный Compose-проект `taskflow-wsl`. На первом запуске он создаст `~/taskflow-wsl/.env` со случайными паролями и сохранит его для следующих релизов. Используются отдельные тома. Swagger будет на http://localhost:8001/docs, Prometheus на http://localhost:9091 и Grafana на http://localhost:3001.

В режиме WSL выполняются стадии `Deploy to WSL` и `Smoke`. Чтобы после них запускалась `Load in WSL`, добавьте в переменные узла `TASKFLOW_WSL_JMETER` с путём к исполняемому файлу JMeter в Ubuntu. Для архива, распакованного на Windows в `D:\apache-jmeter-5.6.3`, это `/mnt/d/apache-jmeter-5.6.3/bin/jmeter`. По умолчанию нагрузка идёт на `http://127.0.0.1:8001`, адрес можно изменить через `TASKFLOW_BASE_URL`. HTML-отчёт сохраняется в артефактах Jenkins в папке `load-results/<номер сборки>/`.

Локальный прогон демонстрирует деплой и автоматический запуск JMeter. Для зачёта Б2 и требования В3 о разделении машин используйте удалённый стенд по схеме ниже.

### Публикация и деплой

Подготовьте отдельный Linux-сервер с Docker, Compose, Bash и `flock`. Jenkins подключается к нему по SSH отдельным пользователем с доступом к Docker. Для JMeter подключите Linux-агент с меткой `taskflow-load` на другой машине. Установите на нём Python 3.12, Java и JMeter 5.6.3, доступный как `jmeter` в `PATH`.

В **Manage Jenkins → System → Global properties → Environment variables** задайте:

| Переменная | Значение |
| --- | --- |
| `TASKFLOW_GHCR_IMAGE` | Например, `ghcr.io/your-login/taskflow` латиницей и в нижнем регистре. Без неё стадия публикации пропускается. |
| `TASKFLOW_DEPLOY_ENABLED` | `true`, когда готовы сервер и Credentials. |
| `TASKFLOW_DEPLOY_HOST` | Имя или IP SSH-сервера. |
| `TASKFLOW_BASE_URL` | URL API, доступный агенту сборки и агенту JMeter. |

В **Manage Jenkins → Credentials** создайте записи с такими ID:

| ID | Тип и содержимое |
| --- | --- |
| `taskflow-ghcr-push` | Username with password. Логин GitHub и personal access token (classic) с `write:packages`. |
| `taskflow-ghcr-pull` | Username with password. Логин GitHub и отдельный токен с `read:packages`, которому доступен образ. |
| `taskflow-deploy-ssh` | SSH Username with private key. Имя пользователя сервера и выделенный ключ деплоя. |
| `taskflow-known-hosts` | Secret file. Файл `known_hosts` с заранее проверенным ключом сервера. |
| `taskflow-staging-env` | Secret file. Файл настроек стенда по образцу `.env.example`, со случайными паролями PostgreSQL и Grafana. |

Jenkins публикует проверенный образ для архитектуры агента сборки. Сервер должен поддерживать эту архитектуру. Для публикации нужен Docker API 1.46 или новее. Jenkins отправляет файл окружения на сервер по SSH и запускает существующий скрипт деплоя. Сервер скачивает SHA-тег из GHCR, применяет миграции и запускает Compose. Если нужен внешний доступ к API, используйте приватную сеть или прокси, так как у приложения нет авторизации. После smoke-теста отдельный агент запускает JMeter. HTML-отчёт находится в артефактах сборки под `run-*/load-results/*/html/index.html`. При смене паролей действующей базы и Grafana сначала обновите пароли в самих сервисах, затем обновите Secret file. [Документация GHCR](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry) · [Jenkins Credentials](https://www.jenkins.io/doc/pipeline/steps/credentials-binding/)

### Откат

Если новый релиз не проходит healthcheck при активации, скрипт пытается запустить предыдущий релиз. Для ручного отката выполните на сервере:

```sh
cd ~/taskflow/current
bash scripts/deploy.sh rollback
```

Каталоги `~/taskflow/current` и `~/taskflow/previous` указывают на установленные релизы. Держите предыдущие образы в Container Registry, чтобы их можно было скачать по сохранённому идентификатору. Пайплайн возвращает ошибку при неуспешном smoke или нагрузочном тесте. Автоматическое переключение на предыдущий образ относится к healthcheck на этапе активации. Откат контейнеров сохраняет текущую схему и данные. Планируйте обратно совместимые миграции. При несовместимой миграции восстановите сохранённый перед обновлением снимок в окно обслуживания и затем запустите совместимый релиз.

## Нагрузочный тест JMeter

Запускайте Java 17+ и Apache JMeter 5.6.3 на отдельной машине, имеющей доступ к стенду. Профиль рассчитан на выделенный учебный стенд примерно с 2 vCPU и 4 ГБ RAM. Перед замером проверьте доступность и отсутствие параллельных нагрузочных прогонов.

```sh
python -m scripts.load_test https://taskflow-staging.example --jmeter /opt/apache-jmeter-5.6.3/bin/jmeter
```

Для быстрой локальной проверки на Windows скачайте [бинарный ZIP Apache JMeter 5.6.3](https://jmeter.apache.org/download_jmeter.cgi) и распакуйте его, например, в `D:\tools`. При запущенном TaskFlow выполните в PowerShell:

```powershell
python -m scripts.load_test http://127.0.0.1:8000 --jmeter "D:\tools\apache-jmeter-5.6.3\bin\jmeter.bat" --stage-seconds 10
```

Если распаковали архив в другую папку, укажите свой путь к `jmeter.bat`. Для зачётного прогона запускайте тест с другой машины, передайте реальный адрес стенда и используйте штатные 35 секунд на ступень.

| Метод | Проверки | Порог p95 |
| --- | --- | --- |
| GET `/api/v1/tasks?project_id=…&limit=25` | 200, список, задачи принадлежат тестовому проекту | 350 мс |
| GET `/api/v1/projects/{id}/stats` | 200, корректный проект и счётчики | 350 мс |
| POST `/api/v1/tasks` | 201, ID созданной задачи, проект и название | 500 мс |

JMX запускает 5, 15 и 30 пользователей последовательно, по 35 секунд со стартовым разгоном 3 секунды и паузой 250 мс между запросами каждого пользователя. В каждом прогоне создаётся один изолированный проект. После прогона удаление проекта очищает тестовые задачи каскадом. Если процесс принудительно остановлен, ID для ручной очистки сохранён в `project-id.txt`. Сценарий обращается только к GET/POST задач и статистике. Вызовы к Nager.Date в сценарии отсутствуют.

Для чтения установлен бюджет 350 мс, поскольку запросы ограничены страницей или одним проектом. Для записи 500 мс учитывают транзакцию PostgreSQL и подтверждение commit. Это критерии приёмки, которые предстоит измерить на стенде. Скрипт проверяет p95 методом ближайшего ранга отдельно для каждого метода и ступени. Пайплайн завершается ошибкой, если доля ошибок превысила 1% суммарно или в любой группе, p95 вышел за пределы, группа не собрала ни одного запроса либо отчёт отсутствует. В `load-results/<run-id>/` сохраняются JTL, лог и `html/index.html`. [Генерация HTML-отчёта в JMeter](https://jmeter.apache.org/usermanual/generating-dashboard.html)
