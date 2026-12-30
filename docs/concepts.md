# Concepts

## Architecture

<figure markdown>
  ![Overview](assets/img/concepts.svg){ align=center, width="600" }
</figure>

Within your infrastructure, BunkerWeb acts as a reverse proxy in front of your web services. The typical architecture involves accessing BunkerWeb from the Internet, which then forwards requests to the appropriate application service on a secure network.

Using BunkerWeb in this way (classical reverse proxy architecture) with TLS offloading and centralized security policies enhances performance by reducing encryption overhead on backend servers while ensuring consistent access control, threat mitigation, and compliance enforcement across all services.

A deployment is made of five components, plus the database they share:

| Component | What it does |
| --------- | ------------ |
| **BunkerWeb** (`bunkerweb`) | The NGINX instance that terminates TLS and serves traffic. One per node; it holds no configuration of its own and is told what to do by the Scheduler. |
| **Scheduler** (`bw-scheduler`) | Owns the settings and custom configurations, generates the configuration, pushes it to the instances, and decides *when* each job should run. It dispatches the job through the API rather than running it. |
| **API** (`bw-api`) | The control plane. The web UI and your own automation read and write through it — the UI never touches the database itself — and `bwcli` can be pointed at it with `BWCLI_API_URL`. It is also on the job path: the Scheduler dispatches through `POST /jobs/dispatch`, so an API that is down stops every background job too. |
| **Worker** (`bw-worker`) | Executes the jobs the Scheduler dispatches — certificate renewal, blocklist downloads, backups — and writes their results back to the database. |
| **Job broker** (`bw-jobs-broker`) | The dedicated Redis/Valkey instance carrying the dispatch between the Scheduler and the Worker. It is separate from the optional `USE_REDIS` data store: a broker must never evict, while a data store is normally capped and left free to evict, and `maxmemory-policy` is per-server. The All-In-One image runs its dedicated broker on container loopback port `6380`, alongside the independently configured WAF Redis. |

The Worker and the job broker are new in 1.7. The API is not — it shipped in 1.6 — but it was
optional there and no 1.6 reference stack ran one, whereas every 1.7 stack does. The optional web UI
(`bw-ui`) and the `bw-autoconf` controller of the [autoconf](integrations.md#docker-autoconf),
[Kubernetes](integrations.md#kubernetes) and [Swarm](integrations.md#swarm) integrations sit
alongside them.

## Integrations

The first concept is the integration of BunkerWeb into the target environment. We prefer to use the word "integration" instead of "installation" because one of BunkerWeb's goals is to integrate seamlessly into existing environments.

The following integrations are officially supported:

- [Docker](integrations.md#docker)
- [Linux](integrations.md#linux)
- [Docker autoconf](integrations.md#docker-autoconf)
- [Kubernetes](integrations.md#kubernetes)
- [Swarm](integrations.md#swarm)

If you think a new integration should be supported, do not hesitate to open a [new issue](https://github.com/bunkerity/bunkerweb/issues) on the GitHub repository.

!!! info "Going further"

    The technical details of all BunkerWeb integrations are available in the [integrations section](integrations.md) of the documentation.

## Settings

!!! tip "BunkerWeb PRO settings"
    Some plugins are reserved for the **PRO version**. Start a 30-day BunkerWeb PRO free trial from the [BunkerWeb panel](https://panel.bunkerweb.io/store/bunkerweb-pro?utm_campaign=self&utm_source=doc): order a plan, then keep **Free 30 Days Trial** as the payment method at checkout ([step-by-step guide](index.md#pro-version)).

Once BunkerWeb is integrated into your environment, you will need to configure it to serve and protect your web applications.

The configuration of BunkerWeb is done using what we call "settings" or "variables." Each setting is identified by a name such as `AUTO_LETS_ENCRYPT` or `USE_ANTIBOT`. You can assign values to these settings to configure BunkerWeb.

Here is a dummy example of a BunkerWeb configuration:

```conf
SERVER_NAME=www.example.com
AUTO_LETS_ENCRYPT=yes
USE_ANTIBOT=captcha
REFERRER_POLICY=no-referrer
USE_MODSECURITY=no
USE_GZIP=yes
USE_BROTLI=no
```

Please note that if you are using the web User Interface, the setting names are also displayed in addition to a "human-friendly" label:

<figure markdown>
  ![Overview](assets/img/settings-ui1.png){ align=center, width="800" }
  <figcaption>Settings name in the web UI</figcaption>
</figure>

You can also use the search bar and directly specify a setting name:

<figure markdown>
  ![Overview](assets/img/settings-ui2.png){ align=center, width="600" }
  <figcaption>Settings search in the web UI</figcaption>
</figure>

!!! info "Going further"

    The complete list of available settings with descriptions and possible values is available in the [feature section](features.md) of the documentation.

### Applying a change {#applying-a-change}

When you save a change, BunkerWeb sends the new configuration to every instance and asks it to apply it without reloading NGINX: client connections stay open. An instance that cannot apply the change that way reloads instead, in the same request. The same happens after a job that changed files, such as a list download.

| Applied without a reload | Reloads NGINX |
| --- | --- |
| Settings of a plugin that supports it, when they change no generated NGINX file, such as the IP lists of the blacklist and whitelist plugins | A setting written into the NGINX configuration |
| New downloaded files of a plugin that supports it | A service added, removed or renamed |
| The `modsecurity` settings, `SECURITY_MODE`, and the `modsec`, `modsec-crs`, `crs-plugins-before`, `crs-plugins-after` custom configurations ([limits](features.md#modsecurity)) | Other custom configurations and plugins added, changed or removed, and any other changed file |
| | A setting of a plugin that does not support it, which includes external and PRO plugins unless they declare it |
| | A reload you ask for from the web UI or the API |

Plugin by plugin, for the plugins shipped with BunkerWeb. A setting that is written into a generated NGINX file reloads in every case.

| Plugins | Change of their settings | New downloaded or generated files |
| --- | --- | --- |
| `blacklist`, `bunkernet`, `certificates`, `customcert`, `dnsbl`, `greylist`, `letsencrypt`, `robotstxt`, `selfsigned`, `whitelist`, `workflows` | No reload | No reload |
| `antibot`, `authbasic`, `badbehavior`, `clientcache`, `cors`, `country`, `errors`, `headers`, `limit`, `misc`, `mtls`, `redirect`, `reversescan`, `securitytxt`, `ssl`, `ui` | No reload | Reload |
| `reverseproxy`, `grpc` | No reload, except the trusted certificate, client certificate, client key and CRL settings | Reload |
| `metrics` | No reload, except `MAX_LRU_HISTORY`, `METRICS_COLLECT_TIMINGS`, `METRICS_SAVE_TO_REDIS` and `METRICS_REDIS_TTL` | Reload |
| `sessions` | No reload, except `SESSIONS_SECRET`, `SESSIONS_NAME`, `SESSIONS_IDLING_TIMEOUT`, `SESSIONS_ROLLING_TIMEOUT` and `SESSIONS_ABSOLUTE_TIMEOUT` | Reload |
| `backup`, `db`, `geoip`, `pro`, `templates` | No reload | Reload |
| `modsecurity` | No reload, except `USE_MODSECURITY` and `USE_MODSECURITY_GLOBAL_CRS` | No reload |
| `brotli`, `crowdsec`, `gzip`, `inject`, `php`, `realip`, `redis` | Reload | Reload |

General settings reload, apart from a few that are read per request or only by jobs and the control plane, such as `DNS_FAILURE_CACHE_TIME` or `BUNKERWEB_INSTANCES`.

PRO plugins apply live when they declare it: `openidc`, `saml`, `ldap`, `ui_sso`, `acme`, `wildcard`, `antiddos`, `custom_pages`, `maintenance`, `monitoring`, `openapi_validator` and `prometheus_exporter` do. `loadbalancer` reloads for upstream and health check changes, and `cache` reloads.

The worker log names each instance that applied the change (`applied the change without a reload`) or reloaded (`reloaded:`), and the instance log gives the reason of a reload (`reloading, settings not applied without it`). An instance of an older version always reloads.

To make every change reload again, set `HOT_APPLY=no` on the worker: the `bw-worker` container, the all-in-one container, or `/etc/bunkerweb/worker.env` on Linux.

## Multisite mode {#multisite-mode}

Understanding the multisite mode is essential when utilizing BunkerWeb. As our primary focus is safeguarding web applications, our solution is intricately linked to the concept of "virtual hosts" or "vhosts" (more info [here](https://en.wikipedia.org/wiki/Virtual_hosting)). These virtual hosts enable the serving of multiple web applications from a single instance or cluster.

By default, BunkerWeb has the multisite mode disabled. This means that only one web application will be served, and all settings will be applied to it. This setup is ideal when you have a single application to protect, as you don't need to concern yourself with multisite configurations.

However, when the multisite mode is enabled, BunkerWeb becomes capable of serving and protecting multiple web applications. Each web application is identified by a unique server name and has its own set of settings. This mode proves beneficial when you have multiple applications to secure, and you prefer to utilize a single instance (or a cluster) of BunkerWeb.

The activation of the multisite mode is controlled by the `MULTISITE` setting, which can be set to `yes` to enable it or `no` to keep it disabled (the default value).

Each setting within BunkerWeb has a specific context that determines where it can be applied. If the context is set to "global," the setting can't be applied per server or site but is instead applied to the entire configuration as a whole. On the other hand, if the context is "multisite," the setting can be applied globally and per server. To define a multisite setting for a specific server, simply add the server name as a prefix to the setting name. For example, `app1.example.com_AUTO_LETS_ENCRYPT` or `app2.example.com_USE_ANTIBOT` are examples of setting names with server name prefixes. When a multisite setting is defined globally without a server prefix, all servers inherit that setting. However, individual servers can still override the setting if the same setting is defined with a server name prefix.

Understanding the intricacies of multisite mode and its associated settings allows you to tailor BunkerWeb's behavior to suit your specific requirements, ensuring optimal protection for your web applications.

Here's a dummy example of a multisite BunkerWeb configuration:

```conf
MULTISITE=yes
SERVER_NAME=app1.example.com app2.example.com app3.example.com
AUTO_LETS_ENCRYPT=yes
USE_GZIP=yes
USE_BROTLI=yes
app1.example.com_USE_ANTIBOT=javascript
app1.example.com_USE_MODSECURITY=no
app2.example.com_USE_ANTIBOT=cookie
app2.example.com_WHITELIST_COUNTRY=FR
app3.example.com_USE_BAD_BEHAVIOR=no
```

Please note that multisite mode is implicit when using the web User Interface. You have the option to apply configurations directly to your services or to set global settings that will be applied to all your services (you can still apply exceptions directly to specific services):

<figure markdown>
  ![Overview](assets/img/ui-multisite.png){ align=center, width="600" }
  <figcaption>Apply a setting to all services from the web UI</figcaption>
</figure>

!!! info "The reserved `default-server` service"

    Alongside the services you create, multisite mode always carries one reserved service named `default-server`. It is the block that answers requests matching **no** configured service — an unknown hostname, a raw IP address, a `Host` nobody serves — exposed as a service so its certificate, TLS settings, response headers and error pages can be configured like any other. It is pinned at the top of the services list in the web UI and cannot be created, renamed, drafted or deleted, and it is never counted against the PRO service quota. See [Configuring the Default Server](features.md#miscellaneous).

!!! info "Going further"

    You will find concrete examples of multisite mode in the [advanced usages](advanced.md) of the documentation and the [examples](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/examples) directory of the repository.

## Custom configurations {#custom-configurations}

To address unique challenges and cater to specific use cases, BunkerWeb offers the flexibility of custom configurations. While the provided settings and [external plugins](plugins.md) cover a wide range of scenarios, there may be situations that require additional customization.

BunkerWeb is built on the renowned NGINX web server, which provides a powerful configuration system. This means you can leverage NGINX's configuration capabilities to meet your specific needs. Custom NGINX configurations can be included in various [contexts](https://docs.nginx.com/nginx/admin-guide/basic-functionality/managing-configuration-files/#contexts) such as HTTP or server, allowing you to fine-tune the behavior of BunkerWeb according to your requirements. Whether you need to customize global settings or apply configurations to specific server blocks, BunkerWeb empowers you to optimize its behavior to align perfectly with your use case.

Another integral component of BunkerWeb is the ModSecurity Web Application Firewall. With custom configurations, you have the flexibility to address false positives or add custom rules to further enhance the protection provided by ModSecurity. These custom configurations allow you to fine-tune the behavior of the firewall and ensure that it aligns with the specific requirements of your web applications.

By leveraging custom configurations, you unlock a world of possibilities to tailor BunkerWeb's behavior and security measures precisely to your needs. Whether it's adjusting NGINX configurations or fine-tuning ModSecurity, BunkerWeb provides the flexibility to meet your unique challenges effectively.

Managing custom configurations from the web User Interface is done through the **Configs** menu:

<figure markdown>
  ![Overview](assets/img/configs-ui.png){ align=center, width="800" }
  <figcaption>Manage custom configurations from the web UI</figcaption>
</figure>

!!! info "Going further"

    You will find concrete examples of custom configurations in the [advanced usages](advanced.md#custom-configurations) of the documentation and the [examples](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/examples) directory of the repository.

## Database

BunkerWeb securely stores its current configuration in a backend database, which contains essential data for smooth operation. The following information is stored in the database:

- **Settings for all services**: The database holds the defined settings for all the services provided by BunkerWeb. This ensures that your configurations and preferences are preserved and readily accessible.

- **Custom configurations**: Any custom configurations you create are also stored in the backend database. This includes personalized settings and modifications tailored to your specific requirements.

- **BunkerWeb instances**: Information about BunkerWeb instances, including their setup and relevant details, is stored in the database. This allows for easy management and monitoring of multiple instances if applicable.

- **Metadata about job execution**: The database stores metadata related to the execution of various jobs within BunkerWeb. This includes information about scheduled tasks, maintenance processes, and other automated activities.

- **Cached files**: BunkerWeb utilizes caching mechanisms for improved performance. The database holds cached files, ensuring efficient retrieval and delivery of frequently accessed resources.

Under the hood, whenever you edit a setting or add a new configuration, BunkerWeb automatically stores the changes in the database, ensuring data persistence and consistency. BunkerWeb supports multiple backend database options, including SQLite, MariaDB, MySQL, and PostgreSQL.

!!! tip
    When you rely on the web UI for day-to-day administration, we recommend switching to an external database engine (PostgreSQL or MySQL/MariaDB) instead of staying on SQLite. External engines handle concurrent requests and long-term growth more gracefully, especially in multi-user environments.

Configuring the database is straightforward using the `DATABASE_URI` setting, which follows the specified formats for each supported database:

!!! warning
    When using the Docker Integration, you must set the `DATABASE_URI` environment variable in all BunkerWeb containers (except the BunkerWeb container itself), to ensure that all components can access the database correctly. This is crucial for maintaining the integrity and functionality of the system.

    In all cases, ensure that `DATABASE_URI` is set before starting BunkerWeb, as it is required for proper operation.

- **SQLite**: `sqlite:///var/lib/bunkerweb/db.sqlite3`
- **MariaDB**: `mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db`
- **MySQL**: `mysql+pymysql://bunkerweb:changeme@bw-db:3306/db`
- **PostgreSQL**: `postgresql://bunkerweb:changeme@bw-db:5432/db`

By specifying the appropriate database URI in the configuration, you can seamlessly integrate BunkerWeb with your preferred database backend, ensuring efficient and reliable storage of your configuration data.

### Database compatibility matrix

| Integration        | PostgreSQL          | MariaDB             | MySQL              | SQLite      |
| :----------------- | :------------------ | :------------------ | :----------------- | :---------- |
| **Docker**         | ✅ `v18` and earlier (64-bit images; 32-bit: `v17`) | ✅ `v11` and earlier | ✅ `v9` and earlier | ✅ Supported |
| **Kubernetes**     | ✅ `v18` and earlier (64-bit images; 32-bit: `v17`) | ✅ `v11` and earlier | ✅ `v9` and earlier | ✅ Supported |
| **Autoconf**       | ✅ `v18` and earlier (64-bit images; 32-bit: `v17`) | ✅ `v11` and earlier | ✅ `v9` and earlier | ✅ Supported |
| **Linux packages** | See notes below     | See notes below     | See notes below    | ✅ Supported |

!!! info "Notes"
    - **PostgreSQL**: the container images ship the `v18` client, taken from the [PostgreSQL project's own apt repository](https://www.postgresql.org/download/linux/) rather than from Debian (which stops at `v17`). `pg_dump` refuses a server newer than itself but handles older ones, so the same client backs up `v13` through `v18` servers — no action is needed for an existing `v16` or `v17` deployment. **This applies to the 64-bit images only** (`linux/amd64`, `linux/arm64`): the PostgreSQL project publishes no 32-bit packages, so the `linux/386` and `linux/arm/v7` images keep Debian's `v17` client and cannot back up a `v18` server. Use a 64-bit deployment if you run PostgreSQL 18.
    - **Linux**: Support depends on your distribution's packages. The `.deb` packages ask for `postgresql-client-18` and fall back to your distribution's `postgresql-client` when the PostgreSQL repository is not configured — Debian and Ubuntu ship `v14` to `v17` depending on the release, and backing up a `v18` server requires adding the [PostgreSQL apt repository](https://www.postgresql.org/download/linux/) and installing `postgresql-client-18` on the host. Fedora already ships a `v18` client; on RHEL the client is not installed by the package at all and must be added by hand (see the [PostgreSQL yum repository](https://www.postgresql.org/download/linux/redhat/)). The same applies to the MariaDB/MySQL clients. If the PostgreSQL server major is newer than the Linux `pg_dump` client, backups fail with `server version mismatch`; install a matching client from the [PGDG repository](integrations.md#debian-ubuntu-postgresql-backups).
    - **SQLite**: Ships with the packages and is ready to use.

Helpful external resources for installing database clients:

- [PostgreSQL download and repository guide](https://www.postgresql.org/download/)
- [MariaDB repository configuration tool](https://mariadb.org/download/?t=repo-config)
- [MySQL repository setup guide](https://dev.mysql.com/doc/mysql-yum-repo-quick-guide/en/)
- [SQLite download page](https://www.sqlite.org/download.html)

<figure markdown>
  ![Overview](assets/img/bunkerweb_db.svg){ align=center, width="800" }
  <figcaption>Database Schema</figcaption>
</figure>

## Scheduler {#scheduler}

For seamless coordination and automation, BunkerWeb employs a specialized service known as the scheduler. The scheduler plays a vital role in ensuring smooth operation by performing the following tasks:

- **Storing settings and custom configurations**: The scheduler is responsible for storing all the settings and custom configurations within the backend database. This centralizes the configuration data, making it easily accessible and manageable.

- **Scheduling tasks (jobs)**: The scheduler decides when each job should run — periodic maintenance, scheduled updates, blocklist and certificate refreshes — and dispatches it. Since 1.7 it does not execute the job itself: it dispatches it through the **API** onto the **job broker**, and a **Worker** picks it up and runs it, writing the result back to the shared database. A stack whose API, worker or broker is missing therefore schedules jobs that never run, with nothing failing loudly; see [Background jobs never run](troubleshooting.md#background-jobs).

- **Generating BunkerWeb configuration**: The scheduler generates a configuration that is readily understood by BunkerWeb. This configuration is derived from the stored settings and custom configurations, ensuring that the entire system operates cohesively.

- **Acting as an intermediary for other services**: The scheduler acts as an intermediary, facilitating communication and coordination between different components of BunkerWeb. It interfaces with services such as the web UI or autoconf, ensuring a seamless flow of information and data exchange.

In essence, the scheduler serves as the brain of BunkerWeb, orchestrating various operations and ensuring the smooth functioning of the system.

The scheduler always runs as its own process. In container-based integrations it is a dedicated container (`bw-scheduler`) — except in the [All-In-One image](integrations.md#all-in-one-aio-image), which supervises it next to the API and the Worker inside one container; on Linux it is a dedicated systemd unit, `bunkerweb-scheduler`, alongside `bunkerweb`, `bunkerweb-api` and `bunkerweb-worker`.

By employing the scheduler, BunkerWeb streamlines the automation and coordination of essential tasks, enabling efficient and reliable operation of the entire system.

If you are using the web User Interface, you can manage scheduler jobs by clicking on **Jobs** from the menu:

<figure markdown>
  ![Overview](assets/img/jobs-ui.png){ align=center, width="800" }
  <figcaption>Manage jobs from the web UI</figcaption>
</figure>

### Worker queue isolation

The Docker worker, All-In-One image and Linux packages start separate Celery processes for the `default` and `heavy` queues. The default process has two execution slots; the heavy process has one, so long jobs routed to `heavy` do not occupy the default slots. On Linux the processes run as `bunkerweb-worker` and `bunkerweb-worker-heavy`, sharing `/etc/bunkerweb/worker.env`.

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `WORKER_QUEUES` | `default` | Queues consumed by the first process. |
| `WORKER_CONCURRENCY` | `2` | Execution slots in the first process. |
| `WORKER_MAX_MEMORY_KB` | `300000` | Per-child memory recycling threshold in KiB. |
| `WORKER_HEAVY_QUEUES` | `heavy` | Queues consumed by the second process; an explicitly empty value disables it. |
| `WORKER_HEAVY_CONCURRENCY` | `1` | Execution slots in the second process. |
| `WORKER_HEAVY_MAX_MEMORY_KB` | Value of `WORKER_MAX_MEMORY_KB` | Per-child memory recycling threshold for the second process. |
| `WORKER_HEAVY_HOSTNAME` | `worker-heavy@%h` | Celery hostname of the second process. |
| `WORKER_FAILOVER_GRACE` | `30` | Docker: seconds to let the surviving process stop after a master fails, before forcing its exit; normal container shutdown remains warm. |

Keep the two queue lists disjoint to preserve isolation. Existing deployments that explicitly set `WORKER_QUEUES=default,heavy` retain that override: change it to `default` to isolate heavy jobs. To retain the previous single-process layout, set both `WORKER_QUEUES=default,heavy` and `WORKER_HEAVY_QUEUES=`. Restart the worker container, All-In-One container, or both Linux worker services after changing these values. The memory thresholds recycle children after a task; they are not hard process memory limits.

### Instances health check

Since version 1.6.0, the scheduler possesses a built-in health check system that monitors the health of instances. If an instance becomes unhealthy, the scheduler will stop sending the configuration to it. If the instance becomes healthy again, the scheduler will resume sending the configuration.

The health check interval is set by the `HEALTHCHECK_INTERVAL` environment variable, with a default value of `30`, meaning the scheduler will check the health of the instances every 30 seconds.

## Templates {#templates}

BunkerWeb leverages the power of templates to simplify the configuration process and enhance flexibility. Templates provide a structured and standardized approach to defining settings and custom configurations, ensuring consistency and ease of use.

- **Predefined templates**: The community version offers three predefined templates that encapsulate common custom configurations and settings. These templates serve as a starting point for configuring BunkerWeb, enabling quick setup and deployment. The predefined templates are the following:
    - **low**: A basic template that provides essential settings for web application protection.
    - **medium**: A balanced template that offers a mix of security features and performance optimizations.
    - **high**: An advanced template that focuses on robust security measures and comprehensive protection.

- **Custom templates**: In addition to predefined templates, BunkerWeb allows users to create custom templates tailored to their specific requirements. Custom templates enable fine-tuning of settings and custom configurations, ensuring that BunkerWeb aligns perfectly with the user's needs.

!!! tip "Ready-to-use community templates"

    Browse the [BunkerWeb templates repository](https://github.com/bunkerity/bunkerweb-templates#installing-templates) and follow its installation guide. The web UI method is recommended for most users; a plugin layout is also documented for managed deployments. Once installed, select the template through easy mode or with the `USE_TEMPLATE` setting.

With the web User Interface, templates are available through **easy mode** when you add or edit a service:

<figure markdown>
  ![Overview](assets/img/templates-ui.png){ align=center, width="800" }
  <figcaption>Templates usage from the web UI</figcaption>
</figure>

**Creating custom templates**

Creating a custom template is a straightforward process that involves defining the desired settings, custom configurations, and steps in a structured format.

* **Template structure**: A custom template consists of a name, a series of settings, custom configurations, and optional steps. The template structure is defined in a JSON file that adheres to the specified format. The key components of a custom template include:
    * **Settings**: A setting is defined with a name and corresponding value. This value will override the default value of the setting. **Only multisite settings are supported.**
    * **Configs**: A custom configuration is a path to an NGINX configuration file that will be included as a custom configuration. To know where to place the custom configuration file, refer to the example of a plugin's tree below. **Only multisite configuration types are supported.**
    * **Steps**: A step contains a title, subtitle, settings, and custom configurations. Each step represents a configuration step that the user can follow to set up BunkerWeb according to the custom template in the web UI.

!!! info "Specifications about steps"

    If steps are declared, **it is not mandatory to include all the settings and custom configurations in the settings and configs sections**. Keep in mind that when a setting or a custom configuration is declared in a step, the user will be allowed to make edits to it in the web UI.

* **Template file**: The custom template is defined in a JSON file in a `templates` folder inside the plugin directory that adheres to the specified structure. The template file contains a name, the settings, custom configurations, and steps required to configure BunkerWeb according to the user's preferences.

* **Selecting a template**: Once the custom template is defined, users can select it during the easy-mode configuration process of a service in the web UI. A template can also be selected with the `USE_TEMPLATE` setting in the configuration. The name of the template file (without the `.json` extension) should be specified as the value of the `USE_TEMPLATE` setting.

!!! warning "Templates and settings you configure yourself"

    Where a template declares a setting that you also configure yourself, a template selected on the service wins over the global value, a template selected globally loses to the global value, and a value set on the service wins over both. A global value counts wherever you set it: environment variables, API or web UI.

    A template never adds a second location for a URL you already serve: if you declare a reverse proxy slot under another number (for example `REVERSE_PROXY_URL_1=/`), or a gRPC location with the same URL, the template's own reverse proxy slot for that URL is ignored, and the same goes for a template's gRPC slot. A template slot with a different URL is kept.

    On a service that a template applies to, a value that you declare in the environment or as an autoconf label or annotation is kept, even when it equals the one that the service would inherit. It stays in force when a template or a global value changes later. Naming a template on a service in the environment, in a label or through the service endpoints of the API selects it there, even when it is also the global one. The web UI selects the global template on a service only when you pick it in the templates step of the page that creates a service, or when you switch the service to it from another choice made on that service.

    A value set through the API or the web UI that equals the one the service already gets from a template is not stored, so it follows a later change of that template or of the global value. To pin it, declare it in the environment or as a label.

    The `low`, `medium` and `api` templates set `CONTENT_SECURITY_POLICY` to an empty value, and `low` and `api` do the same for `PERMISSIONS_POLICY`. A service that selects one of them sends no such header, even when your global settings carry a policy. Set the value on the service to keep it.

Example of a custom template file:
```json
{
    "name": "template name",
	// optional
    "settings": {
        "SETTING_1": "value",
        "SETTING_2": "value"
    },
	// optional
    "configs": [
        "modsec/false_positives.conf",
        "modsec/non_editable.conf",
		"modsec-crs/custom_rules.conf"
    ],
	// optional
    "steps": [
        {
            "title": "Title 1",
            "subtitle": "subtitle 1",
            "settings": [
                "SETTING_1"
            ],
            "configs": [
                "modsec-crs/custom_rules.conf"
            ]
        },
        {
            "title": "Title 2",
            "subtitle": "subtitle 2",
            "settings": [
                "SETTING_2"
            ],
            "configs": [
                "modsec/false_positives.conf"
            ]
        }
    ]
}
```

Example of a plugin's tree including custom templates:
```tree
.
├── plugin.json
└── templates
    ├── my_other_template.json
    ├── my_template
    │   └── configs
    │       ├── modsec
    │       │   ├── false_positives.conf
    │       │   └── non_editable.conf
    │       └── modsec-crs
    │           └── custom_rules.conf
    └── my_template.json
```
