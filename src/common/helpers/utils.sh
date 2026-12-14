#!/bin/bash

# Ensure common FreeBSD/Linux local binary paths are available in non-interactive contexts
# (e.g. pkg post-install scripts, rc.d service execution).
if ! echo ":$PATH:" | grep -q ":/usr/local/bin:"; then
	export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:$PATH"
fi

# Helper to find the highest available Python binary
function get_python_bin() {
	local python_bin="/usr/local/bin/python3"

	resolve_python_cmd() {
		local candidate="$1"
		if command -v "$candidate" >/dev/null 2>&1; then
			command -v "$candidate"
			return 0
		fi
		for prefix in /usr/local/bin /usr/bin /bin; do
			if [ -x "${prefix}/${candidate}" ]; then
				echo "${prefix}/${candidate}"
				return 0
			fi
		done
		return 1
	}

	# Prefer the interpreter version used to build bundled deps (deduced from compiled wheels)
	local deps_path="/usr/share/bunkerweb/deps/python"
	if [ -d "$deps_path" ]; then
		local abi_tag
		abi_tag=$(
			find "$deps_path" -maxdepth 2 -type f -name "*cpython-3*.so" 2>/dev/null \
			| sed -nE 's/.*cpython-(3[0-9]{2}).*/\1/p' \
			| sort -r \
			| head -n 1
		)

		if [ -n "$abi_tag" ]; then
			local deps_version="3.${abi_tag:1}"
			if resolved_python=$(resolve_python_cmd "python${deps_version}"); then
				echo "$resolved_python"
				return
			fi
		fi
	fi

	for version in 3.14 3.13 3.12 3.11 3.10; do
		if resolved_python=$(resolve_python_cmd "python${version}"); then
			echo "$resolved_python"
			return
		fi
	done

	if resolved_python=$(resolve_python_cmd "python3"); then
		echo "$resolved_python"
		return
	fi

	echo "$python_bin"
}

# Resolve the Python site-packages path used by BunkerWeb packaging.
function get_bunkerweb_pythonpath() {
	if [ -d /usr/share/bunkerweb/deps/python ]; then
		echo "/usr/share/bunkerweb/deps/python"
		return
	fi
	if [ -d /usr/share/bunkerweb/deps ]; then
		echo "/usr/share/bunkerweb/deps"
		return
	fi
	echo "/usr/share/bunkerweb/deps/python"
}

# Resolve nginx binary path across Linux and FreeBSD.
function get_nginx_bin() {
	if command -v nginx >/dev/null 2>&1; then
		command -v nginx
		return
	fi
	if [ -x /usr/sbin/nginx ]; then
		echo "/usr/sbin/nginx"
		return
	fi
	echo "/usr/local/sbin/nginx"
}

# Resolve nginx config directory across Linux and FreeBSD.
function get_nginx_conf_dir() {
	if [ "$(uname)" = "FreeBSD" ] && [ -d /usr/local/etc/nginx ]; then
		echo "/usr/local/etc/nginx"
		return
	fi

	if [ -d /etc/nginx ]; then
		if [ -L /etc/nginx ]; then
			local nginx_target
			nginx_target=$(readlink /etc/nginx 2>/dev/null)
			if [ -n "$nginx_target" ]; then
				case "$nginx_target" in
					/*)
						[ -d "$nginx_target" ] && { echo "$nginx_target"; return; }
						;;
					*)
						[ -d "/etc/${nginx_target}" ] && { echo "/etc/${nginx_target}"; return; }
						;;
				esac
			fi
		fi
		echo "/etc/nginx"
		return
	fi

	if [ -d /usr/local/etc/nginx ]; then
		echo "/usr/local/etc/nginx"
		return
	fi

	echo "/etc/nginx"
}

# Succeeds when an env file key would change how a program is found, loaded or run, or how the
# shell itself behaves. The service wrappers read env files that the nginx user can write while
# they run as root, so these names must never come from a file: they are not BunkerWeb settings.
function is_execution_env_key() {
	case "$1" in
		PATH | HOME | SHELL | ENV | IFS | PS[0-9] | CDPATH | SHELLOPTS | PROMPT_COMMAND | GLOBIGNORE) return 0 ;;
		PYTHON* | LD_* | BASH* | GCONV_PATH | GLIBC_* | MALLOC_* | OPENSSL_*) return 0 ;;
		TMPDIR | TMP | TEMP | LOCPATH | NLSPATH | TZDIR | HOSTALIASES | LOCALDOMAIN | RES_OPTIONS) return 0 ;;
		UID | EUID | PPID | PWD | OLDPWD | USER | LOGNAME) return 0 ;;
	esac
	return 1
}

# Export key/value pairs from a simple env file (KEY=VALUE lines).
# Keys that change program execution (see is_execution_env_key) are skipped with a warning
# naming the key only.
function export_env_file() {
	local env_file=$1
	[ -f "$env_file" ] || return 0
	# `|| [ -n "$key" ]`: `read` returns non-zero on a final line with no trailing newline,
	# which ends the loop BEFORE the body runs -- so the last variable of such a file was
	# silently never exported. Every consumer of this helper was affected: an
	# /etc/bunkerweb/variables.env whose last line is `API_TOKEN=...` left the API with no
	# token at all, so the scheduler's Bearer never matched and every one of its calls came
	# back 401 Unauthorized, reported as a read-only database.
	while IFS='=' read -r key value || [ -n "$key" ]; do
		[[ -z "$key" || "$key" =~ ^# ]] && continue
		key=$(echo "$key" | xargs)
		[[ -z "$key" ]] && continue
		# Skip keys that are not valid shell identifiers (e.g. dotted multisite
		# settings like www.example.com_USE_REVERSE_PROXY). Bash refuses to export
		# them and would emit "not a valid identifier" errors. These are read
		# directly from variables.env as a file by the Python config layer, so they
		# do not need to be present in the shell environment.
		if [[ ! "$key" =~ ^[a-zA-Z_][a-zA-Z0-9_]*$ ]]; then
			continue
		fi
		if is_execution_env_key "$key"; then
			log "ENV" "⚠️" "Ignoring $key from $env_file: it changes how programs are executed and is not a BunkerWeb setting" >&2
			continue
		fi
		export "$key=$value"
	done < "$env_file"
}

# Print a new root-owned directory that other users can read but not change. It sits directly
# under the sticky /tmp (never under TMPDIR, and never under /var/tmp/bunkerweb, which the nginx
# user owns) so nothing can pre-create, rename or replace what root writes into it.
function create_private_tmpdir() {
	local dir
	dir=$(mktemp -d /tmp/bunkerweb.XXXXXX) || return 1
	chmod 755 "$dir" || {
		rmdir "$dir"
		return 1
	}
	echo "$dir"
}

# Execute a command as the nginx user using the safest available helper
function run_as_nginx() {
	# None of the helpers below resets HOME: setpriv and runuser leave the environment
	# alone, sudo -E and su -m preserve it on purpose. The services run as root, so the
	# nginx-uid process would inherit HOME=/root and anything resolving a dotfile from it
	# fails on permissions, libpq looking up $HOME/.postgresql/postgresql.crt being the
	# one that breaks database connections. /var/lib/bunkerweb is chown'd to nginx by
	# src/linux/scripts/postinstall.sh, which is what makes it a usable HOME.
	local nginx_home="/var/lib/bunkerweb"

	if command -v setpriv >/dev/null 2>&1; then
		setpriv --reuid=nginx --regid=nginx --init-groups --inh-caps=-all -- env "HOME=$nginx_home" "$@"
		return $?
	fi

	if command -v runuser >/dev/null 2>&1; then
		runuser -u nginx -- env "HOME=$nginx_home" "$@"
		return $?
	fi

	if command -v sudo >/dev/null 2>&1; then
		sudo -n -E -u nginx -g nginx -- env "HOME=$nginx_home" "$@"
		return $?
	fi

	if command -v su >/dev/null 2>&1; then
		local cmd_escaped
		cmd_escaped=$(printf "%q " "$@")
		su -m nginx -c "env HOME=$(printf "%q" "$nginx_home") $cmd_escaped"
		return $?
	fi

	return 1
}

# check rx or rwx permissions on a folder
function check_permissions() {
	if [ "$1" = "rx" ] ; then
		[ -r "$2" ] && [ -x "$2" ]
		return $?
	fi
	[ -r "$2" ] && [ -x "$2" ] && [ -w "$2" ]
	return $?
}

# replace pattern in file
function replace_in_file() {
	# escape slashes
	pattern=$(echo "$2" | sed "s/\//\\\\\//g")
	replace=$(echo "$3" | sed "s/\//\\\\\//g")
	sed "s/$pattern/$replace/g" "$1" > /tmp/sed
	cat /tmp/sed > "$1"
	rm /tmp/sed
}

# convert space separated values to LUA
function spaces_to_lua() {
	for element in $1 ; do
		if [ "$result" = "" ] ; then
			result="\"${element}\""
		else
			result="${result}, \"${element}\""
		fi
	done
	echo "$result"
}

# convert size value (bytes or human-readable) to bytes
# supported units: B, K, KB, KiB, M, MB, MiB, G, GB, GiB, T, TB, TiB
function parse_size_to_bytes() {
	local raw_value="$1"
	local normalized number unit multiplier bytes

	normalized=$(echo "$raw_value" | tr -d '[:space:]')
	[ -n "$normalized" ] || return 1

	if [[ ! "$normalized" =~ ^([0-9]+([.][0-9]+)?)([A-Za-z]*)$ ]]; then
		return 1
	fi

	number="${BASH_REMATCH[1]}"
	unit=$(echo "${BASH_REMATCH[3]}" | tr '[:upper:]' '[:lower:]')

	case "$unit" in
		"" | "b") multiplier=1 ;;
		"k" | "kb" | "ki" | "kib") multiplier=1024 ;;
		"m" | "mb" | "mi" | "mib") multiplier=$((1024 * 1024)) ;;
		"g" | "gb" | "gi" | "gib") multiplier=$((1024 * 1024 * 1024)) ;;
		"t" | "tb" | "ti" | "tib") multiplier=$((1024 * 1024 * 1024 * 1024)) ;;
		*) return 1 ;;
	esac

	bytes=$(awk -v value="$number" -v factor="$multiplier" 'BEGIN {
		result = value * factor
		if (result <= 0) {
			print 0
		} else {
			printf "%d", result
		}
	}')

	if [[ ! "$bytes" =~ ^[0-9]+$ ]] || [ "$bytes" -le 0 ]; then
		return 1
	fi

	echo "$bytes"
}

# check if at least one env var (global or multisite) has a specific value
function has_value() {
	nginx_conf_dir=$(get_nginx_conf_dir)
	[ -d "$nginx_conf_dir" ] || return 0
	envs=$(find "$nginx_conf_dir" -name "*.env")
	for file in $envs ; do
		if [ "$(grep "^${1}=${2}$" "$file")" != "" ] ; then
			echo "$file"
		fi
	done
}

# log to stdout
function log() {
	when="$(date '+[%Y-%m-%d %H:%M:%S]')"
	category="$1"
	severity="$2"
	message="$3"
	echo "$when - $category - $severity - $message"
}

# get only interesting env (var=value)
function get_env() {
for var_name in $(python3 -c 'import os ; [print(k) for k in os.environ]') ; do
	filter=$(echo -n "$var_name" | sed -r 's/^(HOSTNAME|PWD|PKG_RELEASE|NJS_VERSION|SHLVL|PATH|_|NGINX_VERSION|HOME|([0-9a-z\.\-]*)_?CUSTOM_CONF_(HTTP|SERVER_STREAM|STREAM|DEFAULT_SERVER_HTTP|SERVER_HTTP|MODSEC_CRS|MODSEC|CRS_PLUGINS_BEFORE|CRS_PLUGINS_AFTER)_(.*))$//g')
	if [ "$filter" != "" ] ; then
        var_value=$(python3 -c "import os ; print(os.environ['${var_name}'])")
		echo "${var_name}=${var_value}"
	fi
done
}

# Function to handle Docker secrets
#
# Reads /run/secrets and exports each file as an environment variable named after the file,
# uppercased. `BW_DOCKER_SECRETS_DIR` overrides the directory; it exists so this can be tested
# without a container and is not something a deployment should set.
#
# A secret whose FILENAME is not a valid shell identifier is skipped, not exported. Certificate
# material is the case that matters: the natural name for a key secret is `example.com.key`, which
# uppercases to `EXAMPLE.COM.KEY`, and `export` refuses that -- as it does any name with a dot or a
# dash, e.g. `db-password`. Two things went wrong before this guard existed, and only the first was
# visible: `src/worker/entrypoint.sh` runs `set -e`, so the failed `export` killed the worker at
# boot; and in ALL entrypoints, `export` prints the whole rejected assignment to stderr, so the
# secret's own contents were written into the container log. The file is still mounted either way
# -- read such a secret by its path, which is what the customcert settings take.
function handle_docker_secrets() {
	local secrets_dir="${BW_DOCKER_SECRETS_DIR:-/run/secrets}"
	if [ -d "$secrets_dir" ]; then
		log "ENTRYPOINT" "ℹ️" "Processing Docker secrets from $secrets_dir ..."
		for secret_file in "$secrets_dir"/*; do
			if [ -f "$secret_file" ]; then
				local secret_name
				secret_name=$(basename "$secret_file")
				local secret_variable="${secret_name^^}"
				if [[ ! "$secret_variable" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
					# Names the FILE, never the value: this branch exists because the value used
					# to end up in the log.
					log "ENTRYPOINT" "⚠️" "Skipped Docker secret $secret_name: not a valid environment variable name, read it by path instead"
					continue
				fi
				local secret_value
				secret_value=$(cat "$secret_file")
				# Export the secret as an environment variable (uppercase)
				export "$secret_variable"="$secret_value"
				log "ENTRYPOINT" "ℹ️" "Loaded Docker secret: $secret_variable"
			fi
		done
	fi
}

# Load-or-generate an internal self-signed certificate (EC secp384r1 / SHA-512 /
# 10 years, catch-all CN=www.example.org). Shared core for the internal
# default-server and API-server certs. Args: <cert_file> <key_file> <log_tag>.
#
# The certs are self-provisioned into the persistent, never-shipped
# /var/lib/bunkerweb BEFORE nginx renders/starts, so the HTTPS blocks always have
# a cert on disk regardless of the scheduler/worker/broker — killing the
# first-boot race and fixing the no-worker integrations (Linux/k8s/Swarm/FreeBSD).
# Idempotent: regenerates only when the files are missing, the cert expires within
# 30 days, or the key/cert pair is torn (mismatched pubkey from an interrupted run,
# which would pass checkend but fail nginx load).
function _generate_self_signed_cert() {
	local cert_file="$1"
	local key_file="$2"
	local log_tag="$3"
	local cert_dir
	cert_dir=$(dirname "$cert_file") || return 1

	local openssl_bin
	if ! openssl_bin=$(command -v openssl 2>/dev/null); then
		log "$log_tag" "❌" "OpenSSL is required to provision the internal certificate"
		return 1
	fi

	if [ -f "$cert_file" ] && [ -f "$key_file" ] \
		&& "$openssl_bin" x509 -checkend 2592000 -noout -in "$cert_file" >/dev/null 2>&1 \
		&& [ "$("$openssl_bin" x509 -in "$cert_file" -noout -pubkey 2>/dev/null)" = "$("$openssl_bin" pkey -in "$key_file" -pubout 2>/dev/null)" ]; then
		if ! chmod 600 "$key_file"; then
			log "$log_tag" "❌" "Failed to secure the internal certificate private key"
			return 1
		fi
		return
	fi

	log "$log_tag" "ℹ️" "Generating internal self-signed certificate ..."
	if ! mkdir -p "$cert_dir"; then
		log "$log_tag" "❌" "Failed to create the internal certificate directory"
		return 1
	fi

	local cert_name key_name
	cert_name=$(basename "$cert_file") || return 1
	key_name=$(basename "$key_file") || return 1
	# Sweep any stale temp files left by a previous interrupted run.
	if ! rm -f "${cert_dir}/.${cert_name}."* "${cert_dir}/.${key_name}."* 2>/dev/null; then
		log "$log_tag" "❌" "Failed to clean stale internal certificate files"
		return 1
	fi

	local conf_file tmp_cert tmp_key
	conf_file=$(mktemp) || return 1
	tmp_cert=$(mktemp "${cert_dir}/.${cert_name}.XXXXXX") || { rm -f "$conf_file"; return 1; }
	tmp_key=$(mktemp "${cert_dir}/.${key_name}.XXXXXX") || { rm -f "$conf_file" "$tmp_cert"; return 1; }

	if ! cat > "$conf_file" <<'EOF'
[req]
distinguished_name = req_distinguished_name
req_extensions = v3_req
prompt = no

[req_distinguished_name]
C = AU
ST = Some-State
O = Internet Widgits Pty Ltd
CN = www.example.org

[v3_req]
keyUsage = critical, digitalSignature, keyEncipherment, keyAgreement
extendedKeyUsage = serverAuth
subjectAltName = @alt_names
basicConstraints = critical, CA:false

[alt_names]
DNS.1 = www.example.org
EOF
	then
		rm -f "$conf_file" "$tmp_cert" "$tmp_key"
		return 1
	fi

	# -extensions v3_req is required for the [v3_req] SAN/keyUsage/EKU/basicConstraints
	# block to apply to an -x509 cert (req_extensions alone only affects CSRs).
	if ! "$openssl_bin" req -nodes -x509 -newkey ec -pkeyopt ec_paramgen_curve:secp384r1 \
		-keyout "$tmp_key" -out "$tmp_cert" -days 3650 -sha512 -config "$conf_file" -extensions v3_req >/dev/null 2>&1; then
		log "$log_tag" "❌" "Failed to generate internal self-signed certificate"
		rm -f "$conf_file" "$tmp_cert" "$tmp_key"
		return 1
	fi

	if ! "$openssl_bin" x509 -noout -in "$tmp_cert" >/dev/null 2>&1 \
		|| [ "$("$openssl_bin" x509 -in "$tmp_cert" -noout -pubkey 2>/dev/null)" != "$("$openssl_bin" pkey -in "$tmp_key" -pubout 2>/dev/null)" ] \
		|| ! chmod 600 "$tmp_key" \
		|| ! mv -f "$tmp_cert" "$cert_file" \
		|| ! mv -f "$tmp_key" "$key_file" \
		|| ! chmod 600 "$key_file" \
		|| ! "$openssl_bin" x509 -checkend 2592000 -noout -in "$cert_file" >/dev/null 2>&1 \
		|| [ "$("$openssl_bin" x509 -in "$cert_file" -noout -pubkey 2>/dev/null)" != "$("$openssl_bin" pkey -in "$key_file" -pubout 2>/dev/null)" ]; then
		log "$log_tag" "❌" "Failed to install a valid internal certificate"
		rm -f "$conf_file" "$tmp_cert" "$tmp_key"
		return 1
	fi

	if ! rm -f "$conf_file"; then
		log "$log_tag" "❌" "Failed to clean the internal certificate configuration"
		return 1
	fi

	return
}

# The internal default-server cert is config-free (catch-all CN=www.example.org),
# the bootstrap/fallback leaf of every vhost — always generated. Replaces the
# retired `default-server-cert` job.
function generate_default_server_cert() {
	_generate_self_signed_cert "/var/lib/bunkerweb/default-server-cert.pem" "/var/lib/bunkerweb/default-server-cert.key" "DEFAULT-SERVER-CERT"
}

# The internal API-server cert secures the instance's internal API listener
# (api.conf, consumed only when API_LISTEN_HTTPS=yes). Self-provisioned here so
# HTTPS is available from the first render with no scheduler/worker/broker,
# keeping the private key on the instance (never in the DB, never pushed in
# cleartext). Replaces the retired `api-server-cert` job. No-op unless HTTPS is on.
function generate_api_server_cert() {
	[ "${API_LISTEN_HTTPS:-no}" = "yes" ] || return 0
	_generate_self_signed_cert "/var/lib/bunkerweb/api-server-cert.pem" "/var/lib/bunkerweb/api-server-cert.key" "API-SERVER-CERT"
}

# ============================================================================
# Cross-platform init system detection and service management
# Supports: systemd (Linux), rc.d (FreeBSD)
#
# DO NOT DELETE THE rc.d HALF ON A `grep -i freebsd` SWEEP.
# The in-repo FreeBSD *packaging* lane was removed in 1.7 (FreeBSD is served by the
# official www/bunkerweb port, which builds from the source tarball). The *runtime*
# still targets FreeBSD, and this is shared code: detect_init_system() and every
# rcd_* helper below serve the same call sites as the systemd path. Removing the
# FreeBSD branches here would gut a Linux helper, not clean up a dead platform.
# Same applies to src/common/confs/nginx.conf (kqueue), src/linux/scripts/start.sh
# and src/bw/lua/bunkerweb/api.lua.
# ============================================================================

# Detect the init system in use
# Returns: "systemd", "rcd", or "unknown"
function detect_init_system() {
	if [ "$(uname)" = "FreeBSD" ]; then
		echo "rcd"
		return
	fi
	if command -v systemctl >/dev/null 2>&1 && systemctl --version >/dev/null 2>&1; then
		echo "systemd"
		return
	fi
	# Fallback check for rc.d (FreeBSD-style)
	if [ -d /usr/local/etc/rc.d ] || [ -d /etc/rc.d ]; then
		echo "rcd"
		return
	fi
	echo "unknown"
}

# Convert service name for rc.d (replace hyphens with underscores)
function rcd_service_name() {
	echo "$1" | tr '-' '_'
}

# Return the rc.conf.d file path for a given rc.d service.
function rcd_conf_file() {
	echo "/etc/rc.conf.d/$1"
}

# Check if a service is enabled
function service_is_enabled() {
	local service_name="$1"
	local init_system
	init_system=$(detect_init_system)

	case "$init_system" in
		systemd)
			systemctl is-enabled --quiet "$service_name" 2>/dev/null
			return $?
			;;
		rcd)
			local rcd_name rcd_conf enabled_value
			rcd_name=$(rcd_service_name "$service_name")
			rcd_conf=$(rcd_conf_file "$rcd_name")
			if [ -f "$rcd_conf" ]; then
				enabled_value=$(sysrc -f "$rcd_conf" -n "${rcd_name}_enable" 2>/dev/null || true)
				echo "$enabled_value" | grep -qi "yes"
				return $?
			fi
			sysrc -n "${rcd_name}_enable" 2>/dev/null | grep -qi "yes"
			return $?
			;;
		*)
			return 1
			;;
	esac
}

# Check if a service is currently running
function service_is_running() {
	local service_name="$1"
	local init_system
	init_system=$(detect_init_system)

	case "$init_system" in
		systemd)
			systemctl is-active --quiet "$service_name" 2>/dev/null
			return $?
			;;
		rcd)
			local rcd_name
			rcd_name=$(rcd_service_name "$service_name")
			service "$rcd_name" status >/dev/null 2>&1
			return $?
			;;
		*)
			return 1
			;;
	esac
}

# Enable a service (set to start on boot)
function service_enable() {
	local service_name="$1"
	local init_system
	init_system=$(detect_init_system)

	case "$init_system" in
		systemd)
			systemctl enable "$service_name" 2>/dev/null
			return $?
			;;
		rcd)
			local rcd_name rcd_conf
			rcd_name=$(rcd_service_name "$service_name")
			rcd_conf=$(rcd_conf_file "$rcd_name")
			mkdir -p /etc/rc.conf.d
			sysrc -f "$rcd_conf" "${rcd_name}_enable=YES" >/dev/null 2>&1
			return $?
			;;
		*)
			return 1
			;;
	esac
}

# Disable a service (do not start on boot)
function service_disable() {
	local service_name="$1"
	local init_system
	init_system=$(detect_init_system)

	case "$init_system" in
		systemd)
			systemctl disable "$service_name" 2>/dev/null
			return $?
			;;
		rcd)
			local rcd_name rcd_conf
			rcd_name=$(rcd_service_name "$service_name")
			rcd_conf=$(rcd_conf_file "$rcd_name")
			mkdir -p /etc/rc.conf.d
			sysrc -f "$rcd_conf" "${rcd_name}_enable=NO" >/dev/null 2>&1
			return $?
			;;
		*)
			return 1
			;;
	esac
}

# Start a service
function service_start() {
	local service_name="$1"
	local init_system
	init_system=$(detect_init_system)

	case "$init_system" in
		systemd)
			systemctl start "$service_name" 2>/dev/null
			return $?
			;;
		rcd)
			local rcd_name
			rcd_name=$(rcd_service_name "$service_name")
			service "$rcd_name" start 2>/dev/null
			return $?
			;;
		*)
			return 1
			;;
	esac
}

# Stop a service
function service_stop() {
	local service_name="$1"
	local init_system
	init_system=$(detect_init_system)

	case "$init_system" in
		systemd)
			systemctl stop "$service_name" 2>/dev/null
			return $?
			;;
		rcd)
			local rcd_name
			rcd_name=$(rcd_service_name "$service_name")
			service "$rcd_name" stop 2>/dev/null
			return $?
			;;
		*)
			return 1
			;;
	esac
}

# Restart a service
function service_restart() {
	local service_name="$1"
	local init_system
	init_system=$(detect_init_system)

	case "$init_system" in
		systemd)
			systemctl restart "$service_name" 2>/dev/null
			return $?
			;;
		rcd)
			local rcd_name
			rcd_name=$(rcd_service_name "$service_name")
			service "$rcd_name" restart 2>/dev/null
			return $?
			;;
		*)
			return 1
			;;
	esac
}

# Reload a service (if supported) or restart
function service_reload() {
	local service_name="$1"
	local init_system
	init_system=$(detect_init_system)

	case "$init_system" in
		systemd)
			systemctl reload "$service_name" 2>/dev/null
			return $?
			;;
		rcd)
			local rcd_name
			rcd_name=$(rcd_service_name "$service_name")
			# Try reload, fall back to restart
			service "$rcd_name" reload 2>/dev/null || service "$rcd_name" restart 2>/dev/null
			return $?
			;;
		*)
			return 1
			;;
	esac
}

# Enable and start a service in one call
function service_enable_now() {
	local service_name="$1"
	service_enable "$service_name" && service_start "$service_name"
	return $?
}

# Disable and stop a service in one call
function service_disable_now() {
	local service_name="$1"
	service_stop "$service_name"
	service_disable "$service_name"
	return $?
}

# Get service status (for display purposes)
function service_status() {
	local service_name="$1"
	local init_system
	init_system=$(detect_init_system)

	case "$init_system" in
		systemd)
			systemctl status "$service_name" --no-pager -l 2>/dev/null
			return $?
			;;
		rcd)
			local rcd_name
			rcd_name=$(rcd_service_name "$service_name")
			service "$rcd_name" status 2>/dev/null
			return $?
			;;
		*)
			echo "Unknown init system"
			return 1
			;;
	esac
}

# Reload init system configuration (systemd daemon-reload equivalent)
function init_reload_config() {
	local init_system
	init_system=$(detect_init_system)

	case "$init_system" in
		systemd)
			systemctl daemon-reload 2>/dev/null
			return $?
			;;
		rcd)
			# rc.d doesn't need a daemon-reload equivalent
			return 0
			;;
		*)
			return 1
			;;
	esac
}

# Path of this instance's own control-plane credential, minted by redeeming a one-time enrollment
# code. Read back by api.lua, which -- when it exists -- accepts ONLY this credential and refuses
# the global API_TOKEN (PO ruling 2026-09-02).
INSTANCE_CREDENTIAL_FILE="${INSTANCE_CREDENTIAL_FILE:-/var/lib/bunkerweb/instance-credential.json}"

# Redeem a one-time enrollment code against the control-plane API and persist the credential it
# mints. No-op unless INSTANCE_ENROLLMENT_CODE is set. Re-running with the SAME code is a no-op:
# the persisted credential wins, which is what makes a restart safe. A DIFFERENT code re-enrolls,
# and that is the only way out of a revoked state. Never returns non-zero for a failed enrollment:
# the instance must still boot, loudly unenrolled, rather than crash-loop.
function redeem_enrollment_code() {
	local caller="${1:-ENTRYPOINT}"

	if [ -z "${INSTANCE_ENROLLMENT_CODE:-}" ] ; then
		return 0
	fi

	# Take the code out of this shell's environment right away. Everything below works off the
	# local copy, so no early return can leave it behind for a child process or for the generated
	# environment file -- and the failure paths are exactly where that used to happen.
	local code="$INSTANCE_ENROLLMENT_CODE"
	unset INSTANCE_ENROLLMENT_CODE

	if [ -z "${API_URL:-}" ] ; then
		log "$caller" "❌" "an enrollment code is set but API_URL is not, cannot enroll"
		return 0
	fi

	local enroll_hostname="${INSTANCE_ENROLLMENT_HOSTNAME:-}"
	if [ -z "$enroll_hostname" ] ; then
		enroll_hostname="$(hostname)"
		log "$caller" "⚠️" "INSTANCE_ENROLLMENT_HOSTNAME is not set, falling back to $enroll_hostname : it must match the hostname registered in the control plane"
	fi

	# Assignment prefixes, not argv: these land in the child's environment, where
	# /proc/<pid>/cmdline cannot show the code to every local user.
	local rc=0
	BW_ENROLL_FILE="$INSTANCE_CREDENTIAL_FILE" \
	BW_ENROLL_HOSTNAME="$enroll_hostname" \
	BW_ENROLL_API_URL="$API_URL" \
	BW_ENROLL_CODE="$code" \
	python3 - <<'PYEOF' || rc=$?
import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
from hashlib import sha256

path = os.environ["BW_ENROLL_FILE"]
code = os.environ["BW_ENROLL_CODE"]
fingerprint = sha256(code.encode("utf-8")).hexdigest()

# Already redeemed with this very code: keep what we have. Re-redeeming would burn a code that has
# already been consumed and answer 401, which would look like a failure on every restart.
try:
    with open(path, "r", encoding="utf-8") as stored_file:
        stored = json.load(stored_file)
    if stored.get("credential") and stored.get("code_fingerprint") == fingerprint:
        sys.exit(2)
except (OSError, ValueError):
    pass

request = urllib.request.Request(
    os.environ["BW_ENROLL_API_URL"].rstrip("/") + "/instances/enroll",
    data=json.dumps({"hostname": os.environ["BW_ENROLL_HOSTNAME"], "code": code}).encode("utf-8"),
    headers={"Content-Type": "application/json", "User-Agent": "bwapi"},
    method="POST",
)
try:
    # TLS verification stays on, like every other control-plane client (base_api_client.py): this
    # exchange hands out a long-lived credential, it is the last place to accept an unverified peer.
    with urllib.request.urlopen(request, timeout=10) as response:
        payload = json.load(response)
except (urllib.error.URLError, OSError, ValueError) as exc:
    # Never echo the body: a rejection is opaque by design and the request carried the code.
    print(f"enrollment request failed: {type(exc).__name__}", file=sys.stderr)
    sys.exit(1)

credential = payload.get("credential") if isinstance(payload, dict) else None
if not credential:
    print("enrollment response carried no credential", file=sys.stderr)
    sys.exit(1)

# Atomic: a torn credential file leaves the instance unable to authenticate anything at all.
descriptor, tmp_path = tempfile.mkstemp(dir=os.path.dirname(path) or ".")
try:
    with os.fdopen(descriptor, "w", encoding="utf-8") as tmp_file:
        json.dump({"credential": credential, "code_fingerprint": fingerprint}, tmp_file)
    os.chmod(tmp_path, 0o600)
    os.replace(tmp_path, path)
except BaseException:
    os.unlink(tmp_path)
    raise
PYEOF

	if [ $rc -eq 2 ] ; then
		log "$caller" "ℹ️" "Instance already enrolled with this code, keeping the stored credential"
		return 0
	fi
	if [ $rc -ne 0 ] ; then
		log "$caller" "❌" "Enrollment failed, this instance has no credential of its own : pushes to it will be refused until it is enrolled"
		return 0
	fi

	# No chmod/chown here: the file is created 0600 by mkstemp and renamed into place, by the same
	# user the NGINX workers run as (the Docker image runs as nginx:nginx, and the Linux arm calls
	# this through run_as_nginx). Re-widening it afterwards would only add a window.
	log "$caller" "ℹ️" "Instance enrolled successfully, credential stored in $INSTANCE_CREDENTIAL_FILE"
	return 0
}

# Local evidence that this instance HAS held a control-plane credential. It sits next to the
# credential itself, so it lives and dies with the same volume -- deliberately: an instance that
# never enrolled has neither file and must boot normally, while an instance whose data survived but
# whose credential file did not is the shape worth refusing on, because the control plane keeps
# dialing it with a credential it no longer holds and every push fails with nothing to read.
# The bound this implies is real and deliberate: a container recreated with NO data volume loses the
# marker together with the credential and boots as a fresh instance, so the message below must not
# blame that case -- only the control plane can see it (report-L-A3.md §6 Q2).
INSTANCE_ENROLLED_MARKER="${INSTANCE_ENROLLED_MARKER:-/var/lib/bunkerweb/instance-enrolled}"

# Is there a credential file we could actually authenticate with? A file that exists but carries no
# credential is the same outage as a missing one -- api.lua refuses every request rather than fall
# back to API_TOKEN -- so it counts as missing here.
# Only ONE answer is allowed to refuse a boot: "the credential is not there". Everything else --
# a file we are not allowed to read, a missing or broken interpreter -- is an unknown, and an
# unknown that refuses would be a self-inflicted outage on an instance whose credential is fine.
function _instance_credential_is_usable() {
	[ -f "$INSTANCE_CREDENTIAL_FILE" ] || return 1

	local python_bin rc=0
	python_bin="$(get_python_bin)"
	BW_CREDENTIAL_FILE="$INSTANCE_CREDENTIAL_FILE" "$python_bin" - <<'PYEOF' || rc=$?
import json
import os
import sys

try:
    with open(os.environ["BW_CREDENTIAL_FILE"], "r", encoding="utf-8") as stored_file:
        stored = json.load(stored_file)
except PermissionError:
    # Unreadable is not absent. An older install left this file root-owned and the service now
    # runs as nginx; telling that operator to re-enroll would be the wrong fix for a chmod.
    sys.exit(2)
except (OSError, ValueError):
    sys.exit(1)
sys.exit(0 if isinstance(stored, dict) and stored.get("credential") else 1)
PYEOF

	# 1 -- and only 1 -- means "no credential here". 2 is unreadable, 127 is no interpreter; both
	# leave the question open, and an open question must not stop the instance from starting.
	[ "$rc" -ne 1 ]
}

# Refuse to start an instance that was enrolled and has lost its credential (PO ruling 2026-09-02).
# Must run AFTER redeem_enrollment_code: a boot carrying a fresh code re-enrolls and is fine, and
# only a boot left with no usable credential is refused. Returns 1 on that exact shape; the caller
# exits. Also self-healing on upgrade: an instance enrolled before this marker existed gets one the
# first time it boots holding a credential.
function check_instance_credential() {
	local caller="${1:-ENTRYPOINT}"

	if _instance_credential_is_usable ; then
		if [ ! -f "$INSTANCE_ENROLLED_MARKER" ] ; then
			if ! printf '%s\n' "This instance holds a control-plane credential. Deleting this file makes a lost credential undetectable at boot." > "$INSTANCE_ENROLLED_MARKER" 2> /dev/null ; then
				log "$caller" "⚠️" "Could not write $INSTANCE_ENROLLED_MARKER : a lost credential will not be detected on the next start"
			fi
		fi
		return 0
	fi

	# Never enrolled as far as this filesystem knows: nothing to protect, boot as usual.
	[ -f "$INSTANCE_ENROLLED_MARKER" ] || return 0

	log "$caller" "❌" "This instance was enrolled but its credential is gone ($INSTANCE_CREDENTIAL_FILE is missing or contains no usable credential) while $INSTANCE_ENROLLED_MARKER survived. The control plane still dials this instance with a credential it no longer holds. To recover: issue a new enrollment code (Instances page in the web UI, or POST /instances/<hostname>/enroll on the API) and pass it as INSTANCE_ENROLLMENT_CODE on the next start. To return an unrevoked instance to the shared API_TOKEN instead, first clear its control-plane credential using PATCH /instances/<hostname> with {\"credential\": \"\"}, then remove both $INSTANCE_CREDENTIAL_FILE and $INSTANCE_ENROLLED_MARKER and restart. For a revoked instance, re-enroll it. Refusing to start."
	return 1
}
