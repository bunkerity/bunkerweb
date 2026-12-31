#!/bin/bash
set -euo pipefail

# The Linux container shares the runner network. GitHub's proxy on 127.0.0.2:443
# prevents the packaged NGINX from binding 0.0.0.0:443.
trap 'echo "::error::Failed to prepare Linux HTTPS on port 443" >&2' ERR
listeners=$(ss -H -4ltn 'sport = :443')
[[ -n "$listeners" ]] || exit 0

occupied=$(ss -H -4lntu 'sport = :443 and ( src 127.0.0.1/32 or src 0.0.0.0/32 )')
if [[ -n "$occupied" ]] ; then
    echo "::error::Cannot redirect Linux HTTPS because 127.0.0.1:443 is in use" >&2
    exit 1
fi

for port in 8443 18443 ; do
    occupied=$(ss -H -antu "sport = :$port")
    [[ -z "$occupied" ]] && break
done
if [[ -n "$occupied" ]] ; then
    echo "::error::No free Linux HTTPS port for 443 (8443 and 18443 are busy)" >&2
    exit 1
fi

# Keep the loading flag so the package can replace this seed with the wizard config.
set -C
{
    echo "HTTPS_PORT=$port"
    echo "HTTP_PORT=80"
    echo "SERVER_NAME="
    echo "DNS_RESOLVERS=86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1"
    echo "API_LISTEN_IP=127.0.0.1"
    echo "IS_LOADING=yes"
} > "$1/variables.env"

for protocol in tcp udp ; do
    iptables -w 5 -t nat -I OUTPUT -d 127.0.0.1 -p "$protocol" --dport 443 -j REDIRECT --to-ports "$port"
done
echo "Redirecting Linux HTTPS and QUIC from 127.0.0.1:443 to $port" >&2
echo "BW_TESTS_LINUX_HTTPS_PORT=$port"
