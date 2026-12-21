# Развёртывание на сервере

Пример рассчитан на Ubuntu 26.04 с публичным IPv4 и доступом по SSH. Откройте TCP-порты 80 и 443. Nginx принимает HTTPS-запросы и передаёт их Gunicorn в контейнере. Порт приложения доступен только на сервере.

## 1. Передача проекта

В корне локального репозитория укажите адрес VPS вместо примера и выполните команды в Bash. На сервер попадёт содержимое последнего коммита.

~~~bash
export SERVER_IP=203.0.113.10
export VPS="root@$SERVER_IP"

set -o pipefail
git archive HEAD | ssh "$VPS" 'mkdir -p /opt/gektor && tar -xf - -C /opt/gektor'
~~~

## 2. Подготовка сервера и HTTPS

Один раз установите зависимости на VPS. Для выдачи сертификата стандартный сайт Nginx должен отдавать файлы из `/var/www/html` по HTTP. Certbot предложит принять условия Let's Encrypt.

~~~bash
ssh -t "$VPS" 'apt-get update && apt-get install -y curl nginx docker.io docker-compose-v2 python3-venv'
ssh "$VPS" 'systemctl enable --now docker nginx &&
  python3 -m venv /opt/pulsar-certbot &&
  /opt/pulsar-certbot/bin/pip install certbot==5.12.1'

ssh -t "$VPS" "/opt/pulsar-certbot/bin/certbot certonly \
  --preferred-profile shortlived --webroot -w /var/www/html \
  --ip-address $SERVER_IP"
~~~

## 3. Запуск и проверка

Следующая команда подставляет адрес VPS в конфигурацию Nginx на сервере. Скрипт [deploy/start.sh](start.sh) собирает контейнер, проверяет ответ приложения, подключает таймер продления сертификата и перезагружает Nginx после проверки конфигурации.

~~~bash
ssh "$VPS" "cd /opt/gektor &&
  sed -Ei '/server_name|return 301|ssl_certificate/s/([0-9]+\.){3}[0-9]+/$SERVER_IP/g' deploy/gektor.conf &&
  sh deploy/start.sh"

curl -fsSI "https://$SERVER_IP/"
ssh "$VPS" 'cd /opt/gektor && docker compose ps && systemctl list-timers gektor-renew.timer'
~~~

Ожидаемый результат — HTTP 200, запущенный контейнер `web` и время следующего запуска таймера. Для [короткоживущего сертификата на IP](https://letsencrypt.org/2026/03/11/shorter-certs-certbot) таймер проверяет необходимость продления четыре раза в сутки.

Для обновления приложения повторите шаги 1 и 3. Решения покупателей хранятся в отдельном томе Docker и сохраняются при пересборке.
