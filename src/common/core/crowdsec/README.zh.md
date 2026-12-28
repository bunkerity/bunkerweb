<figure markdown>
  ![概述](assets/img/crowdsec.svg){ align=center, width="600" }
</figure>

CrowdSec 插件将 BunkerWeb 与 CrowdSec 安全引擎集成，为抵御各种网络威胁提供额外的保护层。此插件充当 [CrowdSec](https://crowdsec.net/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs) 拦截器，根据 CrowdSec API 的决策拒绝请求。

CrowdSec 是一种现代的开源安全引擎，它基于行为分析和社区的集体情报来检测和阻止恶意 IP 地址。您还可以配置[场景](https://docs.crowdsec.net/docs/concepts?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs#scenarios)来根据可疑行为自动封禁 IP 地址，从而受益于一个众包的黑名单。

**工作原理：**

1.  CrowdSec 引擎会分析日志并检测您基础设施上的可疑活动。
2.  当检测到恶意活动时，CrowdSec 会创建一个决策来阻止违规的 IP 地址。
3.  BunkerWeb 作为拦截器，会向 CrowdSec 本地 API 查询有关传入请求的决策。
4.  如果客户端的 IP 地址有活动的阻止决策，BunkerWeb 会拒绝其访问受保护的服务。
5.  可选地，应用程序安全组件可以执行深度请求检查以增强安全性。

!!! success "主要优点"

      1. **社区驱动的安全：** 受益于整个 CrowdSec 用户社区共享的威胁情报。
      2. **行为分析：** 基于行为模式而不是签名来检测复杂的攻击。
      3. **轻量级集成：** 对您的 BunkerWeb 实例的性能影响最小。
      4. **多层次保护：** 结合边界防御（IP 阻止）和应用程序安全，实现深度保护。

### 前置条件

- CrowdSec 本地 API，BunkerWeb 可以访问（通常为运行在同一主机或同一 Docker 网络中的代理）。
- 访问 BunkerWeb 访问日志（默认路径 `/var/log/bunkerweb/access.log`），以便 CrowdSec 代理分析请求。
- 在 CrowdSec 主机上可使用 `cscli`，用于注册 BunkerWeb 的 bouncer 密钥。

### 集成流程

1. 准备 CrowdSec 代理，使其能够摄取 BunkerWeb 日志。
2. 配置 BunkerWeb，以便查询 CrowdSec 本地 API。
3. 通过 `/crowdsec/ping` API 或管理界面中的 CrowdSec 卡片验证连接。

以下各节将依次说明这些步骤。

### IP 调查与决策移除

在 Web 界面中打开 **附加页面 → CrowdSec**，查看各个已配置的连接、受影响的服务、本地 API 连通性和决策同步状态。CrowdSec 插件状态卡片以及报告和封禁页面中的 **调查 IP** 操作都会打开同一页面。调查链接会预先填入 IP 地址。当多个服务或实例使用 CrowdSec 时，请选择相应连接。

调查结果汇总当前 CrowdSec 决策、可用的 CrowdSec 告警、保留的 BunkerWeb 报告和 BunkerWeb 本地封禁。当前决策与报告中捕获的证据分开展示。新的 CrowdSec 报告会保留可用的决策 ID、来源、场景、目标、处置措施和到期时间，即使相关决策已到期或被移除。AppSec 拒绝与 AppSec 故障策略导致的拒绝使用不同的来源标识。历史证据遵循现有的报告保留设置；旧报告和已从缓存中逐出的可选元数据可能没有额外详情。告警查看功能仅展示有限的事件元数据，不暴露原始请求正文、Cookie 或认证标头。

本地报告和服务专属封禁仅限于所选连接的服务范围；BunkerWeb 全局封禁也会包含在结果中。如果无法再从实例已加载的配置中确定该范围，调查将停止，以免返回其他服务的证据。当本地 API 不可用但连接配置仍已加载时，保留的报告依然可以访问。

**CrowdSec 允许列表** 部分展示引擎的原生允许列表、条目、备注、到期时间，以及列表由本地还是 CrowdSec Console 管理。IP 调查会检查引擎当前的允许列表状态，并显示匹配原因。读取和检查允许列表需要下文所述的管理凭据。界面会区分检查不可用和 IP 不在允许列表中这两种情况。允许列表例外适用于整个 CrowdSec 引擎，不会移除 BunkerWeb 本地封禁。CrowdSec 1.8.0 通过 LAPI 提供读取和检查操作；修改原生允许列表则需要在其主机上使用 `cscli`，或通过独立的 Console 管理权限完成。

现有的 `CROWDSEC_API_KEY` 是 **bouncer 密钥**，支持读取决策，但不能移除决策或查看告警。要启用这些操作，请在相应的 CrowdSec 引擎上注册专用机器，并配置以下两个可选的多站点设置：

- `CROWDSEC_MANAGEMENT_LOGIN`：专用机器的登录名。
- `CROWDSEC_MANAGEMENT_PASSWORD`：该机器的密码。

按照 CrowdSec 的[本地 API 认证流程](https://doc.crowdsec.net/docs/local_api/authentication/)注册机器，并妥善保管凭据。任一设置为空时，管理功能均不可用。内置引擎和外部引擎使用相同配置：请求经由所选 BunkerWeb 实例发送，因此内置本地 API 可以继续仅监听 localhost。管理操作的 HTTPS 请求使用 BunkerWeb 的 TLS 信任配置验证服务器证书，与 AppSec 的验证设置相互独立；只有 `CROWDSEC_API_SSL_VERIFY=no` 会关闭该验证。

**移除 CrowdSec 决策** 与解除 BunkerWeb 封禁是不同的操作。在 Web 界面中移除决策需要具有写入权限的管理员、已配置的管理凭据，并确认所选决策；API 不能处于只读模式。移除针对地址范围的决策会影响整个范围。在共享引擎上移除决策也会影响使用该决策的其他 bouncer。移除前会再次核对所选 ID、范围、目标和处置措施；其他决策和本地封禁会被保留。

成功响应会确认决策已从本地 API 移除，并显示仍然匹配的决策。Bouncer 会在配置的流刷新或 live 模式缓存到期后获取变化；界面会将传播状态标记为待完成，而不会声称所有客户端都已获准访问。其他决策、本地封禁、新检测结果或 AppSec 规则仍可能阻止请求。移除结果会记录到日志中，同时包含已认证的操作者及所选连接和决策。

公共 API 提供相同的操作：

- `GET /crowdsec`：连接、同步状态和各实例的错误。
- `GET /crowdsec/{connection_id}/decisions`：按 `ip`、`origin` 或 `scenario` 筛选；使用 `offset` 和 `limit` 分页（上限为 200）。
- `GET /crowdsec/{connection_id}/ips/{ip}`：调查结果，最多包含 200 条决策、50 条告警和 50 份报告，并显示总数或上限，以及明确标记为不可用的部分。
- `GET /crowdsec/{connection_id}/alerts/{alert_id}`：已过滤敏感数据的告警详情。
- `GET /crowdsec/{connection_id}/allowlists`：原生允许列表，使用 `offset` 和 `limit` 分页；每个列表最多返回 200 个条目，同时显示完整的条目总数。
- `GET /crowdsec/{connection_id}/allowlists/check?ip={ip}`：当前是否匹配原生允许列表，以及匹配原因。
- `DELETE /crowdsec/{connection_id}/decisions/{decision_id}`：在 JSON 请求体中包含所选的 `scope`、`value` 和 `decision_type`。

请原样使用返回的连接 ID。它包含实例身份，因此不同实例上相同的 localhost URL 仍会被区分。API 管理员可以使用这些操作。委派的 API 用户需要在现有 `bans` 资源下获得独立的 `crowdsec_read` 或 `crowdsec_delete` 权限，权限范围为返回的连接 ID 或 `*`。使用 `GET /crowdsec` 列出连接需要将权限授予 `*`。普通的 `ban_delete` 权限不允许移除 CrowdSec 决策。无需进行数据库迁移。

运行时按目标保留各条独立决策，因此移除一条决策不会抹去同一 IP 或范围上的其他封禁。可选的报告元数据使用独立的 24 MiB (`CROWDSEC_METADATA_CACHE_SIZE=24m`) 缓存，不会逐出用于执行封禁的条目。流刷新使用 `/var/run/bunkerweb` 中的非阻塞进程锁，锁会一直保持到更新发布完成，并在 worker 退出时自动释放。

流模式最多保留两个快照槽位，仅在完整快照存储成功后切换。配置未变的 nginx 重载会保留当前快照并请求增量更新。快照缺失、决策配置改变、上次启动未完成，或距离上次成功同步超过 300 秒与 `CROWDSEC_UPDATE_FREQUENCY` 的 30 倍两者中的较大值时，会强制获取完整快照。每个缓存前缀每分钟最多记录一次同步错误，恢复后记录一次通知。决策缓存已满时，请增大 `CROWDSEC_CACHE_SIZE` 以容纳两个快照并重载 BunkerWeb。重载时调整决策内存区大小会创建空缓存并触发完整同步；仅调整元数据内存区大小会清空可选元数据。

从早期版本原地升级时，旧版本的有效记录保留原始 TTL，因此即使新的关闭超时更短，正在退出的旧工作进程仍可继续执行这些决策。分配快照前会清理过时的代际记录。除两个快照槽位外，还应为这些旧记录预留缓存空间；分配失败时保留原有防护，并报告同步错误。请按以下数据确定决策缓存大小，这些数据使用合成的互不相同的 IPv4 目标和一小时 TTL 测得：稳定状态（两个快照槽位）下约为每条决策 1.1 KiB，升级期间旧记录仍有效时约为每条决策 1.4 KiB，二者均已向上取整以留有余量。例如，100,000 条决策在稳定状态下约需 `120m`，升级期间约需 `150m`。按这些数据，默认值 `100m` 在稳定状态下可容纳约 90,000 条决策，升级期间约 70,000 条。IPv6 或网段等其他目标类型可能占用更多，因此请按列表规模设置 `CROWDSEC_CACHE_SIZE`，最好在升级前完成。

流请求被中断或失败后，下次轮询会强制获取完整快照。距离上次成功完整同步超过 3600 秒时，也会执行一次完整校准。初始化期间，本地 API 的直接查询结果按有效凭据和策略使用独立缓存。查询失败后，仅该策略暂停查询 `CROWDSEC_UPDATE_FREQUENCY`；故障期间未知 IP 会被放行。已知的封禁和验证码决策仍执行至各自到期。初始化查询结果和恢复的决策都不会覆盖更新的已发布快照。

流模式将每个完整快照和有变更的增量保存至 `/var/lib/bunkerweb/crowdsec-state-*.json`，记录各决策的绝对到期时间，并在 `crowdsec-binding-*.json` 中保存服务关联。这些文件不受调度器缓存推送影响，可在缓存区调整大小、策略变更（包括 API URL 或密钥轮换）、nginx 重载，以及保留文件系统的同一容器重启后继续使用。新快照发布前，继续使用旧的已发布快照或恢复的检查点执行决策。初始化时恢复检查点。工作进程共享检查点版本；版本过期的工作进程会先通过定时器重新读取文件，再用于故障期间的回退。文件写入也仅在定时器中进行。若检查点无法读取或已损坏（包括工作进程启动时或更新被中断之后），回退检查会拒绝请求，直到其重新可读或成功同步将其重写。变更立即保存，但写入期间发生崩溃（包括断电）可能导致检查点丢失。属于其他配置的检查点会被忽略；两种情况都会记录限频错误。使用全新文件系统重新创建容器时，初始决策为空；若 LAPI 不可用，未知 IP 仍会被放行。

### CrowdSec 封禁

默认情况下，BunkerWeb 会针对每个请求询问 CrowdSec。将 `CROWDSEC_BAN_REFRESH` 设置为一个时长（例如 `5m`），即可把 CrowdSec 的拦截转换为 **CrowdSec 封禁**：一种短期的 BunkerWeb 封禁，称为租约（lease），只要 CrowdSec 决策持续有效，它就会被续期。该 IP 之后的请求会在封禁检查处被拦下，先于其他插件，也先于对 CrowdSec 的查询。该封禁会显示在“封禁”页面，带有 **CrowdSec 租约**徽章和**调查**操作。默认值 `0` 保持原有行为，不创建任何封禁。

租约是一种普通的 BunkerWeb 封禁：其原因为 `crowdsec`，与其他封禁存放在同一张数据库表中，API 将其报告为 `kind: "crowdsec_lease"`。没有需要单独规划容量的存储，也没有架构变更。拦截请求的实例会创建租约，每分钟运行一次的 `sync-bans` 任务会将其学习到数据库中。租约在重启后不会被恢复到实例上：下一个被拦截的请求会重新创建它。

- **何时创建租约：** 仅当 BunkerWeb 自身因本地 API 的 `ban` 决策拦截了请求时才会创建，要求 `SECURITY_MODE` 为 `block`，且决策尚未过期。AppSec 拒绝、失败策略以及验证码或质询等其他处置，都不会创建租约。
- **持续多久：** 取 `CROWDSEC_BAN_REFRESH` 与最长的有效封禁决策的剩余时间中较短者，最少一秒。租约结束后，下一个请求会再次向 CrowdSec 检查，如果仍有决策适用，则创建新的租约。
- **显式封禁优先：** 租约绝不会替换由手动、Web UI、API、Bad behavior 或其他插件添加的有效封禁，并且这些类型的封禁会先于同一 IP 的租约被报告。
- **时效性：** 当决策直接在 CrowdSec 中被移除（通过 `cscli`、在 Console 中、通过列表刷新或通过 allowlist）时，该 IP 最迟在以下各项之和之后被放行：`CROWDSEC_BAN_REFRESH`、CrowdSec 缓存延迟（stream 模式为 `CROWDSEC_UPDATE_FREQUENCY`，live 模式为 `CROWDSEC_CACHE_EXPIRATION`），以及启用 Redis 时其他实例上本地副本最多 30 秒。在 stream 模式下，只要最近一次成功同步早于 `CROWDSEC_UPDATE_FREQUENCY` 的两倍，就不会创建新的租约。
- **排除的位置：** 服务上的任何 `CROWDSEC_EXCLUDE_LOCATION` 都会关闭该服务的 CrowdSec 封禁，因为封禁同样会拦截被排除的路径。CrowdSec 仍会在那里检查每个请求。当插件排除其自身的质询位置时，同样如此。
- **范围：** 在多站点模式下，租约仅适用于请求被拦截的那个服务；在单站点模式下，租约全局适用。默认服务器从不询问 CrowdSec，因此从不创建租约。
- **TLS 握手：** 在 `BANS_TLS_DROP_REASONS` 中列出 `crowdsec`，即可在 TLS 握手开始时关闭持有租约的 IP 的连接，而不是返回 403 页面（参见[在 TLS 握手阶段丢弃被封禁的连接](#bans-tls-drop)）。

**解除封禁与 CrowdSec。** 移除 CrowdSec 封禁时也会移除其背后的 CrowdSec 决策，否则该 IP 会在下一次检查时再次被封禁。Web UI、API 和 `bwcli unban` 遵循相同的流程：

- 它需要为每个包含所选决策的连接提供管理凭据（`CROWDSEC_MANAGEMENT_LOGIN` 和 `CROWDSEC_MANAGEMENT_PASSWORD`）。使用 API 时，除了 `ban_delete`，还需要在每个相关连接上拥有 `crowdsec_delete` 权限。
- 在移除任何 CrowdSec 决策之前，您必须确认决策列表（IP 或网段、类型、来源和场景）。`bwcli unban` 为此提供 `-confirm`：不带它时，该命令只打印列表，不会更改任何内容，无论是 CrowdSec 还是 BunkerWeb。该命令只能在能够访问数据库的主机上运行，通常是调度器主机。其他位置请使用 Web UI 或 API。
- 如果发现该拦截的连接已宕机或已消失，则拒绝解除封禁。租约会在 `CROWDSEC_BAN_REFRESH` 内自行过期。
- 首先删除决策。然后 BunkerWeb 请求每个为该 IP 提供服务的连接刷新它，从每个实例和 Redis 中移除租约，最后撤销数据库记录。如果某个决策无法移除，其余所选决策仍会被删除，但会跳过后续步骤并保留租约。结果会报告为部分完成，并列出已删除和失败的决策。在失败的决策被移除之前，该 IP 仍处于被拦截状态。重试是安全的：已经不存在的决策视为已移除。
- 如果在移除租约期间某个实例宕机，结果会报告为部分完成，但数据库记录会被撤销，并且在该实例恢复时，会通过租约标识符在该实例上重放这次移除。
- 如果在解除封禁期间租约被续期，或被显式封禁替换，则不会移除任何内容，结果会报告为已更改。请重试。
- 来自中央 API 或列表的决策（来源为 `CAPI` 和 `lists`）可能会在下次刷新时回来。如需永久例外，请创建 CrowdSec allowlist。
- 移除网段决策会影响整个网段。已为该网段内其他 IP 创建的租约会保留到其时长结束，最长为 `CROWDSEC_BAN_REFRESH`。
- 只会移除租约。同一 IP 上任何范围的显式封禁都是单独的一行：它会保留，并需单独解除。

**可接受的限制。**

- 租约是根据请求被拦截时的决策状态构建的，因此在同一秒内被移除的决策仍可能产生租约。它最长持续 `CROWDSEC_BAN_REFRESH`，且绝不会超过当时该决策剩余的时间。
- 当租约的标识数据（实例、连接、服务范围）存储后超过 1024 个字符时，不会创建租约，请求像以前一样被拒绝。随租约保存的详细信息仅限于前十条决策和 4096 个存储字符；会先丢弃可选的详细信息，绝不会丢弃标识数据。
- 没有 Redis 时，每个实例各自创建并保留自己的租约。“封禁”页面只显示一次由多个实例执行的租约，解除封禁会将其从每个实例中移除。
- “封禁”页面的统计磁贴统计存储在数据库中的封禁。存在时间不足一分钟的租约会先从实例显示在表格中，之后才会被计入统计。

### 第&nbsp;1&nbsp;步 – 准备 CrowdSec 摄取 BunkerWeb 日志

=== "Docker"
    **采集文件**

    您需要运行一个 CrowdSec 实例，并将其配置为解析 BunkerWeb 日志。请在采集文件中将 `type` 参数设置为专用的 `bunkerweb` 值（假设 BunkerWeb 日志按原样存储，没有附加数据）：

    ```yaml
    filenames:
      - /var/log/bunkerweb.log
    labels:
      type: bunkerweb
    ```

    如果在 CrowdSec 容器内仍然看不到该集合，请运行 `docker exec -it <crowdsec-container> cscli hub update`，然后重启该容器（`docker restart <crowdsec-container>`），以加载新的资源。请将 `<crowdsec-container>` 替换为 CrowdSec 容器的实际名称。

    **应用程序安全组件（*可选*）**

    CrowdSec 还提供了一个[应用程序安全组件](https://docs.crowdsec.net/docs/appsec/intro?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs)，可用于保护您的应用程序免受攻击。如果您想使用它，必须为 AppSec 组件创建另一个采集文件：

    ```yaml
    appsec_configs:
      - crowdsecurity/appsec-default
    labels:
      type: appsec
    listen_addr: 0.0.0.0:7422
    source: appsec
    ```

    `appsec_configs`（复数）是一个列表并且是追加式的，因此额外的 AppSec 配置会扩展 `appsec-default` 而不是替换它。单数形式的 `appsec_config` 只接受一个名称，且不能与复数键同时使用——如果打算启用机器人检测，请使用复数形式。

    **Syslog**

    对于基于容器的集成，我们建议将 BunkerWeb 容器的日志重定向到 syslog 服务，以便 CrowdSec 可以轻松访问它们。这是一个 syslog-ng 的示例配置，它会将来自 BunkerWeb 的原始日志存储到本地的 `/var/log/bunkerweb.log` 文件中：

    ```syslog
    @version: 4.10

    source s_net {
        udp(
            ip("0.0.0.0")
        );
    };

    template t_imp {
        template("$MSG\n");
        template_escape(no);
    };

    destination d_file {
        file("/var/log/bunkerweb.log" template(t_imp) logrotate(enable(yes), size(100MB), rotations(7)));
    };

    log {
        source(s_net);
        destination(d_file);
    };
    ```

    **Docker Compose**

    这是您可以使用的 docker-compose 样板（不要忘记更新 bouncer 密钥）：

    ```yaml
    x-bw-env: &bw-env
      # 我们使用一个锚点来避免在两个服务中重复相同的设置
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # 确保设置正确的 IP 范围，以便调度器可以将配置发送到实例
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
      API_URL: "http://bw-api:8888"
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # 记得为数据库设置一个更强的密码

    services:
      bunkerweb:
        # 这是将用于在调度器中识别实例的名称
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # 用于 QUIC / HTTP3 支持
        environment:
          <<: *bw-env # 我们使用锚点来避免为所有服务重复相同的设置
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services
        logging:
          driver: syslog # 将日志发送到 syslog
          options:
            syslog-address: "udp://10.20.30.254:514" # syslog 服务的 IP 地址

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # 确保设置正确的实例名称
          SERVER_NAME: ""
          MULTISITE: "yes"
          USE_CROWDSEC: "yes"
          CROWDSEC_API: "http://crowdsec:8080" # 这是同一网络中 CrowdSec 容器 API 的地址
          CROWDSEC_APPSEC_URL: "http://crowdsec:7422" # 如果您不想使用 AppSec 组件，请注释掉此行
          CROWDSEC_API_KEY: "s3cr3tb0unc3rk3y" # 记得为 bouncer 设置一个更强的密钥
        volumes:
          - bw-storage:/data # 用于持久化缓存和备份等其他数据
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        environment:
          <<: *bw-env
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-worker:
        image: bunkerity/bunkerweb-worker:1.7.0-alpha
        volumes:
          - bw-worker-storage:/data
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb"
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-jobs-broker:
        image: valkey/valkey:8-alpine
        # noeviction 和 appendonly：broker 淘汰数据或重启时不得丢失排队中的任务。
        command: ["valkey-server", "--save", "", "--appendonly", "yes", "--maxmemory", "256mb", "--maxmemory-policy", "noeviction"]
        volumes:
          - bw-jobs-broker-data:/data
        restart: "unless-stopped"
        networks:
          - bw-universe

      bw-db:
        image: mariadb:11
        # 我们设置了最大允许的数据包大小以避免大查询的问题
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # 记得为数据库设置一个更强的密码
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      crowdsec:
        image: crowdsecurity/crowdsec:v1.8.0 # 使用最新版本，但为了更好的稳定性和安全性，请始终固定版本
        volumes:
          - cs-data:/var/lib/crowdsec/data # 持久化 CrowdSec 数据
          - bw-logs:/var/log:ro # BunkerWeb 的日志，供 CrowdSec 解析
          - ./acquis.yaml:/etc/crowdsec/acquis.yaml # BunkerWeb 日志的采集文件
          - ./appsec.yaml:/etc/crowdsec/acquis.d/appsec.yaml # 如果您不想使用 AppSec 组件，请注释掉此行
        environment:
          BOUNCER_KEY_bunkerweb: "s3cr3tb0unc3rk3y" # 记得为 bouncer 设置一个更强的密钥
          COLLECTIONS: "bunkerity/bunkerweb crowdsecurity/appsec-virtual-patching crowdsecurity/appsec-generic-rules"
          #   COLLECTIONS: "bunkerity/bunkerweb" # 如果您不想使用 AppSec 组件，请改用此行
        networks:
          - bw-universe

      syslog:
        image: balabit/syslog-ng:4.10.2
        cap_add:
          - NET_BIND_SERVICE  # 绑定到低端口
          - NET_BROADCAST  # 发送广播
          - NET_RAW  # 使用原始套接字
          - DAC_READ_SEARCH  # 绕过权限读取文件
          - DAC_OVERRIDE  # 覆盖文件权限
          - CHOWN  # 更改所有权
          - SYSLOG  # 写入系统日志
        volumes:
          - bw-logs:/var/log/bunkerweb # 用于存储日志的卷
          - ./syslog-ng.conf:/etc/syslog-ng/syslog-ng.conf # syslog-ng 配置文件
        networks:
            bw-universe:
              ipv4_address: 10.20.30.254

    volumes:
      bw-data:
      bw-worker-storage:
      bw-jobs-broker-data:
      bw-storage:
      bw-logs:
      cs-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24 # 确保设置正确的 IP 范围，以便调度器可以将配置发送到实例
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

=== "Linux"

    您需要安装 CrowdSec 并将其配置为解析 BunkerWeb 日志。请按照[官方文档](https://doc.crowdsec.net/docs/getting_started/install_crowdsec?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs#scenarios)进行操作。

    要使 CrowdSec 能够解析 BunkerWeb 日志，请将以下行添加到位于 `/etc/crowdsec/acquis.yaml` 的采集文件中：

    ```yaml
    filenames:
      - /var/log/bunkerweb/access.log
      - /var/log/bunkerweb/error.log
      - /var/log/bunkerweb/modsec_audit.log
    labels:
        type: bunkerweb
    ```

    更新 CrowdSec hub 并安装 BunkerWeb 集合：

    ```shell
    sudo cscli hub update
    sudo cscli collections install bunkerity/bunkerweb
    ```

    现在，使用 `cscli` 工具将您的自定义 bouncer 添加到 CrowdSec API：

    ```shell
    sudo cscli bouncers add crowdsec-bunkerweb-bouncer/v1.6
    ```

    !!! warning "API 密钥"
        请保留 `cscli` 命令生成的密钥；稍后您将需要它。

    然后重启 CrowdSec 服务：

    ```shell
    sudo systemctl restart crowdsec
    ```

    **应用程序安全组件（*可选*）**

    如果您想使用 AppSec 组件，您必须为其创建一个位于 `/etc/crowdsec/acquis.d/appsec.yaml` 的另一个采集文件：

    ```yaml
    appsec_configs:
      - crowdsecurity/appsec-default
    labels:
        type: appsec
    listen_addr: 127.0.0.1:7422
    source: appsec
    ```

    您还需要安装 AppSec 组件的集合：

    ```shell
    sudo cscli collections install crowdsecurity/appsec-virtual-patching
    sudo cscli collections install crowdsecurity/appsec-generic-rules
    ```

    最后，重启 CrowdSec 服务：

    ```shell
    sudo systemctl restart crowdsec
    ```

    **设置**

    通过将以下设置添加到您的 BunkerWeb 配置文件来配置插件：

    ```env
    USE_CROWDSEC=yes
    CROWDSEC_API=http://127.0.0.1:8080
    CROWDSEC_API_KEY=<The key provided by cscli>
    # 如果您不想使用 AppSec 组件，请注释掉
    CROWDSEC_APPSEC_URL=http://127.0.0.1:7422
    ```

    最后，重新加载 BunkerWeb 服务：

    ```shell
    sudo systemctl reload bunkerweb
    ```

=== "All-in-one"

    BunkerWeb All-In-One (AIO) Docker 镜像完全集成了 CrowdSec。当使用内部 CrowdSec 代理时，您无需为 BunkerWeb 日志设置单独的 CrowdSec 实例或手动配置文件。

    请参阅[一体化 (AIO) 镜像集成文档](integrations.md#crowdsec-integration)。

### 第&nbsp;2&nbsp;步 – 配置 BunkerWeb 参数

应用以下环境变量（或通过调度器设置的值），让 BunkerWeb 实例能够与 CrowdSec 本地 API 通信。至少需要设置 `USE_CROWDSEC`、`CROWDSEC_API` 和 `CROWDSEC_API_KEY`，并使用通过 `cscli bouncers add` 生成的有效密钥。

连接设置为 `multisite`：无前缀的值适用于所有服务，带服务器名前缀的值仅覆盖该服务。`CROWDSEC_CACHE_SIZE` 和 `CROWDSEC_METADATA_CACHE_SIZE` 为 `global`，请勿添加服务器名前缀。

| 设置                        | 默认值                 | 上下文    | 多个 | 描述                                                                                                  |
| --------------------------- | ---------------------- | --------- | ---- | ----------------------------------------------------------------------------------------------------- |
| `USE_CROWDSEC`              | `no`                   | multisite | 否   | **启用 CrowdSec：** 设置为 `yes` 以启用 CrowdSec 拦截器。                                             |
| `CROWDSEC_API`              | `http://crowdsec:8080` | multisite    | 否   | **CrowdSec API URL：** CrowdSec 本地 API 服务的地址。                                                 |
| `CROWDSEC_API_KEY`          |                        | multisite    | 否   | **CrowdSec API 密钥：** 用于向 CrowdSec API 进行身份验证的 API 密钥，使用 `cscli bouncers add` 获取。 |
| `CROWDSEC_API_SSL_VERIFY`           |                        | multisite | 否   | **CrowdSec API SSL 验证：** 当 `CROWDSEC_API` 为 `https` URL 时，验证 CrowdSec 本地 API 的 TLS 证书（`yes` 或 `no`）。留空则遵循 `CROWDSEC_APPSEC_SSL_VERIFY`。管理请求（`CROWDSEC_MANAGEMENT_LOGIN`）始终验证该证书，除非此项设为 `no`。证书必须由 BunkerWeb 信任的 CA 签发。                                                                                     |
| `CROWDSEC_API_TLS_AUTH`             | `no`                   | multisite | 否   | **TLS 客户端认证：** 使用 TLS 客户端证书（双向 TLS）而非 API 密钥向本地 API 认证。需要 `https` 的 `CROWDSEC_API` 以及下面的证书和密钥。AppSec 仍使用 API 密钥。                                                                                                                          |
| `CROWDSEC_API_TLS_CERT_PRIORITY`    | `file`                 | multisite | 否   | **客户端证书优先级：** 客户端证书和密钥的来源：`file`（路径）或 `data`（base64/PEM）。                                                                                                                                                                                                   |
| `CROWDSEC_API_TLS_CERT`             |                        | multisite | 否   | **客户端证书路径：** 提供给本地 API 的 PEM 客户端证书（优先级 `file`，scheduler 可读，由其缓存并分发）。                                                                                                                                                                                 |
| `CROWDSEC_API_TLS_CERT_DATA`        |                        | multisite | 否   | **客户端证书数据：** base64 或明文 PEM 格式的客户端证书（优先级 `data`）。                                                                                                                                                                                                               |
| `CROWDSEC_API_TLS_KEY`              |                        | multisite | 否   | **客户端密钥路径：** 与证书匹配的 PEM 私钥（优先级 `file`，scheduler 可读）。密钥不得加密。                                                                                                                                                                                              |
| `CROWDSEC_API_TLS_KEY_DATA`         |                        | multisite | 否   | **客户端密钥数据：** base64 或明文 PEM 格式的客户端私钥（优先级 `data`）。                                                                                                                                                                                                               |
| `CROWDSEC_MODE`             | `live`                 | multisite    | 否   | **操作模式：** `live`（为每个请求查询 API）或 `stream`（定期缓存所有决策）。                          |
| `CROWDSEC_ENABLE_INTERNAL`  | `no`                   | multisite    | 否   | **内部流量：** 设置为 `yes` 以根据 CrowdSec 决策检查内部流量。                                        |
| `CROWDSEC_REQUEST_TIMEOUT`  | `1s`                   | multisite | 否   | **请求超时：** 在实时模式下向 CrowdSec 本地 API 发出 HTTP 请求的超时时间（以毫秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为毫秒。 |
| `CROWDSEC_STREAM_REQUEST_TIMEOUT`   | `15s`                  | multisite | 否   | **Stream 请求超时：** stream 模式下从本地 API 拉取决策的请求超时时间。支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为毫秒。                                                                                                                                                  |
| `CROWDSEC_EXCLUDE_LOCATION` |                        | multisite    | 否   | **排除的位置：** 从 CrowdSec 检查中排除的位置（URI）列表，以逗号分隔。                                |
| `CROWDSEC_SCENARIOS_CONTAINING`     |                        | multisite | 否   | **包含的场景：** 仅执行场景包含以下任一逗号分隔子串的决策（例如 `http-,wordpress`）。由本地 API 完成匹配。留空则执行所有决策。                                                                                                                                                           |
| `CROWDSEC_SCENARIOS_NOT_CONTAINING` |                        | multisite | 否   | **不包含的场景：** 忽略场景包含以下任一逗号分隔子串的决策（例如 `ssh-bf`）。留空则不忽略任何决策。                                                                                                                                                                                       |
| `CROWDSEC_CACHE_SIZE`          | `100m`                 | global    | 否   | **决策缓存大小：** 所有服务共享的内存；流模式需要两个快照。使用正整数兆字节（`m`/`M`），最小 `1m`。调整大小会清空缓存区；已知决策从磁盘恢复并执行至完成校准。未知 IP 查询 LAPI，故障时放行未知 IP。                                                                                      |
| `CROWDSEC_METADATA_CACHE_SIZE` | `24m`                  | global    | 否   | **元数据缓存大小：** 所有服务的可选报告元数据使用的独立共享内存。使用正整数兆字节（`m`/`M`），最小值为 `1m`；重载时调整大小会清空此内存区。                                                                                                                                              |
| `CROWDSEC_CACHE_EXPIRATION` | `1s`                   | multisite | 否   | **缓存过期时间：** 在实时模式下，IP 决策的缓存过期时间（以秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `CROWDSEC_UPDATE_FREQUENCY` | `10s`                  | multisite | 否   | **更新频率：** 在流模式下，从 CrowdSec API 拉取新的/过期的决策的频率（以秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `CROWDSEC_BAN_REFRESH` | `0`                    | multisite | 否   | **CrowdSec 封禁续期：** 将 CrowdSec 的拦截转为短期 BunkerWeb 封禁，并在 CrowdSec 决策持续期间续期。该值是再次询问 CrowdSec 之前封禁最长持续的时间。0 表示禁用。设置了 `CROWDSEC_EXCLUDE_LOCATION` 的服务不会获得 CrowdSec 封禁。支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `CROWDSEC_USAGE_METRICS`            | `yes`                  | multisite | 否   | **使用指标：** 每 15 分钟向 CrowdSec API 发送使用指标（已检查和已拦截的请求、活动决策、bouncer 版本和操作系统），使其显示在 `cscli metrics` 中。设为 `no` 则不发送任何内容。                                                                                                             |

!!! info "`CROWDSEC_EXCLUDE_LOCATION` 的匹配方式"
    每个以逗号分隔的条目都会排除该 URI **及其下的所有内容**：`/health` 会跳过 `/health` 和 `/health/live`，但不会跳过 `/healthcheck`——路径其余部分之前始终需要一个分隔符。排除是彻底的：被排除的请求既不会到达 Local API，也不会到达 AppSec 组件，因此不要排除仍希望被检查的路径。尤其不要排除 `/crowdsec-internal`：机器人检测从该路径提供其质询资源，排除它会静默地禁用质询。

#### 应用程序安全组件设置

| 设置                              | 默认值        | 上下文 | 多个 | 描述                                                                              |
| --------------------------------- | ------------- | ------ | ---- | --------------------------------------------------------------------------------- |
| `CROWDSEC_APPSEC_URL`             |               | multisite | 否   | **AppSec URL：** CrowdSec 应用程序安全组件的 URL。留空以禁用 AppSec。             |
| `CROWDSEC_APPSEC_FAILURE_ACTION`  | `passthrough` | multisite | 否   | **失败操作：** 当 AppSec 返回错误时要采取的操作。可以是 `passthrough` 或 `deny`。 |
| `CROWDSEC_APPSEC_CONNECT_TIMEOUT` | `100ms`       | multisite | 否   | **连接超时：** 连接到 AppSec 组件的超时时间（以毫秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为毫秒。 |
| `CROWDSEC_APPSEC_SEND_TIMEOUT`    | `100ms`       | multisite | 否   | **发送超时：** 向 AppSec 组件发送数据的超时时间（以毫秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为毫秒。 |
| `CROWDSEC_APPSEC_PROCESS_TIMEOUT` | `500ms`       | multisite | 否   | **处理超时：** 在 AppSec 组件中处理请求的超时时间（以毫秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为毫秒。 |
| `CROWDSEC_ALWAYS_SEND_TO_APPSEC`  | `no`          | multisite | 否   | **始终发送：** 设置为 `yes` 以始终将请求发送到 AppSec，即使存在 IP 级别的决策。   |
| `CROWDSEC_APPSEC_DROP_UNREADABLE_BODY` | `no`          | multisite | 否   | **丢弃无法读取的请求体：** 设置为 `yes` 时，拒绝请求体无法读取的请求（gRPC，或在 lua-nginx-module 0.10.26 上不带 `Content-Length` 的 HTTP/2+），而不是不带请求体发送给 AppSec。 |
| `CROWDSEC_APPSEC_SSL_VERIFY`      | `no`          | multisite | 否   | **SSL 验证：** 设置为 `yes` 以验证 AppSec 组件的 SSL 证书。                       |

!!! info "关于操作模式"
    - **实时模式**会为每个传入的请求查询 CrowdSec API，提供实时的保护，但会增加延迟。
    - **流模式**先下载初始快照，再轮询新增和删除的决策以更新本地缓存，从而减少延迟，但应用新决策会略有延迟。

#### 双向 TLS 与决策过滤

- **到本地 API 的 TLS：** `CROWDSEC_API_SSL_VERIFY` 会依据 BunkerWeb 信任的 CA 验证 `https` 的 `CROWDSEC_API` 的证书。默认留空，此时遵循 `CROWDSEC_APPSEC_SSL_VERIFY`（默认 `no`）。管理请求（`CROWDSEC_MANAGEMENT_LOGIN`）始终验证该证书，除非此项设为 `no`。设置为 `yes` 或 `no` 则仅对本地 API 生效；`no` 适用于使用自签名证书的本地 API。
- **客户端证书：** 设置 `CROWDSEC_API_TLS_AUTH=yes` 后，bouncer 向本地 API 出示客户端证书而不是 API 密钥。以 scheduler 可读的文件（`CROWDSEC_API_TLS_CERT`、`CROWDSEC_API_TLS_KEY`）或 base64/PEM 数据（`CROWDSEC_API_TLS_CERT_DATA`、`CROWDSEC_API_TLS_KEY_DATA`）提供证书及未加密的密钥；`CROWDSEC_API_TLS_CERT_PRIORITY` 选择使用哪一组。scheduler 会检查两者是否匹配，并为各实例缓存。若证书对缺失或无效，会记录错误，该服务对本地 API 的请求会像本地 API 不可达时一样失败，而 AppSec 仍会继续检查：绝不会回退到 API 密钥。修改任一 CrowdSec 设置会重新生成缓存副本。AppSec 组件仍使用 API 密钥。
- **场景过滤：** `CROWDSEC_SCENARIOS_CONTAINING` 和 `CROWDSEC_SCENARIOS_NOT_CONTAINING` 将 bouncer 拉取（stream 模式）或查询（live 模式）的决策限制为场景包含或不包含任一逗号分隔子串的决策。两者默认为空：执行所有决策。Local API 按密钥和地址只保留一个 stream 位置：共用密钥但过滤器不同的服务在每次同步时都会下载全部决策。请为每组过滤器分配独立的 `CROWDSEC_API_KEY`，以保持增量同步。

#### 按服务的端点

由于这些端点都是 `multisite` 的，同一实例上的不同服务可以使用不同的 CrowdSec 组件，或者只使用其中一部分。这两项功能是相互独立的：

- 当设置了 `CROWDSEC_API` 时，**决策查询**处于启用状态。将其设置为空字符串可让某个服务完全跳过 Local API。
- 当设置了 `CROWDSEC_APPSEC_URL` 时，**AppSec 检测**处于启用状态。将其设置为空字符串可让某个服务跳过深度请求检测。

如果某服务的 `USE_CROWDSEC` 为 `yes`，但两个 URL 都为空，则该服务不会做任何检查，并且实例会记录日志说明两个端点均未定义。

!!! warning "每个实例只有一个决策缓存"
    缓存的决策存放在整个实例共用的单一共享内存区域中，按其来源的 Local API 建立索引。指向同一个 `CROWDSEC_API` 的服务会复用彼此缓存的决策，这也是查询能保持低成本的原因。指向不同 Local API 的服务永远不会看到彼此的决策。该内存区域的大小是按实例设置的，因此拥有多个不同 Local API 且决策列表较大的集群会共用同一份预算。

!!! info "每个 Local API 各自的 bouncer 密钥"
    `CROWDSEC_API_KEY` 会像其他任何设置一样按服务解析。当各服务指向不同的 Local API 时，请为每个服务提供在其对应 CrowdSec 主机上通过 `cscli bouncers add` 注册的密钥，否则查询会因未通过身份验证而被拒绝。

### 机器人检测（CrowdSec 1.8+）

CrowdSec 1.8 为 AppSec 组件加入了机器人检测。AppSec 组件不再直接封禁可疑客户端，而是可以返回一个**质询**：一个自包含的页面，对浏览器进行指纹识别并要求其完成工作量证明，随后由 CrowdSec 端对结果评分。BunkerWeb 会原样提供该页面——状态码、响应头、Cookie 均与 CrowdSec 生成的完全一致，且仍位于原始 URI 上——并且绝不会把该请求转发给您的应用。未通过的客户端仍由 BunkerWeb 自己的封禁页面拒绝，因此封禁体验没有任何变化。

机器人检测**默认未启用**：只要引擎发出质询，bouncer 就会转发它；但只有在您安装该集合并加载其配置之后，引擎才会发出质询。

**在独立的 CrowdSec 引擎上启用**

```shell
cscli collections install crowdsecurity/appsec-bot-challenge
```

然后把它安装的配置与 `appsec-default` 一起加入 AppSec 采集文件：

```yaml
appsec_configs:
  - crowdsecurity/appsec-default
  - crowdsecurity/appsec-bot-*
labels:
  type: appsec
listen_addr: 0.0.0.0:7422
source: appsec
```

重启 CrowdSec，然后用 `cscli alerts list --kind bot-detection` 确认拒绝记录。

三个现成的捆绑包决定拒绝阈值：`crowdsecurity/appsec-bot-challenge` 在评分达到 75 时拒绝，`crowdsecurity/appsec-bot-challenge-strict` 为 45，`crowdsecurity/appsec-bot-challenge-permissive` 为 100。请只安装您需要的那个——它们是可选项，而不是叠加层。

**在 All-In-One 镜像上启用**

在容器上设置 `CROWDSEC_EXTRA_COLLECTIONS` 并重启；入口脚本会安装该集合，并替您把它的配置加入 AppSec 采集文件：

```shell
docker run -d --name bunkerweb-aio \
  -e USE_CROWDSEC=yes \
  -e CROWDSEC_APPSEC_URL=http://127.0.0.1:7422 \
  -e CROWDSEC_EXTRA_COLLECTIONS="crowdsecurity/appsec-bot-challenge" \
  bunkerity/bunkerweb-all-in-one:1.7.0-alpha
```

首次启用机器人检测时，入口脚本还会为挑战运行时生成稳定的 `master_secret`，并保存到 `/var/lib/bunkerweb`（与一体化镜像的其他持久状态使用同一卷）。否则 CrowdSec 每次重启都会生成新密钥，使所有未完成的挑战 Cookie 失效。请为 `/data` 挂载持久卷，让此密钥及实例身份在重建后保留。

!!! warning "被质询的客户端需要 JavaScript 和 Cookie"
    质询页面会运行脚本并把结果保存在 Cookie 中。任何两者皆无的正常客户端——API 调用方、监控探针、订阅源阅读器、大多数命令行工具——都无法完成质询，并会被反复质询。请**在 CrowdSec 一侧**排除或放行它们（该捆绑包自带针对搜索引擎、监控、订阅源、静态文件和 API 路径的排除配置），而不要使用 `CROWDSEC_EXCLUDE_LOCATION`——它会关闭该路径上的所有 CrowdSec 检查，而不仅仅是质询。

!!! warning "CrowdSec 主机需要可执行内存映射"
    质询由一个 WebAssembly 运行时在服务端进行混淆，而 CrowdSec 只以编译器模式运行它——没有解释器回退。因此**运行 CrowdSec 的主机**在 amd64 上需要 SSE4.1（arm64 无此要求），并且内核必须允许把可写映射转为可执行。在启用 W^X 加固的主机上，或在严格的 seccomp、SELinux 策略下，CrowdSec 会在启动时记录 `failed to create wasm runtime in compiler mode` 或 `the kernel likely denied an executable memory mapping`，机器人检测将保持关闭。这是对引擎所在主机的要求，而不是对访问者浏览器的要求。

!!! tip "保留质询页面的 Content-Security-Policy"
    CrowdSec 始终会为质询页面附加一个 Content-Security-Policy，页面运行时需要它。BunkerWeb 会保留它，因为 `Content-Security-Policy` 在 `KEEP_UPSTREAM_HEADERS` 的默认值中。有两个设置会绕过该列表并破坏质询：用 `CUSTOM_HEADER` 自行设置 `Content-Security-Policy`，以及把它列入 `REMOVE_HEADERS`。若使用其中任何一个，实例会在启动时记录一条指明该设置的警告。

**在「报告」页面读取 CrowdSec 的裁决**

每一次 CrowdSec 处置都会记录为一条报告，报告现在会说明裁决内容，而不再只写 `crowdsec`。**报告**页面会把它显示为一句话 —— *CrowdSec AppSec: bot-detection challenge*、*CrowdSec LAPI: request blocked (scenario: crowdsecurity/http-probing)* —— 报告详情则在下方保留原始字段：`source`（`appsec` 或 `lapi`）、`action`（`ban`、`captcha` 或 `challenge`）、`http_status`（处置所*声明*的状态码，未必就是实际下发的：LAPI 封禁不带该字段，而 AppSec 封禁声明 403，BunkerWeb 却以 `DENY_HTTP_STATUS` 应答），以及决策来自本地 API 时的 `scenario`、`origin` 和 `duration`。

已下发的质询返回的是 200 而不是拦截状态码，而报告过滤器保留的是 4xx、`detect` 和 stream 行 —— 只看状态码的话，该质询会被丢弃。现在过滤器改为按**原因**保留 CrowdSec 的处置，无论以什么状态结束，因此质询会被显示。在 `SECURITY_MODE=detect` 下不会下发任何内容，裁决会说明*本应*执行的处置，否则它是不可见的 —— bouncer 自身的告警行只在产生响应的分支上触发。

!!! info "只有新鲜决策才带场景"
    本地 API 的决策只在实时查询时携带场景。处置一旦进入缓存，缓存只保存处置本身，因此同一客户端的后续请求只会报告动作而没有场景。AppSec 裁决从不携带场景：它根本不来自某个决策。

### 验证码处置（由 BunkerWeb 的 antibot 渲染）

CrowdSec 的 `captcha` 决策意思是*证明你是人类*，而不是*走开*。BunkerWeb 用**自己的 antibot 挑战**来回应它，而不是 CrowdSec 的验证码页面：站点提供的所有挑战外观统一，无需管理第二套验证码密钥，而且 CrowdSec 不提供的方式 —— `javascript`、`cookie`、`mcaptcha`、`capjs` —— 也可用于 CrowdSec 决策。

| 参数                        | 默认值    | 上下文    | 多个 | 描述                                                                                            |
| --------------------------- | --------- | --------- | ---- | ------------------------------------------------------------------------------------------------- |
| `CROWDSEC_CAPTCHA_PROVIDER` | `captcha` | multisite | 否   | **验证码挑战：** 当 CrowdSec 要求验证码时显示哪种 antibot 挑战。设为 `no` 可忽略验证码决策。      |

它接受与 `USE_ANTIBOT` 相同的取值：`cookie`、`javascript`、`captcha`、`recaptcha`、`hcaptcha`、`turnstile`、`mcaptcha`、`capjs`。第三方方式从 antibot 自身的 `ANTIBOT_*` 设置中读取密钥，无需重复配置。

!!! warning "服务上必须启用 antibot"
    只有 `USE_ANTIBOT` 设为 `no` 以外的值（或存在 workflow 挑战规则）的服务才有挑战页面。在没有它的服务上，`captcha` 决策会被**封禁**而不是挑战，实例会记录一行同时点名这两个设置的日志。`USE_ANTIBOT: "cookie"` 是最省事的开启方式：普通访客一个来回即可通过，而被 CrowdSec 标记的客户端会看到 `CROWDSEC_CAPTCHA_PROVIDER` 指定的挑战。

!!! warning "升级后行为会改变"
    此前 BunkerWeb 只对 `ban` 决策作出反应，因此本地 API 的 `captcha` 决策从未被拉取，也毫无效果。现在它会被拉取、缓存并生效，渲染上述挑战。若要保留原有行为，请设置 `CROWDSEC_CAPTCHA_PROVIDER: "no"`：验证码决策将与以前完全一样被忽略。请注意，放宽后的过滤器是 `BOUNCING_ON_TYPE=all`，而不是 `ban`+`captcha` 的组合 —— bouncer 只接受一个值 —— 因此您的 CrowdSec 配置文件发出的**任何其他**类型的决策现在也会生效，并且由于 bouncer 无法识别，会按封禁处理。而且，**只有共享同一个 CrowdSec 本地 API 的每个服务都设置它**，退出选项才能完全恢复原有行为：决策缓存按本地 API 分区，而不是按服务分区（`cache_partition.lua`），因此保持默认值的同级服务会缓存该验证码决策，而选择退出的服务读回它并据此封禁。

!!! tip "`cookie` 在这里证明不了什么"
    `cookie` 方式会自行解开，不会向访客提出任何要求。作为 `USE_ANTIBOT` 的取值它便宜又合理，但作为 `CROWDSEC_CAPTCHA_PROVIDER`，它要付出两次重定向，并对一个意为*证明你是人类*的决策授予整个会话有效的通行证。请优先选择 `captcha`、`javascript` 或 `capjs`。

!!! info "CrowdSec 永远不会知道验证码已被解开"
    挑战是对 BunkerWeb 解开的，而不是对引擎，因此 `cscli metrics` 不会统计验证码，`CAPTCHA_EXPIRATION` 不适用，同一本地 API 上的其他 bouncer 仍会挑战同一客户端。保存答案的是访客的 BunkerWeb 会话：一旦解开，该浏览器在其会话有效期内不会再被挑战 —— 即使期间同一地址出现了**新的**验证码决策也是如此。任何没有该会话的客户端（另一个浏览器、另一台设备、清空过的 Cookie 存储）都会被正常挑战。

### 将裁决交给安全工作流

CrowdSec 的裁决可以由你自己的**安全工作流**来回应，而不是由 CrowdSec 自己的处置动作决定：带有*CrowdSec 裁决*条件的规则可以按你的方式对被标记的请求发起挑战、重定向或拦截。

| 设置                          | 默认值 | 上下文    | 多个 | 描述                                                                     |
| ----------------------------- | ------ | --------- | ---- | ------------------------------------------------------------------------ |
| `CROWDSEC_DEFER_TO_WORKFLOWS` | `no`   | multisite | 否   | **让安全工作流决定：** 把裁决交给附加到该服务的工作流，而不是在此处直接应用。 |

该条件读取两个事实：裁决的**来源**（`appsec` 或 `lapi`）以及 CrowdSec 要求的**处置**（`ban` 或 `captcha`；`challenge` 由 CrowdSec 在工作流运行之前自行响应，因此不提供该取值）。CrowdSec 未曾判断过的请求会让该条件处于未决状态，因此永远不会匹配；CrowdSec 判断过且没有异议的请求则使其为假。

!!! warning "默认不会放开任何东西"
    使用默认值 `no` 时，CrowdSec 仍像以前一样自行应用裁决。设为 `yes` 时，只要没有工作流规则匹配，裁决就会被原样应用；若该服务根本没有附加任何工作流，实例会记录一行同时指出这两个设置的日志。

!!! info "裁决等待期间仍有三种响应来自 BunkerWeb"
    CORS 预检（`204`）、`/robots.txt` 和 `/security.txt` 由 BunkerWeb 在工作流之前生成，因此被标记的客户端仍可能收到这三种响应。它们都不会到达你的应用，而所有会到达应用的请求都会先经过工作流阶梯。

### 示例配置

=== "基本配置"

    这是一个当 CrowdSec 在同一台主机上运行时的一个简单配置：

    ```yaml
    USE_CROWDSEC: "yes"
    CROWDSEC_API: "http://crowdsec:8080"
    CROWDSEC_API_KEY: "your-api-key-here"
    CROWDSEC_MODE: "live"
    ```

=== "带有 AppSec 的高级配置"

    一个更全面的配置，包括应用程序安全组件：

    ```yaml
    USE_CROWDSEC: "yes"
    CROWDSEC_API: "http://crowdsec:8080"
    CROWDSEC_API_KEY: "your-api-key-here"
    CROWDSEC_MODE: "stream"
    CROWDSEC_UPDATE_FREQUENCY: "30"
    CROWDSEC_EXCLUDE_LOCATION: "/health,/metrics"

    # AppSec 配置
    CROWDSEC_APPSEC_URL: "http://crowdsec:7422"
    CROWDSEC_APPSEC_FAILURE_ACTION: "deny"
    CROWDSEC_ALWAYS_SEND_TO_APPSEC: "yes"
    CROWDSEC_APPSEC_SSL_VERIFY: "yes"
    ```

=== "按服务配置"

    每个公开服务都启用 AppSec，只有部分服务启用决策查询，还有一个服务完全不检查。无前缀的值是整个集群共用的基线，每个服务只覆盖与基线不同的部分：

    ```yaml
    MULTISITE: "yes"
    SERVER_NAME: "app1.example.com app2.example.com intranet.example.com"

    # 每个服务的基线
    USE_CROWDSEC: "yes"
    CROWDSEC_APPSEC_URL: "http://crowdsec:7422"
    CROWDSEC_API: "" # 除非某服务自行要求，否则不进行决策查询
    CROWDSEC_API_KEY: ""

    # app1 在 AppSec 之外额外启用 Local API 决策查询
    app1.example.com_CROWDSEC_API: "http://crowdsec:8080"
    app1.example.com_CROWDSEC_API_KEY: "your-api-key-here"

    # app2 只保留 AppSec，沿用空的 CROWDSEC_API 基线

    # intranet 完全不检查
    intranet.example.com_USE_CROWDSEC: "no"
    ```

    某个服务也可以完全指向另一个 CrowdSec 主机，并使用它自己的 bouncer 密钥：

    ```yaml
    app2.example.com_CROWDSEC_API: "http://crowdsec-dmz:8080"
    app2.example.com_CROWDSEC_API_KEY: "dmz-bouncer-key"
    app2.example.com_CROWDSEC_APPSEC_URL: "http://crowdsec-dmz:7422"
    ```

### 第&nbsp;3&nbsp;步 – 验证集成

- 在调度器日志中查找 `CrowdSec configuration successfully generated` 和 `CrowdSec bouncer denied request` 条目，以确认插件处于活动状态。
- 在 CrowdSec 端监控 `cscli metrics show` 或 CrowdSec Console，确保 BunkerWeb 的决策按预期显示。
- 在 BunkerWeb UI 中打开 CrowdSec 插件页面查看集成状态。
