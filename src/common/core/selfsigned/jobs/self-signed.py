#!/usr/bin/env python3

from datetime import datetime, timedelta
from ipaddress import ip_address
from os import getenv, sep
from os.path import join
from pathlib import Path
from subprocess import DEVNULL, run
from sys import exit as sys_exit, path as sys_path
from tempfile import TemporaryDirectory
from traceback import format_exc
from typing import List, Tuple

for deps_path in [join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",), ("db",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from cryptography import x509
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, load_pem_private_key

from common_utils import parse_duration_int  # type: ignore
from logger import getLogger  # type: ignore
from jobs import Job  # type: ignore

LOGGER = getLogger("SELF-SIGNED")
JOB = Job(LOGGER, __file__)
status = 0

multisite = getenv("MULTISITE", "no") == "yes"

# plugin.json's SELF_SIGNED_SSL_SUBJ default.
DEFAULT_SUBJ = "/CN=www.example.com/"


def certificate_identity(subj: str, server_names: List[str]) -> Tuple[str, List[str]]:
    """The subject and the subjectAltName entries a service's certificate is issued for.

    The default subject names `www.example.com` whatever the service is called, so every
    certificate left at it matched none of the service's own names, and carried no SAN at all
    (QA-UI-6 Q6-M4). Left at the default, the subject becomes the service's first server name --
    the first one that fits the 64-character CN limit; a subject the operator set stays as set.
    The SANs list every server name either way: browsers ignore the CN. A comma cannot be written
    into `-addext subjectAltName=`, so a name holding one is left out.
    """
    names = [name for name in dict.fromkeys(server_names) if name and "," not in name]
    sans = []
    for name in names:
        try:
            sans.append(f"IP:{ip_address(name)}")
        except ValueError:
            sans.append(f"DNS:{name}")
    if subj == DEFAULT_SUBJ:
        common_name = next((name for name in names if len(name) <= 64), None)
        if common_name:
            subj = f"/CN={common_name}/"
    return subj, sans


def certificate_sans(certificate: x509.Certificate) -> List[str]:
    """The certificate's subjectAltName entries, written the way `certificate_identity` writes them."""
    try:
        extension = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound:
        return []
    return [f"DNS:{name}" for name in extension.get_values_for_type(x509.DNSName)] + [
        f"IP:{address}" for address in extension.get_values_for_type(x509.IPAddress)
    ]


def normalize_algorithm_name(algorithm: str) -> str:
    """Normalize algorithm names to handle equivalent curve names."""
    # Mapping of equivalent curve names
    curve_name_mapping = {
        "prime256v1": "secp256r1",
        "secp256r1": "prime256v1",
        "secp384r1": "secp384r1",  # No alternative name but added for completeness
    }

    # RSA bit sizes and their alternatives (no alternatives but added for completeness)
    rsa_mapping = {"2048": "2048", "4096": "4096"}

    if algorithm.startswith("ec-"):
        curve = algorithm.split("-", 1)[1]
        if curve in curve_name_mapping:
            normalized_curve = curve
            alternative_curve = curve_name_mapping.get(curve)
            return f"ec-{normalized_curve}", f"ec-{alternative_curve}" if alternative_curve != normalized_curve else None
    elif algorithm.startswith("rsa-"):
        bits = algorithm.split("-", 1)[1]
        if bits in rsa_mapping:
            return algorithm, None

    return algorithm, None


def key_matches_certificate(key_path: Path, certificate: x509.Certificate) -> bool:
    """Does this private key actually go with this certificate?

    Nothing else in the validity gate below can tell: `openssl x509 -checkend`, the algorithm,
    the subject and the dates are all properties of the CERTIFICATE ALONE, so a certificate
    paired with the wrong key looks perfectly valid and is never regenerated -- while nginx
    fails every handshake for that server.

    The pair can come apart because the two halves are persisted one after the other
    (`cache_file("cert.pem")` then `cache_file("key.pem")` at the end of this job): a process
    killed between them commits a new certificate against the old key, and the next run writes
    that mismatched pair back to disk from the cache. Comparing the public halves repairs it
    whatever the cause -- an interrupted run, a half-restored backup, or a hand-edited file.

    A key that cannot be parsed counts as a mismatch: regenerating is always safe here (the
    material is self-signed and disposable) and is the correct answer for a corrupt file too.
    """
    try:
        private_key = load_pem_private_key(key_path.read_bytes(), password=None, backend=default_backend())
        return private_key.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo) == certificate.public_key().public_bytes(
            Encoding.DER, PublicFormat.SubjectPublicKeyInfo
        )
    except BaseException as e:
        LOGGER.debug(f"Could not read the private key at {key_path}: {e}")
        return False


def generate_cert(first_server: str, days: str, subj: str, self_signed_path: Path, server_names: List[str]) -> Tuple[bool, int]:
    subj, sans = certificate_identity(subj, server_names or [first_server])
    try:
        days = str(parse_duration_int(days, "d"))
    except ValueError:
        LOGGER.warning(f"Invalid SELF_SIGNED_SSL_EXPIRY value: {days}, using default value (365)")
        days = "365"
    server_path = self_signed_path.joinpath(first_server)
    cert_path = server_path.joinpath("cert.pem")
    key_path = server_path.joinpath("key.pem")

    # Get the algorithm from environment variable
    algorithm = getenv(f"{first_server}_SELF_SIGNED_SSL_ALGORITHM", "ec-prime256v1") if multisite else getenv("SELF_SIGNED_SSL_ALGORITHM", "ec-prime256v1")

    if cert_path.is_file() and key_path.is_file():
        if (
            run(
                ["openssl", "x509", "-checkend", "86400", "-noout", "-in", cert_path.as_posix()],
                stdin=DEVNULL,
                stderr=DEVNULL,
                check=False,
                env={"PATH": getenv("PATH", ""), "PYTHONPATH": getenv("PYTHONPATH", "")},
            ).returncode
            == 0
        ):
            LOGGER.info(f"Self-signed certificate already present for {first_server}")

            certificate = x509.load_pem_x509_certificate(JOB.get_cache("cert.pem", service_id=first_server), default_backend())

            try:
                not_valid_after = certificate.not_valid_after_utc
                not_valid_before = certificate.not_valid_before_utc
            except AttributeError:
                not_valid_after = certificate.not_valid_after
                not_valid_before = certificate.not_valid_before

            # Check if the current certificate uses the same algorithm as specified in the config
            current_algorithm = None
            public_key = certificate.public_key()
            if hasattr(public_key, "curve"):
                # For EC keys
                current_algorithm = f"ec-{public_key.curve.name}"
            elif hasattr(public_key, "key_size"):
                # For RSA keys
                current_algorithm = f"rsa-{public_key.key_size}"

            # Normalize algorithm names for comparison
            normalized_config_alg, alt_config_alg = normalize_algorithm_name(algorithm)

            # Compare with both the normalized and alternative names if available
            algorithm_mismatch = current_algorithm and current_algorithm != normalized_config_alg
            if algorithm_mismatch and alt_config_alg and current_algorithm == alt_config_alg:
                algorithm_mismatch = False  # Reset mismatch if matches the alternative name

            if algorithm_mismatch:
                LOGGER.warning(
                    f"Algorithm of self-signed certificate for {first_server} ({current_algorithm}) is different from the one in the configuration ({algorithm}), regenerating ..."
                )
            elif sorted(attribute.rfc4514_string() for attribute in certificate.subject) != sorted(v for v in subj.split("/") if v):
                LOGGER.warning(f"Subject of self-signed certificate for {first_server} is different from the one in the configuration, regenerating ...")
            elif sorted(certificate_sans(certificate)) != sorted(sans):
                LOGGER.warning(f"Alternative names of self-signed certificate for {first_server} differ from its server names, regenerating ...")
            elif not_valid_after - not_valid_before != timedelta(days=int(days)):
                LOGGER.warning(
                    f"Expiration date of self-signed certificate for {first_server} is different from the one in the configuration, regenerating ..."
                )
            elif not_valid_after < datetime.now(tz=not_valid_after.tzinfo):
                LOGGER.warning(f"Self-signed certificate for {first_server} has expired, regenerating ...")
            elif not key_matches_certificate(key_path, certificate):
                LOGGER.warning(f"Private key for {first_server} does not match its self-signed certificate, regenerating ...")
            else:
                LOGGER.info(f"Self-signed certificate for {first_server} is valid")
                return True, 0

    LOGGER.info(f"Generating self-signed certificate for {first_server}")
    temp_root = Path(sep, "var", "tmp", "bunkerweb")
    temp_root.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(prefix="selfsigned-", dir=temp_root) as temp_dir:
        generated_path = Path(temp_dir)
        cert_path = generated_path.joinpath("cert.pem")
        key_path = generated_path.joinpath("key.pem")

        # Prepare openssl command based on the selected algorithm
        openssl_cmd = [
            "openssl",
            "req",
            "-nodes",
            "-x509",
            "-newkey",
        ]

        # Add algorithm-specific options
        if algorithm.startswith("ec-"):
            curve = algorithm.split("-")[1]
            openssl_cmd.extend(["ec", "-pkeyopt", f"ec_paramgen_curve:{curve}"])
        elif algorithm.startswith("rsa-"):
            bits = algorithm.split("-")[1]
            openssl_cmd.extend(["rsa", "-pkeyopt", f"rsa_keygen_bits:{bits}"])

        # Add the rest of the common options
        openssl_cmd.extend(
            [
                "-keyout",
                key_path.as_posix(),
                "-out",
                cert_path.as_posix(),
                "-days",
                days,
                "-subj",
                subj,
            ]
        )
        if sans:
            openssl_cmd.extend(["-addext", f"subjectAltName={','.join(sans)}"])

        if (
            run(
                openssl_cmd,
                stdin=DEVNULL,
                stderr=DEVNULL,
                check=False,
                env={"PATH": getenv("PATH", ""), "PYTHONPATH": getenv("PYTHONPATH", "")},
            ).returncode
            != 0
        ):
            LOGGER.error(f"Self-signed certificate generation failed for {first_server}")
            return False, 2

        # Cache bytes so a cache-tree swap cannot remove either source between calls. The pair is cached as one unit (the rows in one transaction, the files
        # replaced back to back): when it fails the previous pair is what stays, never the new certificate with the previous key.
        cached, err = JOB.cache_files({"cert.pem": cert_path.read_bytes(), "key.pem": key_path.read_bytes()}, service_id=first_server)
        if not cached:
            LOGGER.error(f"Error while caching the self-signed certificate and key for {first_server} : {err}")
            return False, 2

    LOGGER.info(f"Successfully generated self-signed certificate for {first_server}")
    return True, 1


status = 0

try:
    self_signed_path = Path(sep, "var", "cache", "bunkerweb", "selfsigned")
    servers = getenv("SERVER_NAME", "www.example.com") or []

    if isinstance(servers, str):
        servers = servers.split()
    # Single-site: one certificate, for every name the server answers.
    all_servers = list(servers)

    if not servers:
        LOGGER.info("No server found, skipping self-signed certificate generation ...")
        sys_exit(0)

    skipped_servers = []
    managed_servers = []
    if getenv("MULTISITE", "no") == "no":
        servers = [servers[0]]
        if getenv("GENERATE_SELF_SIGNED_SSL", "no") == "no":
            LOGGER.info("Generate self-signed SSL is not enabled, skipping certificate generation ...")
            skipped_servers = servers

    if not skipped_servers:
        for first_server in servers:
            if (getenv(f"{first_server}_GENERATE_SELF_SIGNED_SSL", "no") if multisite else getenv("GENERATE_SELF_SIGNED_SSL", "no")) == "no":
                skipped_servers.append(first_server)
                continue

            LOGGER.info(f"Service {first_server} is using self-signed SSL certificates, checking ...")

            try:
                ret, ret_status = generate_cert(
                    first_server,
                    getenv(f"{first_server}_SELF_SIGNED_SSL_EXPIRY", "365") if multisite else getenv("SELF_SIGNED_SSL_EXPIRY", "365"),
                    (
                        getenv(f"{first_server}_SELF_SIGNED_SSL_SUBJ", "/CN=www.example.com/")
                        if multisite
                        else getenv("SELF_SIGNED_SSL_SUBJ", "/CN=www.example.com/")
                    ),
                    self_signed_path,
                    getenv(f"{first_server}_SERVER_NAME", first_server).split() if multisite else all_servers,
                )
            except Exception as e:
                # One service raising must not end the run for the ones after it, nor hide the changes already made.
                LOGGER.debug(format_exc())
                LOGGER.error(f"Error while checking the self-signed certificate and key for {first_server}: {e}")
                ret, ret_status = False, 2
            # A failed generation keeps the previous pair in the cache, so the service stays managed: only a service that is switched off is dropped.
            managed_servers.append(first_server)
            if ret:
                # Mirror the material into the central inventory so the certificate is visible
                # and manageable from the certificates page, which this provider has no UI of
                # its own for.
                certificate = JOB.get_cache("cert.pem", service_id=first_server)
                private_key = JOB.get_cache("key.pem", service_id=first_server)
                if certificate and private_key:
                    import_err, _ = JOB.db.import_certificate(
                        name=first_server,
                        description="Managed by the self-signed certificate provider",
                        source="selfsigned",
                        certificate_pem=certificate,
                        private_key_pem=private_key,
                        service_ids=[first_server],
                        primary=True,
                        renewal_metadata={"managed_by": "selfsigned"},
                    )
                    if import_err:
                        LOGGER.error(f"Could not add {first_server}'s certificate to the inventory : {import_err}")
                else:
                    LOGGER.error(f"Could not read {first_server}'s generated certificate back from the cache, skipping its inventory entry")
            # 1 = something changed, 2 = something failed: both stay on the run, the last service must not decide it.
            status |= ret_status

    for first_server in skipped_servers:
        # Only a pair that was stored and is now gone is a change: the instances keep serving it until the cache is pushed. One already absent changes nothing.
        # The withdrawal itself says what it found stored (decided inside the lock: a pair another run wrote in between is not mistaken for absent).
        withdrawn, err, stored = JOB.del_caches(("cert.pem", "key.pem"), service_id=first_server)
        if not withdrawn:
            LOGGER.error(f"Could not remove the stored self-signed certificate of {first_server} : {err}")
            status |= 2
        # On a failure `stored` holds the files that left the cache although the outcome is unknown: both bits, so the run fails and the push settles it.
        if stored:
            status |= 1

    # Services this provider no longer covers must lose their attachment, otherwise the
    # inventory would keep serving a certificate whose setting has just been turned off.
    if sync_err := JOB.db.sync_managed_attachments("selfsigned", managed_servers):
        LOGGER.error(f"Could not sync the self-signed certificate attachments : {sync_err}")
except SystemExit as e:
    status = e.code
except BaseException as e:
    status |= 2
    LOGGER.debug(format_exc())
    LOGGER.error(f"Exception while running self-signed.py :\n{e}")

sys_exit(status)
