数据库插件通过启用配置数据、日志和其他基本信息的集中存储和管理，为 BunkerWeb 提供了强大的数据库集成。

这个核心组件支持多种数据库引擎，包括 SQLite、PostgreSQL、MySQL/MariaDB 和 Oracle，让您可以选择最适合您的环境和需求的数据库解决方案。

**工作原理：**

1.  BunkerWeb 使用 SQLAlchemy 格式提供的 URI 连接到您配置的数据库。
2.  关键配置数据、运行时信息和作业日志都安全地存储在数据库中。
3.  自动维护流程通过管理数据增长和清理多余记录来优化您的数据库。
4.  对于高可用性场景，您可以配置一个只读数据库 URI，它既可以作为故障转移，也可以作为分流读取操作的方法。
5.  数据库操作会根据您指定的日志级别进行记录，为数据库交互提供适当的可见性。

### 如何使用

请按照以下步骤配置和使用数据库功能：

1.  **选择一个数据库引擎：** 根据您的需求，从 SQLite（默认）、PostgreSQL、MySQL/MariaDB 或 Oracle 中选择。
2.  **配置数据库 URI：** 使用 SQLAlchemy 格式设置 `DATABASE_URI` 以连接到您的主数据库。
3.  **可选的只读数据库：** 对于高可用性设置，配置一个 `DATABASE_URI_READONLY` 作为后备或用于读取操作。

### 配置设置

| 设置                            | 默认值                                    | 上下文 | 多个 | 描述                                                                                       |
| ------------------------------- | ----------------------------------------- | ------ | ---- | ------------------------------------------------------------------------------------------ |
| `DATABASE_URI`                    | `sqlite:////var/lib/bunkerweb/db.sqlite3` | global | 否   | **数据库 URI：** SQLAlchemy 格式的主数据库连接字符串。                                                                                          |
| `DATABASE_URI_READONLY`           |                                           | global | 否   | **只读数据库 URI：** 用于只读操作或在主数据库宕机时作为故障转移的可选数据库。                                                                   |
| `DATABASE_LOG_LEVEL`              | `warning`                                 | global | 否   | **日志级别：** 数据库日志的详细程度。选项：`debug`、`info`、`warn`、`warning` 或 `error`。                                                      |
| `DATABASE_MAX_JOBS_RUNS`          | `10000`                                   | global | 否   | **最大作业运行次数：** 在自动清理之前，数据库中保留的作业执行记录的最大数量。                                                                   |
| `DATABASE_MAX_SESSION_AGE_DAYS` | `14d`                                     | global | 否   | **会话保留：** UI 用户会话在自动清理前允许存在的最大天数。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为天。 |
| `DATABASE_POOL_SIZE`              | `40`                                      | global | 否   | **连接池大小：** 数据库连接池中保持的连接数。                                                                                                   |
| `DATABASE_POOL_MAX_OVERFLOW`      | `20`                                      | global | 否   | **连接池最大溢出：** 超出连接池大小可创建的最大额外连接数。设为 `-1` 表示无限制。                                                               |
| `DATABASE_POOL_TIMEOUT`         | `5s`                                      | global | 否   | **连接池超时：** 从连接池获取连接前等待的最大秒数。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `DATABASE_POOL_RECYCLE`         | `30m`                                     | global | 否   | **连接池回收：** 连接自动回收的时间间隔（秒）。设为 `-1` 禁用。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `DATABASE_POOL_PRE_PING`          | `yes`                                     | global | 否   | **连接池预检测：** 每次从连接池取出连接时是否测试其活性。                                                                                       |
| `DATABASE_POOL_RESET_ON_RETURN`   |                                           | global | 否   | **归还时重置：** 连接归还连接池时的重置方式。留空为自动（MySQL/MariaDB 用 `none`，其他用 `rollback`）。选项：`rollback`、`commit`、`none`。       |
| `DATABASE_RETRY_TIMEOUT`        | `1m`                                      | global | 否   | **重试超时：** 启动时等待数据库可用的最大秒数。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `DATABASE_CONNECT_TIMEOUT` | `10s` | global | 否   | **连接超时：** 打开到 MySQL、MariaDB 或 PostgreSQL 服务器的连接时的最长等待时间。 必须大于 `0`：驱动程序不能没有该超时，`0` 会发出警告并回退到默认值。 `DATABASE_URI` 查询字符串中设置的超时优先。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `DATABASE_READ_TIMEOUT` | `5m` | global | 否   | **读取超时：** 等待 MySQL 或 MariaDB 服务器响应或接收数据的最长时间，超时后调用失败，避免对端消失导致永久阻塞。 PostgreSQL 改用 TCP keepalive。 `0` 表示禁用。 `DATABASE_URI` 查询字符串中设置的超时优先。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `DATABASE_REQUEST_RETRY_ATTEMPTS` | `2`                                       | global | 否   | **请求重试次数：** 操作中遇到瞬态数据库错误时的重试次数。                                                                                       |
| `DATABASE_REQUEST_RETRY_DELAY`  | `250ms`                                   | global | 否   | **请求重试延迟：** 瞬态数据库错误重试之间的延迟秒数。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |

!!! tip "数据库选择"
    - **SQLite**（默认）：由于其简单和基于文件的特性，非常适合单节点部署或测试环境。
    - **PostgreSQL**：由于其健壮性和并发支持，推荐用于具有多个 BunkerWeb 实例的生产环境。
    - **MySQL/MariaDB**：是 PostgreSQL 的一个很好的替代品，具有类似的生产级功能。
    - **Oracle**：适用于 Oracle 已经是标准数据库平台的企业环境。

!!! info "SQLAlchemy URI 格式"
    数据库 URI 遵循 SQLAlchemy 格式：

    -   SQLite: `sqlite:////path/to/database.sqlite3`
    -   PostgreSQL: `postgresql://username:password@hostname:port/database`
    -   MySQL/MariaDB: `mysql://username:password@hostname:port/database` 或 `mariadb://username:password@hostname:port/database`
    -   Oracle: `oracle://username:password@hostname:port/database`

!!! warning "数据库维护"
    该插件会自动运行每日维护作业：

    - **清理多余的作业运行记录：** 根据 `DATABASE_MAX_JOBS_RUNS` 限制清除超出的历史。
    - **清理过期的 UI 会话：** 删除超过 `DATABASE_MAX_SESSION_AGE_DAYS` 的 UI 用户会话。

    这些作业可以防止数据库无限增长，同时保留有价值的运行历史。

!!! info "Worker 与数据库中断"
    每个 Worker 进程在接收作业之前，都会以可写方式连接主数据库。当该数据库无法访问或拒绝写入时，正在启动的进程会持续重试，作业保留在队列中，直到数据库恢复响应。`DATABASE_RETRY_TIMEOUT` 不限制此等待时间，正在启动的进程也不会使用 `DATABASE_URI_READONLY`。中断开始时已连接的进程仍可能接收一个作业，该作业可能会被跳过，直到下一次计划运行。

    数据库用户必须具有创建和删除表的权限。没有这些权限时，正在启动的 Worker 进程会将数据库视为只读，不接收任何作业。授予权限后，Worker 无需重启即可处理排队的作业。
