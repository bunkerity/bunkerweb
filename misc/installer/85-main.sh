# Main installation function
main() {
    echo "========================================="
    echo "       BunkerWeb Easy Install Script"
    echo "========================================="
    echo

    check_root
    detect_os
    # tui_init right after $DISTRO_ID so every prompt (incl. continue-anyway guards) uses it.
    tui_init
    detect_architecture

    # Step 0 — deployment platform. Chosen BEFORE the host-capability gates so a
    # distro unsupported for host packages can still pick Docker.
    ask_deployment_platform

    # Host-capability gate. Docker mode checks Docker (and can install it);
    # Linux mode checks the host OS and the save-state/resume machinery (docker
    # mode never checkpoints, so it skips that entirely).
    if [ "$DOCKER_MODE" = "yes" ]; then
        check_docker_prereqs
        # Same slot check_existing_installation occupies on the Linux side:
        # adopt an existing stack's topology BEFORE ask_user_preferences would
        # prompt for an install type we can read off disk.
        _docker_check_existing_stack
    else
        check_supported_os
        # Resume detection — before check_existing_installation, which would
        # otherwise early-exit "already installed" once the package phase ran.
        _bw_state_load_and_prompt
    fi

    if [ "$_BW_START_OVER" = "yes" ]; then
        # Explicit start-over: an interrupted install left partial packages on
        # disk. Skip the "already installed" guard (check_existing_installation)
        # — the operator asked to redo the install — but still collect fresh
        # configuration and run every phase. A state file is only ever written
        # by this fresh-install path (upgrade_only never checkpoints), so a
        # discarded state file always implies an interrupted fresh install, not
        # an upgrade; running this as a non-upgrade fresh install is correct.
        print_status "Starting a fresh installation over the interrupted one."
        show_rhel_database_warning
        show_debian_database_warning
        ask_user_preferences
        check_ports
    elif [ "$_BW_RESUMING" = "yes" ]; then
        print_status "Resuming interrupted installation (completed through: ${_BW_RESUME_AFTER})."
    else
        # Docker mode never checkpoints, so _BW_START_OVER / _BW_RESUMING are
        # always "no" and docker always lands in this branch.
        [ "$DOCKER_MODE" != "yes" ] && check_existing_installation

        # upgrade_only() is the LINUX package upgrade. Docker mode sets
        # UPGRADE_SCENARIO too (later, from _docker_resolve_upgrade_scenario),
        # and must never be routed through it.
        if [ "$DOCKER_MODE" != "yes" ] && [ "$UPGRADE_SCENARIO" = "yes" ]; then
            upgrade_only
        fi

        [ "$DOCKER_MODE" != "yes" ] && show_rhel_database_warning
        [ "$DOCKER_MODE" != "yes" ] && show_debian_database_warning
        ask_user_preferences
        check_ports
    fi

    # Env vars per install type — ALWAYS runs (fresh + resume); pure variable work.
    case "$INSTALL_TYPE" in
        "manager")
            export MANAGER_MODE=yes
            if [ "$DOCKER_MODE" != yes ]; then export ENABLE_WIZARD=no; fi
            ;;
        "worker")
            export WORKER_MODE=yes
            export ENABLE_WIZARD=no
            ;;
        "scheduler")
            export SERVICE_BUNKERWEB=no
            export SERVICE_SCHEDULER=yes
            export SERVICE_UI=no
            ;;
        "ui")
            export SERVICE_BUNKERWEB=no
            export SERVICE_SCHEDULER=no
            export SERVICE_UI=yes
            ;;
        "api")
            export SERVICE_BUNKERWEB=no
            export SERVICE_SCHEDULER=no
            export SERVICE_UI=no
            export SERVICE_API=yes
            ;;
        "full"|"")
            ;;
    esac

    if [ "$ENABLE_WIZARD" = "no" ]; then
        export UI_WIZARD=no
    fi

    # Wording for the confirm screen — an in-place Docker upgrade is not an
    # install, and saying so avoids the operator thinking they are about to
    # replace a running stack from scratch.
    local _confirm_title _confirm_q _confirm_yes _confirm_cancelled
    if [ "$DOCKER_RECONFIGURATION" = yes ] && [ -n "$DOCKER_SETTINGS_CHANGE" ]; then
        _confirm_title="Reconfigure Docker Stack"
        _confirm_q="Apply the selected Docker settings in ${DOCKER_PROJECT_DIR}?"
        _confirm_yes="Reconfigure"
        _confirm_cancelled="Reconfiguration cancelled"
        print_status "Reconfiguring the Docker stack in $DOCKER_PROJECT_DIR"
    elif [ "$DOCKER_RECONFIGURATION" = yes ] && [ -n "$DOCKER_CROWDSEC_FLAG" ]; then
        _confirm_title="Reconfigure CrowdSec"
        _confirm_q="Change CrowdSec and local log collection settings in ${DOCKER_PROJECT_DIR}?"
        _confirm_yes="Reconfigure"
        _confirm_cancelled="Reconfiguration cancelled"
        print_status "Reconfiguring CrowdSec in $DOCKER_PROJECT_DIR"
    elif [ "$DOCKER_RECONFIGURATION" = "yes" ] && [ "$DOCKER_MODE" = "yes" ] && [ "$DOCKER_DB_REPLACED" = "yes" ] && [ "$DOCKER_SYSLOG_CHANGED" != "yes" ]; then
        _confirm_title="Replace Database Connection"
        _confirm_q="Replace the stored DATABASE_URI and recreate the services that use it in ${DOCKER_PROJECT_DIR}?"
        _confirm_yes="Replace"
        _confirm_cancelled="Reconfiguration cancelled"
        print_status "Replacing the DATABASE_URI in $DOCKER_PROJECT_DIR"
    elif [ "$DOCKER_RECONFIGURATION" = "yes" ] && [ "$DOCKER_MODE" = "yes" ] && [ "$DOCKER_SYSLOG_CHANGED" != "yes" ]; then
        _confirm_title="Replace TOTP Key"
        _confirm_q="Replace the unusable TOTP_ENCRYPTION_KEYS and recreate the Web UI in ${DOCKER_PROJECT_DIR}?"
        _confirm_yes="Replace"
        _confirm_cancelled="Reconfiguration cancelled"
        print_status "Replacing the TOTP_ENCRYPTION_KEYS in $DOCKER_PROJECT_DIR"
    elif [ "$DOCKER_RECONFIGURATION" = "yes" ] && [ "$DOCKER_MODE" = "yes" ]; then
        _confirm_title="Reconfigure Log Collection"
        _confirm_q="Change local Web UI log collection in ${DOCKER_PROJECT_DIR}?"
        _confirm_yes="Reconfigure"
        _confirm_cancelled="Reconfiguration cancelled"
        print_status "Reconfiguring local Web UI log collection in $DOCKER_PROJECT_DIR"
    elif [ "$UPGRADE_SCENARIO" = "yes" ] && [ "$DOCKER_MODE" = "yes" ]; then
        _confirm_title="Confirm Upgrade"
        _confirm_q="Upgrade the ${INSTALL_TYPE:-full} stack in ${DOCKER_PROJECT_DIR} to ${DOCKER_IMAGE_TAG}?"
        _confirm_yes="Upgrade"
        _confirm_cancelled="Upgrade cancelled"
        print_status "Upgrading BunkerWeb in $DOCKER_PROJECT_DIR to $DOCKER_IMAGE_TAG"
    else
        _confirm_title="Confirm Installation"
        _confirm_q="Install BunkerWeb $BUNKERWEB_VERSION (type: ${INSTALL_TYPE:-full}) with the chosen configuration?"
        _confirm_yes="Install"
        _confirm_cancelled="Installation cancelled"
        print_status "Installing BunkerWeb $BUNKERWEB_VERSION"
    fi
    echo

    # Interactive confirm — embed recap in dialog body (single confirm screen).
    # Skipped on resume: the configuration was already confirmed in the original run.
    if [ "$_BW_RESUMING" != "yes" ] && [ "$INTERACTIVE_MODE" = "yes" ] && [ "$FORCE_INSTALL" != "yes" ]; then
        if [ "$GUM_AVAILABLE" = "yes" ]; then
            # Recap already rendered after ask_user_preferences; show only install/cancel.
            local _rc=0
            gum confirm \
                "$_confirm_q" \
                --default=true \
                --affirmative "$_confirm_yes" --negative "Cancel" \
                --prompt.foreground "#2eac68" \
                || _rc=$?
            if ! _tui_normalize_rc "$_rc"; then
                print_status "$_confirm_cancelled"
                exit 0
            fi
        elif [ "$WHIPTAIL_AVAILABLE" = "yes" ]; then
            # Whiptail: recap embedded in confirm body (one screen).
            local _confirm_body _summary
            _summary=$(_build_configuration_summary)
            _confirm_body="${_summary}

${_confirm_q}"
            local _lines _h _term_h _max_h
            _lines=$(printf '%s' "$_confirm_body" | awk 'END {print NR}')
            _term_h=$(tput lines 2>/dev/null || echo 24)
            _max_h=$(( _term_h - 2 ))
            [ "$_max_h" -lt 14 ] && _max_h=14
            _h=$(( _lines + 8 ))
            [ "$_h" -gt "$_max_h" ] && _h="$_max_h"
            [ "$_h" -lt 14 ] && _h=14
            if ! whiptail --backtitle "$TUI_BACKTITLE" \
                          --title "$_confirm_title" \
                          --yes-button "$_confirm_yes" --no-button "Cancel" \
                          --scrolltext \
                          --yesno "$_confirm_body" "$_h" 78; then
                print_status "$_confirm_cancelled"
                exit 0
            fi
        else
            if ! tui_yesno "$_confirm_title" "$_confirm_q" "yes"; then
                print_status "$_confirm_cancelled"
                exit 0
            fi
        fi
    fi

    # Docker mode: the operator has now confirmed the configuration (above) —
    # generate the compose stack and bring it up, then exit. The Linux-package
    # phases below are skipped entirely.
    if [ "$DOCKER_MODE" = "yes" ]; then
        docker_install_flow
        exit 0
    fi

    # Gate phase complete — persists the full config snapshot used for resume.
    [ "$_BW_RESUMING" = "yes" ] || _bw_phase_done preferences

    # upgrade_only() exits earlier — everything below runs only on a FRESH install.
    # Each install phase below is checkpointed: on resume the completed phases
    # are skipped and the interrupted one re-runs from scratch (the install
    # functions are idempotent).

    if _bw_phase_pending nginx; then
        case "$DISTRO_ID" in
            "debian"|"ubuntu")
                install_nginx_debian
                ;;
            "fedora")
                install_nginx_fedora
                ;;
            "rhel"|"rocky"|"almalinux"|"centos")
                install_nginx_rhel
                ;;
        esac
        _bw_phase_done nginx
    fi

    if _bw_phase_pending crowdsec; then
        if [ "$CROWDSEC_INSTALL" = "yes" ]; then
            # CrowdSec is optional; a failure here must not abort the BunkerWeb install.
            # install_crowdsec prints actionable remediation on its failure paths.
            if ! install_crowdsec; then
                print_warning "CrowdSec setup did not complete (see messages above). Continuing with the BunkerWeb install."
            fi
        fi
        _bw_phase_done crowdsec
    fi

    if _bw_phase_pending redis; then
        if [ "$REDIS_INSTALL" = "yes" ]; then
            install_redis
        fi
        _bw_phase_done redis
    fi

    if _bw_phase_pending database; then
        # Wire DATABASE_URI into variables.env BEFORE postinstall runs the scheduler.
        if [ "$DB_INSTALL" = "mariadb" ] || [ "$DB_INSTALL" = "postgresql" ] || [ "$DB_INSTALL" = "external" ]; then
            install_database
        fi
        _bw_phase_done database
    fi

    if _bw_phase_pending host_config; then
        # Wire UI_HOST for every UI-bearing install. Without it the default-server-http/ui.conf
        # template is empty → /setup, /login, /logout unreachable via the BunkerWeb listener.
        case "${INSTALL_TYPE:-full}" in
            full|ui|"")
                apply_ui_host_config
                # Custom API listener bind (full + --api): pre-seed api.env so postinstall keeps it.
                if [ "${SERVICE_API:-no}" = "yes" ] && { [ -n "$API_LISTEN_ADDR_INPUT" ] || [ -n "$API_LISTEN_PORT_INPUT" ]; }; then
                    write_default_api_env_template /etc/bunkerweb/api.env
                    if [ -n "$API_LISTEN_ADDR_INPUT" ]; then set_config_kv /etc/bunkerweb/api.env "LISTEN_ADDR" "$API_LISTEN_ADDR_INPUT"; fi
                    if [ -n "$API_LISTEN_PORT_INPUT" ]; then set_config_kv /etc/bunkerweb/api.env "LISTEN_PORT" "$API_LISTEN_PORT_INPUT"; fi
                fi
                ;;
            manager)
                if [ "${SERVICE_UI:-yes}" != "no" ] || [ "${MANAGER_UI_DEFERRED:-no}" = "yes" ]; then
                    apply_ui_host_config
                fi
                ;;
            scheduler)
                # Pre-create templates so postinst's minimal versions don't win (writers are idempotent).
                write_default_variables_env_template /etc/bunkerweb/variables.env
                write_default_scheduler_env_template /etc/bunkerweb/scheduler.env
                # Persist --instances / --dns-resolvers / --api-https (no configure_* runs for scheduler-only).
                set_config_kv /etc/bunkerweb/variables.env "SERVER_NAME" ""
                if [ -n "$BUNKERWEB_INSTANCES_INPUT" ]; then
                    set_config_kv /etc/bunkerweb/variables.env "BUNKERWEB_INSTANCES" "$BUNKERWEB_INSTANCES_INPUT"
                fi
                if [ -n "$DNS_RESOLVERS_INPUT" ]; then
                    set_config_kv /etc/bunkerweb/variables.env "DNS_RESOLVERS" "$DNS_RESOLVERS_INPUT"
                fi
                if [ "$API_LISTEN_HTTPS_INPUT" = "yes" ]; then
                    set_config_kv /etc/bunkerweb/variables.env "API_LISTEN_HTTPS" "yes"
                fi
                # Redis/CrowdSec → variables.env (else `--scheduler-only --redis` would silently drop USE_REDIS).
                apply_optional_integrations /etc/bunkerweb/variables.env
                ;;
            api)
                # api.env template carries the FastAPI/biscuit/TLS commented docs the postinst's minimal file lacks.
                write_default_variables_env_template /etc/bunkerweb/variables.env
                write_default_api_env_template /etc/bunkerweb/api.env
                if [ -n "$API_LISTEN_ADDR_INPUT" ]; then
                    set_config_kv /etc/bunkerweb/api.env "LISTEN_ADDR" "$API_LISTEN_ADDR_INPUT"
                fi
                if [ -n "$API_LISTEN_PORT_INPUT" ]; then
                    set_config_kv /etc/bunkerweb/api.env "LISTEN_PORT" "$API_LISTEN_PORT_INPUT"
                fi
                # FastAPI rate limiter reads USE_REDIS/REDIS_HOST from variables.env.
                apply_optional_integrations /etc/bunkerweb/variables.env
                ;;
        esac

        # Pre-create UI admin in ui.env BEFORE bunkerweb-ui starts (gunicorn pre-fork picks it up).
        # Manager's deferred-start path goes through start_manager_ui below. Idempotent.
        if [ "$UI_ADMIN_CREATE" = "yes" ] \
            && { [ "$INSTALL_TYPE" = "full" ] || [ "$INSTALL_TYPE" = "ui" ] || [ -z "$INSTALL_TYPE" ]; }; then
            create_ui_admin_user
        fi
        _bw_phase_done host_config
    fi

    # Prevent postinstall from starting services we still need to configure.
    # ALWAYS runs (fresh + resume): SERVICE_SCHEDULER/SERVICE_BUNKERWEB are
    # unconditionally re-derived here every run, so their state-file values are
    # never read. SERVICE_API/SERVICE_UI ARE persisted (in _BW_STATE_VARS) and
    # honoured on resume — e.g. `export SERVICE_API="${SERVICE_API:-no}"` below
    # preserves a --api full install's intent across an interrupt — so they must
    # stay in _BW_STATE_VARS.
    if [ "$INSTALL_TYPE" = "manager" ]; then
        export SERVICE_SCHEDULER=no
        # Defer UI start when admin creds / self-signed TLS still to provision.
        if [ "$UI_ADMIN_CREATE" = "yes" ] || [ "$UI_SELFSIGNED_INPUT" = "yes" ]; then
            export SERVICE_UI=no
            MANAGER_UI_DEFERRED="yes"
        fi
    elif [ "$INSTALL_TYPE" = "worker" ]; then
        export SERVICE_BUNKERWEB=no
    elif [ "$INSTALL_TYPE" = "full" ] || [ -z "$INSTALL_TYPE" ]; then
        # Propagate --api to postinstall — defaults to no otherwise.
        export SERVICE_API="${SERVICE_API:-no}"
        # Only defer start if we have config to apply.
        if [ -n "$DNS_RESOLVERS_INPUT" ] || [ -n "$API_LISTEN_HTTPS_INPUT" ] || [ -n "$REDIS_HOST_INPUT" ] || [ "$REDIS_INSTALL" = "yes" ] || [ -n "$REDIS_PORT_INPUT" ] || [ -n "$REDIS_DATABASE_INPUT" ] || [ -n "$REDIS_USERNAME_INPUT" ] || [ -n "$REDIS_PASSWORD_INPUT" ] || [ -n "$REDIS_SSL_INPUT" ] || [ -n "$REDIS_SSL_VERIFY_INPUT" ] || [ "$CROWDSEC_INSTALL" = "yes" ] || [ "$CROWDSEC_APPSEC_INSTALL" = "yes" ] || [ "$DB_INSTALL" = "mariadb" ] || [ "$DB_INSTALL" = "postgresql" ] || [ "$DB_INSTALL" = "external" ]; then
            export SERVICE_BUNKERWEB=no
            export SERVICE_SCHEDULER=no
            # Defer API too — boots after DSN/Redis settings land in variables.env.
            if [ "$SERVICE_API" = "yes" ]; then
                FULL_API_DEFERRED="yes"
                export SERVICE_API=no
            fi
        fi
    fi

    if _bw_phase_pending package; then
        case "$DISTRO_ID" in
            "debian"|"ubuntu")
                install_bunkerweb_debian
                ;;
            "fedora"|"rhel"|"rocky"|"almalinux"|"centos")
                install_bunkerweb_rpm
                ;;
        esac
        _bw_phase_done package
    fi

    # UI_HOST + MULTISITE already written pre-install via apply_ui_host_config;
    # postinstall.sh:189 skips its own template on populated variables.env.

    if _bw_phase_pending configure; then
        if [ "$INSTALL_TYPE" = "manager" ]; then
            configure_manager_api_defaults
            if [ "$MANAGER_UI_DEFERRED" = "yes" ]; then
                unset SERVICE_UI
                start_manager_ui
            elif [ "$UI_ADMIN_CREATE" = "yes" ] || [ "$UI_SELFSIGNED_INPUT" = "yes" ]; then
                # Hardening opted in via flags after UI started — apply + restart.
                start_manager_ui
            fi
        elif [ "$INSTALL_TYPE" = "worker" ]; then
            configure_worker_api_whitelist
        elif [ "$INSTALL_TYPE" = "full" ] || [ -z "$INSTALL_TYPE" ]; then
            configure_full_config
        fi

        if [ "$CROWDSEC_INSTALL" = "yes" ]; then
            run_cmd systemctl restart crowdsec
            sleep 2
            systemctl status crowdsec --no-pager -l || print_warning "CrowdSec may not be running"
        fi
        _bw_phase_done configure
    fi

    show_final_info
    # Install finished — wipe the (secret-bearing) state file.
    _bw_state_clear
}

main "$@"
