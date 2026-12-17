; Optional periodic CrowdSec hub updater (opt-in via CROWDSEC_HUB_AUTO_UPDATE=yes).
; Kept outside /etc/supervisor.d/*.ini as a template so `supervisorctl start all`
; during reloads cannot launch it when disabled or using a remote CrowdSec API.
; entrypoint.sh installs it to /etc/supervisor.d/crowdsec-hub-update.ini only when
; opted in with the embedded CrowdSec engine.
[program:crowdsec-hub-update]
command=/usr/share/bunkerweb/all-in-one/service-log-wrapper.sh crowdsec "[CROWDSEC-HUB] " /usr/share/bunkerweb/all-in-one/crowdsec-hub-update.sh
user=nginx
group=nginx
stdout_logfile=/proc/1/fd/1
stdout_logfile_maxbytes=0
stderr_logfile=/proc/1/fd/2
stderr_logfile_maxbytes=0
priority=50
startsecs=5
startretries=3
stopwaitsecs=10
stopsignal=TERM
autostart=true
autorestart=true
redirect_stderr=false
killasgroup=true
stopasgroup=true
stdout_events_enabled=true
stderr_events_enabled=true
