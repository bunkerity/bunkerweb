#!/usr/bin/env bash
#
# Starts the storages that the tests use (redis, memcached, postgres, and mysql)
# in one network namespace, and creates the tables of the sql storages. Run the
# tests in the same namespace:
#
#   dev/services.sh
#   docker run --rm --network container:rs-test-redis -v $PWD:/test -w /test resty-session \
#     bash -c "luarocks --lua-version 5.1 make && make unit unit-sql"
#
# Set PREFIX to change the container names (defaults to rs-test).
set -euo pipefail

PREFIX=${PREFIX:-rs-test}
NETWORK="container:$PREFIX-redis"
DIR=$(cd "$(dirname "$0")" && pwd)

docker run -d --name "$PREFIX-redis" redis:8.12 redis-server --requirepass password
docker run -d --name "$PREFIX-memcached" --network "$NETWORK" memcached:1.6
docker run -d --name "$PREFIX-postgres" --network "$NETWORK" \
  -e POSTGRES_PASSWORD=password -e POSTGRES_DB=test postgres:19
docker run -d --name "$PREFIX-mysql" --network "$NETWORK" \
  -e MYSQL_ROOT_PASSWORD=password -e MYSQL_DATABASE=test mysql:9.7

# the servers first start without networking to initialize the databases,
# so wait until they accept tcp connections
wait_for() {
  local name=$1
  shift
  for _ in $(seq 1 120); do
    if "$@" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  echo "$name did not start" >&2
  docker logs "$PREFIX-$name" >&2 || true
  return 1
}

wait_for redis docker exec "$PREFIX-redis" redis-cli -a password --no-auth-warning ping
wait_for postgres docker exec "$PREFIX-postgres" pg_isready -h 127.0.0.1 -U postgres -d test
wait_for mysql docker exec "$PREFIX-mysql" mysql -h127.0.0.1 -uroot -ppassword -e "SELECT 1" test

docker exec -i "$PREFIX-postgres" psql -q -v ON_ERROR_STOP=1 -U postgres -d test < "$DIR/postgres.sql"
docker exec -i "$PREFIX-mysql" mysql -h127.0.0.1 -uroot -ppassword test < "$DIR/mysql.sql"
