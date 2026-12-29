#!/bin/bash

# shellcheck disable=SC1091
source tests/scripts/utils.sh

integration="${1^}"
type="${2:-}"

log "START" "ℹ️ " "Building BunkerWeb stack for integration \"$integration\" ..."

BW_VERSION="$(cat /tmp/bw_version.txt)"
export BW_VERSION

if [ "$integration" == "Kubernetes" ] ; then
    # Sync once before any fixture consumer starts. Replacing a hostPath directory later
    # leaves existing bind mounts on the old inode; Sentinel also loads its ACL only at boot.
    # Includes fixtures written by generate.py and the category's before-script.
    sync_minikube_fixtures || exit 1
fi

if [ "$integration" == "Swarm" ] ; then
    # Before anything else on this arm: the database compose, dnsmasq and every other helper
    # below attach to bw-universe / bw-services / bw-db, and on Swarm those have to already
    # exist as attachable OVERLAYS -- a Swarm service cannot join a local bridge, and a bridge
    # left by an earlier Docker run would take the name. build.sh does the same before it starts
    # dnsmasq; both calls are idempotent.
    swarm_ensure_host || exit 1
    swarm_ensure_networks || exit 1

    if ! stack_has_worker ; then
        log "START" "❌" "🐝 BunkerWeb $BW_VERSION predates the worker and the API; the Swarm arm has no stack for it"
        exit 1
    fi
fi

if redis_cli ping | grep -q "PONG" ; then
    log "START" "ℹ️ " "💽 Redis server is healthy ✅"
else
    log "START" "❌" "💽 Redis server is not healthy"
    exit 1
fi

# Every arm below that binds 443 on the host; an example stack picks its own ports.
if [ "$integration" == "Linux" ] || [ "$integration" == "Autoconf" ] || [ "$integration" == "All-in-one" ] || { [ "$integration" == "Docker" ] && [ ! -f /tmp/example_stack.txt ] ; } ; then
    if ! $IS_FREEBSD ; then
        fail_if_port_443_held || exit 1
        if [ "$integration" == "Linux" ] ; then
            linux_https_on_loopback || exit 1
        fi
    fi
fi

database=$(redis_cli get database)
# shellcheck disable=SC2181
if [ $? -ne 0 ] || [ -z "$database" ] ; then
    log "START" "⚠️" "💽 Failed to get database from redis server"
    if [ "$type" == "ui" ] || [ "$integration" == "Autoconf" ] || [ "$integration" == "Kubernetes" ] ; then
        log "START" "⚠️" "💽 Setting database to mariadb"
        database="mariadb"
    else
        log "START" "⚠️" "💽 Setting database to sqlite"
        database="sqlite"
    fi
fi

if [ "$database" != "sqlite" ] ; then
    if [ "$integration" == "Kubernetes" ] ; then
        # Was guarded by "no bunkerweb-db-* pod exists", which is exactly the case an engine
        # switch is NOT: the previous engine's pod is there, so the apply was skipped and the
        # deployment kept running the wrong image against the wrong datadir. `k8s_ensure_db`
        # recreates the claim when the engine changed and applies unconditionally otherwise --
        # `kubectl apply` over an identical manifest is a no-op, so the guard bought nothing.
        k8s_ensure_db "$database" || exit 1
    else
        # Exact name, not a substring: any other container on the daemon carrying "bw-db" in
        # its name -- a compose project from another checkout, `ci-autoconf-race-bw-db-1` here --
        # made this read "the database is already up" and the whole stack then boiled down to
        # "No route to host" on a database nothing had started.
        if ! docker ps -a --format "{{.Names}}" | grep -qx "bw-db" ; then
            robust_docker_pull "tests/misc/docker/$database.yml" "$database"
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "START" "❌" "🐳 Pull failed for $database after multiple attempts"
                exit 1
            fi

            docker compose -f tests/misc/docker/"$database".yml up -d
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "START" "⚠️" "🐳 Up failed for $database, retrying ..."
                docker compose -f tests/misc/docker/"$database".yml down -v
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "❌" "🐳 Down failed for $database"
                    exit 1
                fi
                docker compose -f tests/misc/docker/"$database".yml up -d
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "❌" "🐳 Up failed for $database"
                    exit 1
                fi
            fi
        fi
    fi
elif [ "$integration" == "Docker" ] || [ "$integration" == "Autoconf" ] || [ "$integration" == "All-in-one" ] ; then
    network=$(docker network ls --format "{{.Name}}" | grep -x "bw-db")
    # A Docker example brings its own database, and several examples claim 10.10.10.0/24 for a
    # network of their own (proxy-protocol's net-proxy, for one). Creating bw-db here would take
    # that range first and docker then refuses the example's network with "Pool overlaps with
    # other one on this address space".
    if [ -f /tmp/example_stack.txt ] && [ "$integration" == "Docker" ] ; then
        network="skipped"
    fi
    if [ -z "$network" ] ; then
        docker network create --driver bridge --subnet 10.10.10.0/24 bw-db --label "com.docker.compose.network=bw-db" > /dev/null
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "🐳 Network creation failed for bw-db"
            exit 1
        fi
    fi
fi

redis_type=$(redis_cli get redis_type)
# shellcheck disable=SC2181
if [ $? -ne 0 ] ; then
    log "RUN" "❌" "💽 Failed to get redis_type from redis server"
    exit 1
fi

if [ -n "$redis_type" ] ; then
    if [ "$integration" != "Kubernetes" ] ; then
        if [ "$redis_type" == "cluster" ] ; then
            if ! docker ps -a --format "{{.Names}}" | grep -qx "redis-cluster-1" ; then
                robust_docker_pull "tests/misc/docker/redis-cluster.yml" "redis cluster"
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "❌" "🐳 Pull failed for redis cluster after multiple attempts"
                    exit 1
                fi

                docker compose -f tests/misc/docker/redis-cluster.yml up -d
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "⚠️" "🐳 Up failed for redis cluster, retrying ..."
                    docker compose -f tests/misc/docker/redis-cluster.yml down -v
                    # shellcheck disable=SC2181
                    if [ $? -ne 0 ] ; then
                        log "START" "❌" "🐳 Down failed for redis cluster"
                        exit 1
                    fi
                    docker compose -f tests/misc/docker/redis-cluster.yml up -d
                    # shellcheck disable=SC2181
                    if [ $? -ne 0 ] ; then
                        log "START" "❌" "🐳 Up failed for redis cluster"
                        exit 1
                    fi
                fi

                # redis-cluster-init forms the cluster and exits; a half-formed cluster would only
                # show later as a MOVED/CLUSTERDOWN error on an unrelated action.
                log "START" "ℹ️ " "🐳 Waiting for the redis cluster to be ready ..."
                cluster_ready=0
                for _ in $(seq 1 60) ; do
                    if docker exec redis-cluster-1 sh -c 'redis-cli ${REDIS_PASSWORD:+-a "$REDIS_PASSWORD" --no-auth-warning} cluster info' 2>/dev/null | grep -q "cluster_state:ok" ; then
                        cluster_ready=1
                        break
                    fi
                    sleep 1
                done
                if [ "$cluster_ready" -ne 1 ] ; then
                    log "START" "❌" "🐳 Redis cluster is not ready after 60 seconds"
                    docker logs redis-cluster-init 2>&1 | tail -n 20
                    exit 1
                fi
                log "START" "ℹ️ " "🐳 Redis cluster is ready ✅"
            fi
        elif [ "$redis_type" != "valkey" ] ; then
            if ! docker ps -a --format "{{.Names}}" | grep -qx "redis-master" ; then
                robust_docker_pull "tests/misc/docker/redis-master.yml" "redis-master"
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "❌" "🐳 Pull failed for redis-master after multiple attempts"
                    exit 1
                fi

                docker compose -f tests/misc/docker/redis-master.yml up -d
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "⚠️" "🐳 Up failed for redis-master, retrying ..."
                    docker compose -f tests/misc/docker/redis-master.yml down -v
                    # shellcheck disable=SC2181
                    if [ $? -ne 0 ] ; then
                        log "START" "❌" "🐳 Down failed for redis-master"
                        exit 1
                    fi
                    docker compose -f tests/misc/docker/redis-master.yml up -d
                    # shellcheck disable=SC2181
                    if [ $? -ne 0 ] ; then
                        log "START" "❌" "🐳 Up failed for redis-master"
                        exit 1
                    fi
                fi
            fi

            if [ "$redis_type" == "sentinel" ] ; then
                if ! docker ps -a --format "{{.Names}}" | grep -qx "redis-sentinel-1" ; then
                    robust_docker_pull "tests/misc/docker/sentinel.yml" "sentinel stack"
                    # shellcheck disable=SC2181
                    if [ $? -ne 0 ] ; then
                        log "START" "❌" "🐳 Pull failed for sentinel stack after multiple attempts"
                        exit 1
                    fi

                    docker compose -f tests/misc/docker/sentinel.yml up -d
                    # shellcheck disable=SC2181
                    if [ $? -ne 0 ] ; then
                        log "START" "⚠️" "🐳 Up failed for sentinel stack, retrying ..."
                        docker compose -f tests/misc/docker/sentinel.yml down -v
                        # shellcheck disable=SC2181
                        if [ $? -ne 0 ] ; then
                            log "START" "❌" "🐳 Down failed for sentinel stack"
                            exit 1
                        fi
                        docker compose -f tests/misc/docker/sentinel.yml up -d
                        # shellcheck disable=SC2181
                        if [ $? -ne 0 ] ; then
                            log "START" "❌" "🐳 Up failed for sentinel stack"
                            exit 1
                        fi
                    fi
                fi
            fi

            if [ "$redis_type" == "valkey-sentinel" ] ; then
                if ! docker ps -a --format "{{.Names}}" | grep -qx "valkey-sentinel-1" ; then
                    robust_docker_pull "tests/misc/docker/valkey-sentinel.yml" "valkey-sentinel stack"
                    # shellcheck disable=SC2181
                    if [ $? -ne 0 ] ; then
                        log "START" "❌" "🐳 Pull failed for valkey-sentinel stack after multiple attempts"
                        exit 1
                    fi

                    docker compose -f tests/misc/docker/valkey-sentinel.yml up -d
                    # shellcheck disable=SC2181
                    if [ $? -ne 0 ] ; then
                        log "START" "⚠️" "🐳 Up failed for valkey-sentinel stack, retrying ..."
                        docker compose -f tests/misc/docker/valkey-sentinel.yml down -v
                        # shellcheck disable=SC2181
                        if [ $? -ne 0 ] ; then
                            log "START" "❌" "🐳 Down failed for valkey-sentinel stack"
                            exit 1
                        fi
                        docker compose -f tests/misc/docker/valkey-sentinel.yml up -d
                        # shellcheck disable=SC2181
                        if [ $? -ne 0 ] ; then
                            log "START" "❌" "🐳 Up failed for valkey-sentinel stack"
                            exit 1
                        fi
                    fi
                fi
            fi
        else
            if ! docker ps -a --format "{{.Names}}" | grep -qx "valkey" ; then
                robust_docker_pull "tests/misc/docker/valkey.yml" "valkey"
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "❌" "🐳 Pull failed for valkey after multiple attempts"
                    exit 1
                fi

                docker compose -f tests/misc/docker/valkey.yml up -d
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "⚠️" "🐳 Up failed for valkey, retrying ..."
                    docker compose -f tests/misc/docker/valkey.yml down -v
                    # shellcheck disable=SC2181
                    if [ $? -ne 0 ] ; then
                        log "START" "❌" "🐳 Down failed for valkey"
                        exit 1
                    fi
                    docker compose -f tests/misc/docker/valkey.yml up -d
                    # shellcheck disable=SC2181
                    if [ $? -ne 0 ] ; then
                        log "START" "❌" "🐳 Up failed for valkey"
                        exit 1
                    fi
                fi
            fi
        fi
    else
        if [ "$redis_type" != "valkey" ] ; then
            redis_pods=$(kubectl get pods -n redis -o jsonpath="{.items[*].metadata.name}")
            if echo "$redis_pods" | grep -vq "redis-master-" ; then
                kubectl apply -f tests/misc/k8s/redis-master.yml
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "❌" "☸️ Apply failed for redis-master"
                    exit 1
                fi

                kubectl apply -f /tmp/redis-master-secrets.yml
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "❌" "☸️ Apply failed for redis-master-secrets"
                    exit 1
                fi
            fi

            if [ "$redis_type" == "sentinel" ] && echo "$redis_pods" | grep -vq "redis-sentinel-" ; then
                kubectl apply -f tests/misc/k8s/redis-sentinel.yml
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "❌" "☸️ Apply failed for redis-sentinel stack"
                    exit 1
                fi

                kubectl apply -f /tmp/redis-slave-secrets.yml
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "❌" "☸️ Apply failed for redis-slave-secrets"
                    exit 1
                fi

                kubectl apply -f /tmp/redis-sentinel-secrets.yml
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "❌" "☸️ Apply failed for redis-sentinel-secrets"
                    exit 1
                fi
            fi
        else
            redis_pods=$(kubectl get pods -n redis -o jsonpath="{.items[*].metadata.name}")
            if [ "$redis_type" == "valkey-sentinel" ] && echo "$redis_pods" | grep -vq "valkey-sentinel-" ; then
                kubectl apply -f tests/misc/k8s/valkey-sentinel.yml
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "❌" "☸️ Apply failed for valkey-sentinel"
                    exit 1
                fi

                kubectl apply -f /tmp/valkey-sentinel-secrets.yml
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "❌" "☸️ Apply failed for valkey-sentinel-secrets"
                    exit 1
                fi
            elif echo "$redis_pods" | grep -vq "valkey-" ; then
                kubectl apply -f tests/misc/k8s/valkey.yml
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "❌" "☸️ Apply failed for valkey"
                    exit 1
                fi

                kubectl apply -f /tmp/valkey-secrets.yml
                # shellcheck disable=SC2181
                if [ $? -ne 0 ] ; then
                    log "START" "❌" "☸️ Apply failed for valkey-secrets"
                    exit 1
                fi
            fi
        fi
    fi
fi

# Starting stack
if [ "$integration" == "Swarm" ] ; then
    # An example-backed spec ships a COMPOSE file (examples/<name>/docker-compose.yml) and the
    # framework deploys it as the stack. `docker stack deploy` would silently ignore half of it
    # -- container_name, depends_on, the static addresses -- so the run would come up looking
    # plausible and assert against something that is not the example. Refuse instead: the gap has
    # to be visible, not papered over. It is the one thing the deleted legacy harness could not do
    # either -- no descriptor ever declared `swarm`. See tests/README.md, "The legacy harness".
    if [ -f /tmp/example_stack.txt ] ; then
        log "START" "❌" "🐝 The Swarm arm cannot deploy an example stack (compose file, not a stack file)"
        exit 1
    fi

    # bw-storage is declared external in tests/swarm/harness-stack.yml so that the harness's own
    # `docker volume rm bw-storage` in cleanup_stack still finds it -- a stack-scoped volume would
    # be called bw-tests_bw-storage and would outlive every teardown the framework knows about.
    docker volume create bw-storage > /dev/null
    # shellcheck disable=SC2181
    if [ $? -ne 0 ] ; then
        log "START" "❌" "🐝 Failed to create the bw-storage volume"
        exit 1
    fi

    # One deploy for the whole arm: BunkerWeb (global), bw-autoconf, bw-scheduler, bw-api,
    # bw-worker, the broker, the socket proxy, the UI on a `ui` run, and the application layer
    # converted out of /tmp/services.yml. The application is IN the stack because Swarm discovery
    # reads service labels, so it has to be a service -- see tests/scripts/swarm-services.py.
    swarm_deploy || exit 1
elif [ -f /tmp/example_stack.txt ] && [ "$integration" == "Docker" ] ; then
    # A Docker example ships the whole stack, BunkerWeb included, so the framework
    # deploys that instead of composing one of its own. Autoconf and Kubernetes examples
    # ship only their application layer and land further down, on top of this stack.
    example_stack="$(cat /tmp/example_stack.txt)"
    example_hook setup "$integration" || exit 1
    log "START" "ℹ️ " "📕 Starting example stack from $example_stack ..."
    compose_up "$example_stack" "example stack" "📕" || exit 1
elif [ "$integration" == "Docker" ] || [ "$integration" == "Autoconf" ] ; then
    docker compose -f tests/docker/docker-compose.bunkerweb.yml up -d
    # shellcheck disable=SC2181
    if [ $? -ne 0 ] ; then
        log_port_holders
        log "START" "⚠️" "🐳 Up failed for BunkerWeb, retrying ..."
        docker compose -f tests/docker/docker-compose.bunkerweb.yml down -v
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "🐳 Down failed for BunkerWeb"
            exit 1
        fi
        docker compose -f tests/docker/docker-compose.bunkerweb.yml up -d
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "🐳 Up failed for BunkerWeb"
            exit 1
        fi
    fi

    # Since 1.7 the scheduler only dispatches: it posts jobs to the API, which queues
    # them on the broker for bw-worker to execute. All three belong to every stack,
    # whatever the test type — without them the stack boots and runs zero jobs.
    # The scheduler compose owns bw-storage and the API and worker attach to it as
    # external, so create it here: they come up first and a clean host has no volume.
    if stack_has_worker ; then
        docker volume create bw-storage > /dev/null
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "🐳 Failed to create the bw-storage volume"
            exit 1
        fi

        # bw-db is owned by whichever database compose the spec picked, and on SQLite there is
        # none -- yet the API, worker and scheduler all declare it external, so they refuse to
        # start with "network bw-db declared as external, but could not be found". It only ever
        # worked because a previous run had left the network behind. Same subnet as the database
        # composes, which pin static addresses in it.
        if ! docker network inspect bw-db > /dev/null 2>&1 ; then
            docker network create --subnet 10.10.10.0/24 bw-db > /dev/null
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "START" "❌" "🐳 Failed to create the bw-db network"
                exit 1
            fi
        fi

        compose_up "tests/docker/docker-compose.api.yml" "API" || exit 1
        compose_up "tests/docker/docker-compose.worker.yml" "worker" || exit 1
    else
        log "START" "ℹ️ " "🐳 BunkerWeb $BW_VERSION predates the worker and the API, starting neither"
    fi

    docker compose -f tests/docker/docker-compose.scheduler.yml up -d
    # shellcheck disable=SC2181
    if [ $? -ne 0 ] ; then
        log "START" "⚠️" "🐳 Up failed for scheduler, retrying ..."
        docker compose -f tests/docker/docker-compose.scheduler.yml down -v
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "🐳 Down failed for scheduler"
            exit 1
        fi
        docker compose -f tests/docker/docker-compose.scheduler.yml up -d
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "🐳 Up failed for scheduler"
            exit 1
        fi
    fi

    if [ "$integration" == "Autoconf" ] ; then
        docker compose -f tests/docker/docker-compose.autoconf.yml up -d
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "⚠️" "🔩 Up failed for autoconf, retrying ..."
            docker compose -f tests/docker/docker-compose.autoconf.yml down -v
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "START" "❌" "🔩 Down failed for autoconf"
                exit 1
            fi
            docker compose -f tests/docker/docker-compose.autoconf.yml up -d
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "START" "❌" "🔩 Up failed for autoconf"
                exit 1
            fi
        fi

        robust_docker_pull "tests/misc/docker/docker-socket-proxy.yml" "bw-docker"
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "🐳 Pull failed for bw-docker after multiple attempts"
            exit 1
        fi

        docker compose -f tests/misc/docker/docker-socket-proxy.yml up -d
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "⚠️" "🐳 Up failed for bw-docker, retrying ..."
            docker compose -f tests/misc/docker/docker-socket-proxy.yml down -v
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "START" "❌" "🐳 Down failed for bw-docker"
                exit 1
            fi
            docker compose -f tests/misc/docker/docker-socket-proxy.yml up -d
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "START" "❌" "🐳 Up failed for bw-docker"
                exit 1
            fi
        fi
    fi

    if [ "$type" == "ui" ] ; then
        docker compose -f tests/docker/docker-compose.ui.yml up -d
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "⚠️" "🐳 Up failed for UI, retrying ..."
            docker compose -f tests/docker/docker-compose.ui.yml down -v
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "START" "❌" "🐳 Down failed for UI"
                exit 1
            fi
            docker compose -f tests/docker/docker-compose.ui.yml up -d
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "START" "❌" "🐳 Up failed for UI"
                exit 1
            fi
        fi
    fi
elif [ "$integration" == "All-in-one" ] ; then
    docker compose -f tests/docker/docker-compose.all-in-one.yml up -d
    # shellcheck disable=SC2181
    if [ $? -ne 0 ] ; then
        log_port_holders
        log "START" "⚠️" "🍱 Up failed for BunkerWeb All-in-one, retrying ..."
        docker compose -f tests/docker/docker-compose.all-in-one.yml down -v
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "🍱 Down failed for BunkerWeb All-in-one"
            exit 1
        fi
        docker compose -f tests/docker/docker-compose.all-in-one.yml up -d
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "🍱 Up failed for BunkerWeb All-in-one"
            exit 1
        fi
    fi

    need_socket=$(redis_cli get need_socket)
    # shellcheck disable=SC2181
    if [ $? -ne 0 ] ; then
        need_socket=0
    fi

    if [ "$need_socket" == "1" ] ; then
        robust_docker_pull "tests/misc/docker/docker-socket-proxy.yml" "bw-docker"
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "🐳 Pull failed for bw-docker after multiple attempts"
            exit 1
        fi

        docker compose -f tests/misc/docker/docker-socket-proxy.yml up -d
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "⚠️" "🐳 Up failed for bw-docker, retrying ..."
            docker compose -f tests/misc/docker/docker-socket-proxy.yml down -v
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "START" "❌" "🐳 Down failed for bw-docker"
                exit 1
            fi
            docker compose -f tests/misc/docker/docker-socket-proxy.yml up -d
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "START" "❌" "🐳 Up failed for bw-docker"
                exit 1
            fi
        fi
    fi
elif [ "$integration" == "Kubernetes" ] ; then
    # Apply manifests via Kustomize for dynamic image tags
    KZ_DIR="/tmp/kustomize-bunkerweb"
    rm -rf "$KZ_DIR"
    mkdir -p "$KZ_DIR"

    if [ "$BW_VERSION" == "tests" ] ; then
        NEW_PREFIX="localhost:5000/bunkerity"
        NEW_TAG="tests"
    else
        NEW_PREFIX="bunkerity"
        NEW_TAG="$BW_VERSION"
    fi

    # Copy resources locally because kustomize forbids absolute paths from outside the root
    cp tests/k8s/bunkerweb.yml "$KZ_DIR/bunkerweb.yml"
    # The API is applied for every type: the 1.7 scheduler dispatches its jobs through
    # it, so a cluster without it runs none.
    cp tests/k8s/bunkerweb-api.yml "$KZ_DIR/bunkerweb-api.yml"
    if [ "$type" == "ui" ] ; then
        cp tests/k8s/bunkerweb-ui.yml "$KZ_DIR/bunkerweb-ui.yml"
    fi

    {
        echo "resources:";
        echo "- bunkerweb.yml";
        echo "- bunkerweb-api.yml";
        if [ "$type" == "ui" ] ; then
            echo "- bunkerweb-ui.yml";
        fi
        echo "images:";
        echo "- name: localhost:5000/bunkerity/bunkerweb";
        echo "  newName: ${NEW_PREFIX}/bunkerweb";
        echo "  newTag: ${NEW_TAG}";
        echo "- name: localhost:5000/bunkerity/bunkerweb-autoconf";
        echo "  newName: ${NEW_PREFIX}/bunkerweb-autoconf";
        echo "  newTag: ${NEW_TAG}";
        echo "- name: localhost:5000/bunkerity/bunkerweb-scheduler";
        echo "  newName: ${NEW_PREFIX}/bunkerweb-scheduler";
        echo "  newTag: ${NEW_TAG}";
        echo "- name: localhost:5000/bunkerity/bunkerweb-api";
        echo "  newName: ${NEW_PREFIX}/bunkerweb-api";
        echo "  newTag: ${NEW_TAG}";
        echo "- name: localhost:5000/bunkerity/bunkerweb-worker";
        echo "  newName: ${NEW_PREFIX}/bunkerweb-worker";
        echo "  newTag: ${NEW_TAG}";
        if [ "$type" == "ui" ] ; then
            echo "- name: localhost:5000/bunkerity/bunkerweb-ui";
            echo "  newName: ${NEW_PREFIX}/bunkerweb-ui";
            echo "  newTag: ${NEW_TAG}";
        fi
        # The worker was born in 1.7 and `bunkerity/bunkerweb-worker` does not exist on the
        # registry for any earlier tag -- the "from" half of the upgrade spec therefore pinned
        # bunkerity/bunkerweb-worker:1.6.14, sat in ImagePullBackOff, and the readiness wait
        # (every pod in the bunkerweb namespace) timed out after 420s before a single action ran.
        # Drop the deployment for a pre-1.7 stack; the upgrade re-applies with it. The Docker
        # branch gates on the same helper.
        if ! stack_has_worker ; then
            echo "patches:";
            echo "- target:";
            echo "    group: apps";
            echo "    version: v1";
            echo "    kind: Deployment";
            echo "    name: bunkerweb-worker";
            echo "  patch: |";
            echo "    \$patch: delete";
            echo "    apiVersion: apps/v1";
            echo "    kind: Deployment";
            echo "    metadata:";
            echo "      name: bunkerweb-worker";
            echo "      namespace: bunkerweb";
        fi
    } > "$KZ_DIR/kustomization.yaml"

    if ! stack_has_worker ; then
        log "START" "ℹ️ " "☸️ BunkerWeb $BW_VERSION predates the worker, deploying without it"
    fi

    kubectl apply -k "$KZ_DIR"
    # shellcheck disable=SC2181
    if [ $? -ne 0 ] ; then
        log "START" "❌" "☸️ Apply failed for BunkerWeb (kustomize)"
        exit 1
    fi

    # Cleanup temporary kustomize directory
    rm -rf "$KZ_DIR"

    kubectl apply -f tests/misc/k8s/lb.yml
    # shellcheck disable=SC2181
    if [ $? -ne 0 ] ; then
        log "START" "❌" "☸️ Apply failed for lb"
        exit 1
    fi

    kubectl apply -f /tmp/secrets.yml
    # shellcheck disable=SC2181
    if [ $? -ne 0 ] ; then
        log "START" "❌" "☸️ Apply failed for secrets"
        exit 1
    fi

    if [ "$type" == "ui" ] ; then
        kubectl apply -f /tmp/secrets-ui.yml
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "☸️ Apply failed for secrets-ui"
            exit 1
        fi
    fi

    kubectl apply -f /tmp/secrets-api.yml
    # shellcheck disable=SC2181
    if [ $? -ne 0 ] ; then
        log "START" "❌" "☸️ Apply failed for secrets-api"
        exit 1
    fi
else
    apply_example_variables_env || exit 1

    if [ -f /tmp/example_stack.txt ] ; then
        # Provision before the units start, which is also the order a reader follows: install the
        # package, write variables.env, run the setup script, start. Two of these scripts install
        # haproxy in front of BunkerWeb and stop the service to do it — run after the start, they
        # would simply leave it stopped.
        example_hook setup "$integration" || exit 1
    fi

    if $IS_FREEBSD ; then
        service bunkerweb start
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "🐚 Start failed for BunkerWeb"
            exit 1
        fi

        service bunkerweb_scheduler start
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "🐚 Start failed for BunkerWeb Scheduler"
            exit 1
        fi

        if [ "$type" == "ui" ] ; then
            service bunkerweb_ui start
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "START" "❌" "🐚 Start failed for BunkerWeb UI"
                exit 1
            fi
        elif [ "$type" == "api" ] ; then
            service bunkerweb_api start
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "START" "❌" "🐚 Start failed for BunkerWeb API"
                exit 1
            fi
        fi
    else
        docker exec -u 0 bunkerweb-linux systemctl start bunkerweb
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "🐧 Start failed for BunkerWeb"
            exit 1
        fi

        # Since 1.7 the API and the worker are part of every stack, not only a `type: api` run:
        # the scheduler owns no database access of its own, it reaches the API, which queues each
        # job on the broker for the worker. Started before the scheduler, which waits for the API
        # to answer; the API in turn waits for the database the scheduler pre-initialises, so
        # neither order deadlocks.
        for unit in bunkerweb-api bunkerweb-worker bunkerweb-worker-heavy ; do
            docker exec -u 0 bunkerweb-linux systemctl start "$unit"
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "START" "❌" "🐧 Start failed for $unit"
                exit 1
            fi
        done

        docker exec -u 0 bunkerweb-linux systemctl start bunkerweb-scheduler
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "🐧 Start failed for BunkerWeb Scheduler"
            exit 1
        fi

        if [ "$type" == "ui" ] ; then
            docker exec -u 0 bunkerweb-linux systemctl start bunkerweb-ui
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "START" "❌" "🐧 Start failed for BunkerWeb UI"
                exit 1
            fi
        fi
    fi
fi

restart_crowdsec=$(redis_cli get restart_crowdsec)
# shellcheck disable=SC2181
if [ $? -ne 0 ] ; then
    log "START" "❌" "💽 Failed to get restart_crowdsec from redis server"
    exit 1
fi

if [ "$integration" != "All-in-one" ] && [ "$restart_crowdsec" == "1" ] ; then
    docker compose -f tests/misc/docker/crowdsec.yml down
    # shellcheck disable=SC2181
    if [ $? -ne 0 ] ; then
        log "UTILS" "❌" "🦙 Failed to stop CrowdSec"
        return 1
    fi

    docker compose -f tests/misc/docker/crowdsec.yml up -d
    # shellcheck disable=SC2181
    if [ $? -ne 0 ] ; then
        log "UTILS" "❌" "🦙 Failed to start CrowdSec"
        return 1
    fi

    docker compose -f tests/misc/docker/crowdsec.yml exec crowdsec cscli hub update
    # shellcheck disable=SC2181
    if [ $? -ne 0 ] ; then
        log "UTILS" "❌" "🦙 Failed to update CrowdSec hub"
        return 1
    fi

    redis_cli set restart_crowdsec 0 > /dev/null
    # shellcheck disable=SC2181
    if [ $? -ne 0 ] ; then
        log "UTILS" "❌" "🦙 Failed to set restart_crowdsec flag in redis server"
        return 1
    fi
fi

if [ -f /tmp/example_stack.txt ] && [ "$integration" != "Docker" ] ; then
    # Autoconf and Kubernetes examples carry only their application layer: their services
    # configure BunkerWeb through container labels or ingress annotations, and the stack
    # they attach to is the one started above. They take the slot the generated
    # services.yml would have used.
    example_stack="$(cat /tmp/example_stack.txt)"
    # Linux ran its hook before the units started, further up.
    if [ "$integration" != "Linux" ] ; then
        example_hook setup "$integration" || exit 1
    fi
    log "START" "ℹ️ " "📕 Deploying example services from $example_stack ..."

    if [ "$integration" == "Kubernetes" ] ; then
        kubectl apply -f "$example_stack"
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "📕 Apply failed for the example services"
            exit 1
        fi
    elif [ "$integration" == "Linux" ] ; then
        # A Linux example has no application layer to compose: the app is files under
        # /var/www/html served by php-fpm, and BunkerWeb is the package already installed in
        # the systemd container. Its docker-compose.yml is the Docker recipe and declares
        # BunkerWeb itself -- bringing it up here would start a second instance fighting the
        # packaged one for :80 and :443. The example's own variables.env is the configuration,
        # which is the whole point of running the example the way a reader would.
        # The configuration and the web root were both installed before the services started,
        # further up. Nothing to deploy here.
        :
    else
        compose_up "$example_stack" "example services" "📕" || exit 1
    fi
elif [ -f /tmp/services.yml ] ; then
    if [ "$integration" == "Swarm" ] ; then
        # Already deployed: swarm_deploy folded the converted services.yml into the stack, because
        # SwarmController discovers SERVICES and would never see a standalone container.
        :
    elif [ "$integration" == "Kubernetes" ] ; then
        kubectl apply -f /tmp/services.yml
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "☸️ Apply failed for services"
            exit 1
        fi
    else
        robust_docker_pull "/tmp/services.yml" "dockerized services"
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "❌" "🐳 Pull failed for dockerized services after multiple attempts"
            exit 1
        fi

        docker compose -f /tmp/services.yml up -d
        # shellcheck disable=SC2181
        if [ $? -ne 0 ] ; then
            log "START" "⚠️" "🐳 Up failed for dockerized services, retrying ..."
            cleanup_stack
            docker compose -f /tmp/services.yml up -d
            # shellcheck disable=SC2181
            if [ $? -ne 0 ] ; then
                log "START" "❌" "🐳 Up failed for dockerized services"
                exit 1
            fi
        fi
    fi
fi
