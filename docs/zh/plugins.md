# 插件

BunkerWeb 附带一个插件系统，可以轻松添加新功能。安装插件后，您可以使用插件定义的其他设置来管理它。

## 官方插件

以下是我们维护的“官方”插件列表（更多信息请参阅 [bunkerweb-plugins](https://github.com/bunkerity/bunkerweb-plugins) 仓库）：

|名称|版本|描述|链接|
|:-:|:-:|:--|:-:|
| **Authentik** | 1.13 | 使用 Authentik 转发认证（auth_request）为您的 Web 服务提供单点登录（SSO）保护。 | [bunkerweb-plugins/authentik](https://github.com/bunkerity/bunkerweb-plugins/tree/main/authentik) |
| **ClamAV** | 1.13 | 使用 ClamAV 杀毒引擎自动扫描上传的文件，并在检测到文件为恶意时拒绝请求。 | [bunkerweb-plugins/clamav](https://github.com/bunkerity/bunkerweb-plugins/tree/main/clamav) |
| **Cloudflare** | 1.13 | 配置 Cloudflare 的可信 IP，管理 Origin CA 证书，并将 BunkerWeb 封禁同步到 Cloudflare IP 列表。 | [bunkerweb-plugins/cloudflare](https://github.com/bunkerity/bunkerweb-plugins/tree/main/cloudflare) |
| **Coraza** | 1.13 | 使用 Coraza WAF（ModSecurity 的替代品）检查请求。 | [bunkerweb-plugins/coraza](https://github.com/bunkerity/bunkerweb-plugins/tree/main/coraza) |
| **Discord** | 1.13 | 使用 Webhook 将安全通知发送到 Discord 频道。 | [bunkerweb-plugins/discord](https://github.com/bunkerity/bunkerweb-plugins/tree/main/discord) |
| **Matrix** | 1.13 | 使用 Matrix API 将安全通知发送到 Matrix 房间。 | [bunkerweb-plugins/matrix](https://github.com/bunkerity/bunkerweb-plugins/tree/main/matrix) |
| **open-appsec** | 1.13 | 通过边车代理使用 open-appsec 机器学习 WAF 检查请求，并拒绝其拦截的请求。 | [bunkerweb-plugins/openappsec](https://github.com/bunkerity/bunkerweb-plugins/tree/main/openappsec) |
| **SentinelOne** | 1.13 | 使用 SentinelOne API 检查上传文件的哈希值和客户端 IP，并根据哈希信誉或威胁情报指标拒绝请求。 | [bunkerweb-plugins/sentinelone](https://github.com/bunkerity/bunkerweb-plugins/tree/main/sentinelone) |
| **Slack** | 1.13 | 使用 Webhook 将安全通知发送到 Slack 频道。 | [bunkerweb-plugins/slack](https://github.com/bunkerity/bunkerweb-plugins/tree/main/slack) |
| **SysWarden** | 1.13 | 将 BunkerWeb 封禁同步到 SysWarden 以实现内核级 nftables 拦截，并导入 SysWarden 的黑名单和白名单。 | [bunkerweb-plugins/syswarden](https://github.com/bunkerity/bunkerweb-plugins/tree/main/syswarden) |
| **VirusTotal** | 1.13 | 使用 VirusTotal API 检查上传文件的哈希值和客户端 IP，并在超过已配置的信誉阈值时拒绝请求。 | [bunkerweb-plugins/virustotal](https://github.com/bunkerity/bunkerweb-plugins/tree/main/virustotal) |
| **WebHook** | 1.13 | 使用 Webhook 将安全通知发送到自定义 HTTP 端点。 | [bunkerweb-plugins/webhook](https://github.com/bunkerity/bunkerweb-plugins/tree/main/webhook) |

## Web UI 管理与社区目录

**插件**页面将安装与启用分开：

- 外部插件、UI 插件和 PRO 插件可以在不删除其已存储包的情况下启用或禁用。调度器会将已禁用的插件从实际生成的插件目录中省略，当您重新启用它们时再从数据库中恢复。
- 核心插件是 BunkerWeb 镜像的一部分，无法在安装层被禁用。当插件提供启用开关时，请使用该插件的全局设置。
- 插件可以在其文件夹根目录下提供 `icon.svg`、`icon.png`、`logo.svg` 或 `logo.png`。BunkerWeb 会按此顺序检测这些名称，并通过经过身份验证的图标端点提供最多 512 KiB 的内容。当不存在受支持的文件时，Web UI 会回退到内置图标。

社区目录列出了来自两个固定 GitHub 仓库的最新发布版本：[`bunkerity/bunkerweb-plugins`](https://github.com/bunkerity/bunkerweb-plugins) 和 [`bunkerity/bunkerweb-templates`](https://github.com/bunkerity/bunkerweb-templates)。这两个仓库本身就是目录。不存在单独的清单或发布者。BunkerWeb 会从发布归档中读取每个条目的 `plugin.json` 或 `template.json`，应用插件兼容性检查，并仅通过现有的上传路径安装所选条目。

某个发行版本若没有针对自身版本线的兼容性条目，或其列出的最新版本早于实际运行的 BunkerWeb 版本，仍然可以安装——这是新 BunkerWeb 版本发布后、插件仓库尚未发布匹配条目之前的常见情况。低于所有已列出版本的发行版本仍会被拒绝，当前运行的 BunkerWeb 版本本身无法解析时的安装尝试同样会被拒绝。

已从目录安装的插件一旦有更新版本上架，就会显示**更新**操作，以及**移除**操作。更新会用目录中的版本替换已安装的插件——即使是手动上传的插件——并丢弃新 `plugin.json` 不再声明的设置。以其他方式安装的插件（核心插件、PRO 插件，或共用同一 id 的手动外部上传）不受目录影响；请在其实际安装的位置进行更新或移除。模板在**模板**页面上的行为相同，提供**更新**操作，在应用前预览发生的变化——设置、步骤和配置文件。

将 Web UI 环境变量 `USE_PLUGIN_CATALOG` 设置为 `no`，可禁用目录请求、隐藏两个目录区块并拒绝目录安装。`off`、`false` 和 `0` 同样可以禁用它。此开关不会移除任何已安装的内容。超过 24 小时的缓存列表仍然可见，但在刷新成功之前无法安装任何内容。

!!! warning "目录信任模型"
    到 GitHub 的 HTTPS 连接以及精确的仓库白名单共同保护下载路径。在刷新时，BunkerWeb 会记录发布归档的 SHA-256 摘要；在安装时，它会重新获取已固定的标签，如果摘要发生变化则拒绝该条目。此检查证明已安装的字节与所列出的字节一致，但并不能证明其作者身份。对这两个 `bunkerity` 仓库的写入权限即为信任根，一个恶意的仓库发布者仍会被信任。Ed25519 签名被有意推迟。

## 如何使用插件

### 自动

如果您想快速安装外部插件，可以使用 `EXTERNAL_PLUGIN_URLS` 设置。它接受一个以空格分隔的 URL 列表，每个 URL 指向一个包含一个或多个插件的压缩（zip 格式）存档。

如果您想自动安装官方插件，可以使用以下值：`EXTERNAL_PLUGIN_URLS=https://github.com/bunkerity/bunkerweb-plugins/archive/refs/tags/v1.13.zip`

每个 URL 可以是 `https://`、`file:///`（指向调度器文件系统上已有的存档，用于气隙安装），或普通的 `http://`。普通 `http://` 已被弃用：它会记录一条警告，并将在 BunkerWeb 1.7.0 中被拒绝。下载大小限制为 50 MiB。要将某个 URL 固定到已知内容，请在其后附加存档的 SHA-256 摘要作为片段：

```
EXTERNAL_PLUGIN_URLS=https://github.com/bunkerity/bunkerweb-plugins/archive/refs/tags/v1.13.zip#sha256=<64 位十六进制数字>
```

该片段永远不会发送到服务器。如果下载的字节与摘要不匹配，则不会安装该 URL 中的任何内容，且任务会失败。请在您信任的副本上使用 `sha256sum` 计算摘要。

从 `EXTERNAL_PLUGIN_URLS` 中移除某个 URL 不会卸载其插件。请通过**插件**页面或使用 API 的 `DELETE /plugins/{id}` 来删除它们。

服务模板具有相同的机制，即 `EXTERNAL_TEMPLATE_URLS`。每个 URL 对应一个模板：一个 `bunkerweb-template/1` JSON 包（**模板**页面导出的格式），或一个包含 `<id>/template.json` 及其 `<id>/configs/` 文件夹的 `.zip` 或 `.tar.gz` 存档，这正是 [`bunkerity/bunkerweb-templates`](https://github.com/bunkerity/bunkerweb-templates) 仓库的目录结构。相较于插件，规则更为严格：

- 仅接受 `https://` 和 `file:///`，绝不接受普通 `http://`；
- 下载大小限制为 1 MiB，`#sha256=` 固定方式与插件相同；
- 引用了此 BunkerWeb 版本没有的设置的模板将被整体拒绝；
- 以这种方式安装的模板在 Web UI 中是只读的，该任务永远不会覆盖在 Web UI、通过 API 或由插件创建的模板；
- 移除某个 URL 会删除其对应的模板，除非某个服务或全局设置仍在使用它。在这种情况下，该模板会被保留，并记录一条警告，一旦没有任何内容使用它，就会将其删除；
- 如果某次运行中有 URL 下载失败，则该次运行不会删除任何模板。

### 手动

第一步是通过将其文件放置在相应的 `plugins` 数据文件夹中来安装插件。该过程取决于您的集成：

!!! warning "请在调度器启动前安装手动插件"
    在调度器运行期间复制到 `/data/plugins`（Linux 上为 `/etc/bunkerweb/plugins`）的插件目录会被保留，但要等调度器下次启动时才会安装：该文件夹在启动时扫描。若要立即使用插件，请通过 Web UI 或 API 安装。在 Linux 和 all-in-one 镜像中，请勿在调度器运行期间手动修改已安装插件的文件夹：已存储的插件可能会替换它。只有当 Worker 执行替换时，才会将副本移动到 `/var/lib/bunkerweb/replaced-plugins`；由调度器执行替换时则不会，例如在安装或更新另一个插件之后。

!!! info "无效的手动插件会被跳过，而不是被删除"
    如果手动插件的 `plugin.json` 无法读取或未通过校验，该插件不会被安装：调度器会记录原因，保持磁盘上的文件不变并继续运行。如果某个插件声明的设置键或设置 `id` 已被核心插件或已注册的插件使用，也会以同样的方式被拒绝，消息中会指出这两个插件；已注册的插件始终保留其设置。请修复所报告的问题：调度器下次检查插件文件夹时会重新检查该插件。

=== "Docker"

    当使用 [Docker 集成](integrations.md#docker)时，插件必须放置在调度器容器中挂载在 `/data/plugins` 的卷中。

    首先要做的是创建 plugins 文件夹：

    ```shell
    mkdir -p ./bw-data/plugins
    ```

    然后，您可以将您选择的插件放入该文件夹中：

    ```shell
    git clone https://github.com/bunkerity/bunkerweb-plugins && \
    cp -rp ./bunkerweb-plugins/* ./bw-data/plugins
    ```

    ??? warning "为持久化数据使用本地文件夹"
        调度器在容器内以**UID 101 和 GID 101 的非特权用户**身份运行。这背后的原因是安全性：万一漏洞被利用，攻击者将不会拥有完全的 root (UID/GID 0) 权限。
        但有一个缺点：如果您为持久化数据使用**本地文件夹**，您将需要**设置正确的权限**，以便非特权用户可以向其中写入数据。类似这样的操作应该可以解决问题：

        ```shell
        mkdir bw-data && \
        chown root:101 bw-data && \
        chmod 770 bw-data
        ```

        或者，如果文件夹已经存在：

        ```shell
        chown -R root:101 bw-data && \
        chmod -R 770 bw-data
        ```

        如果您正在使用[无根模式的 Docker](https://docs.docker.com/engine/security/rootless) 或 [podman](https://podman.io/)，容器中的 UID 和 GID 将映射到主机上不同的 UID 和 GID。您首先需要检查您的初始 subuid 和 subgid：

        ```shell
        grep ^$(whoami): /etc/subuid && \
        grep ^$(whoami): /etc/subgid
        ```

        例如，如果您的值为 **100000**，则映射的 UID/GID 将为 **100100** (100000 + 100)：

        ```shell
        mkdir bw-data && \
        sudo chgrp 100100 bw-data && \
        chmod 770 bw-data
        ```

        或者如果文件夹已经存在：

        ```shell
        sudo chgrp -R 100100 bw-data && \
        chmod -R 770 bw-data
        ```

    然后，您可以在启动 Docker 堆栈时挂载该卷：

    ```yaml
    services:
    ...
      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        volumes:
          - ./bw-data:/data
    ...
    ```

=== "Docker autoconf"

    当使用 [Docker autoconf 集成](integrations.md#docker-autoconf)时，插件必须放置在调度器容器中挂载在 `/data/plugins` 的卷中。


    首先要做的是创建 plugins 文件夹：

    ```shell
    mkdir -p ./bw-data/plugins
    ```

    然后，您可以将您选择的插件放入该文件夹中：

    ```shell
    git clone https://github.com/bunkerity/bunkerweb-plugins && \
    cp -rp ./bunkerweb-plugins/* ./bw-data/plugins
    ```

    因为调度器以 UID 和 GID 101 的非特权用户运行，您需要编辑权限：

    ```shell
    chown -R 101:101 ./bw-data
    ```

    然后您可以在启动 Docker 堆栈时挂载该卷：

    ```yaml
    services:
    ...
      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        volumes:
          - ./bw-data:/data
    ...
    ```

=== "Swarm"

    当使用 [Swarm 集成](integrations.md#swarm)时，插件必须放置在调度器容器中挂载在 `/data/plugins` 的卷中。

    !!! info "Swarm 卷"
        本文档不涉及配置一个当调度器服务在不同节点上运行时将持久化的 Swarm 卷。我们将假设您在所有节点上都有一个挂载在 `/shared` 的共享文件夹。

    首先要做的是创建 plugins 文件夹：

    ```shell
    mkdir -p /shared/bw-plugins
    ```

    然后，您可以将您选择的插件放入该文件夹中：

    ```shell
    git clone https://github.com/bunkerity/bunkerweb-plugins && \
    cp -rp ./bunkerweb-plugins/* /shared/bw-plugins
    ```

    因为调度器以 UID 和 GID 101 的非特权用户运行，您需要编辑权限：

    ```shell
    chown -R 101:101 /shared/bw-plugins
    ```

    然后您可以在启动 Swarm 堆栈时挂载该卷：

    ```yaml
    services:
    ...
      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        volumes:
          - /shared/bw-plugins:/data/plugins
    ...
    ```

=== "Kubernetes"

    当使用 [Kubernetes 集成](integrations.md#kubernetes)时，插件必须放置在调度器容器中挂载在 `/data/plugins` 的卷中。

    首先要做的是声明一个将包含我们插件数据的 [PersistentVolumeClaim](https://kubernetes.io/docs/concepts/storage/persistent-volumes/)：

    ```yaml
    apiVersion: v1
    kind: PersistentVolumeClaim
    metadata:
      name: pvc-bunkerweb-plugins
    spec:
      accessModes:
        - ReadWriteOnce
    resources:
      requests:
        storage: 5Gi
    ```

    您现在可以添加卷挂载和一个 init 容器来自动配置该卷：

    ```yaml
    apiVersion: apps/v1
    kind: Deployment
    metadata:
      name: bunkerweb-scheduler
    spec:
      replicas: 1
      strategy:
        type: Recreate
      selector:
        matchLabels:
          app: bunkerweb-scheduler
      template:
        metadata:
          labels:
            app: bunkerweb-scheduler
        spec:
          serviceAccountName: sa-bunkerweb
          containers:
            - name: bunkerweb-scheduler
              image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
              imagePullPolicy: Always
              env:
                - name: KUBERNETES_MODE
                  value: "yes"
                - name: "DATABASE_URI"
                  value: "mariadb+pymysql://bunkerweb:changeme@svc-bunkerweb-db:3306/db"
                - name: API_URL
                  value: "http://svc-bunkerweb-api.default.svc.cluster.local:8888"
                - name: API_TOKEN
                  # 请替换为您自己的密钥，API、worker 和所有客户端使用同一个
                  value: "changeme"
                - name: CELERY_BROKER_URL
                  value: "redis://svc-bunkerweb-jobs-broker.default.svc.cluster.local:6379/0"
              volumeMounts:
                - mountPath: "/data/plugins"
                  name: vol-plugins
          initContainers:
            - name: bunkerweb-scheduler-init
              image: alpine/git
              command: ["/bin/sh", "-c"]
              args: ["git clone https://github.com/bunkerity/bunkerweb-plugins /data/plugins && chown -R 101:101 /data/plugins"]
              volumeMounts:
                - mountPath: "/data/plugins"
                  name: vol-plugins
          volumes:
            - name: vol-plugins
              persistentVolumeClaim:
                claimName: pvc-bunkerweb-plugins
    ```

=== "Linux"

    当使用 [Linux 集成](integrations.md#linux)时，插件必须写入 `/etc/bunkerweb/plugins` 文件夹：

    ```shell
    git clone https://github.com/bunkerity/bunkerweb-plugins && \
    cp -rp ./bunkerweb-plugins/* /etc/bunkerweb/plugins && \
    chown -R nginx:nginx /etc/bunkerweb/plugins
    ```

## 编写插件

### 结构 {#structure}

!!! tip "现有插件"

    如果文档不够，您可以查看[官方插件](https://github.com/bunkerity/bunkerweb-plugins)和[核心插件](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/src/common/core)的现有源代码（已包含在 BunkerWeb 中，但从技术上讲它们是插件）。

插件结构如下所示：
```
plugin /
    confs / conf_type / conf_name.conf
    ui / actions.py
         hooks.py
         template.html
         blueprints / <blueprint_file(s)>
              templates / <blueprint_template(s)>
    jobs / my-job.py
    bwcli / my-command.py
    templates / my-template.json
          my-template / configs / conf_type / conf_name.conf
    plugin.lua
    plugin.json
```

- **conf_name.conf**：添加[自定义 NGINX 配置](advanced.md#custom-configurations)（作为 Jinja2 模板）。

- **actions.py**：在 Flask 服务器上执行的脚本。此脚本在 Flask 上下文中运行，使您可以访问 `jinja2` 和 `requests` 等库和实用程序。

- **hooks.py**：包含 flask 钩子的自定义 Python 文件，将在加载插件时执行。

- **template.html**：通过 UI 访问的自定义插件页面。

- **blueprints 文件夹（在 ui 内）**：
  此文件夹用于覆盖现有的 Flask 蓝图或创建新的蓝图。在内部，您可以包含蓝图文件和一个可选的 **templates** 子文件夹，用于蓝图特定的模板。

- **jobs py 文件**：由调度器作为作业执行的自定义 Python 文件。

- **bwcli 文件夹**：通过自定义命令扩展 `bwcli` CLI 的 Python（或可执行）文件。

- **my-template.json**：添加[自定义模板](concepts.md#templates)以覆盖设置的默认值并轻松应用自定义配置。

- **plugin.lua**：使用 [NGINX LUA 模块](https://github.com/openresty/lua-nginx-module)在 NGINX 上执行的代码。

- **plugin.json**：您的插件的元数据、设置和作业定义。

### 开始

第一步是创建一个将包含插件的文件夹：

```shell
mkdir myplugin && \
cd myplugin
```

### 元数据

一个名为 **plugin.json** 的文件，写在插件文件夹的根目录下，必须包含有关插件的元数据。这是一个示例：

```json
{
  "id": "myplugin",
  "name": "My Plugin",
  "description": "Just an example plugin.",
  "version": "1.0",
  "stream": "partial",
  "settings": {
    "DUMMY_SETTING": {
      "context": "multisite",
      "default": "1234",
      "help": "Here is the help of the setting.",
      "id": "dummy-id",
      "label": "Dummy setting",
      "regex": "^.*$",
      "type": "text"
    }
  },
  "jobs": [
    {
      "name": "my-job",
      "file": "my-job.py",
      "every": "hour"
    }
  ]
}
```

以下是字段的详细信息：

|     字段      | 强制  |  类型  | 描述                                                                        |
| :-----------: | :---: | :----: | :-------------------------------------------------------------------------- |
|     `id`      |  是   | 字符串 | 插件的内部 ID：必须在其他插件（包括“核心”插件）中唯一，并且只包含小写字符。 |
|    `name`     |  是   | 字符串 | 您的插件的名称。                                                            |
| `description` |  是   | 字符串 | 您的插件的描述。                                                            |
|   `version`   |  是   | 字符串 | 您的插件的版本。                                                            |
|   `stream`    |  是   | 字符串 | 关于流支持的信息：`no`、`yes` 或 `partial`。                                |
|  `settings`   |  是   |  字典  | 您的插件的设置列表。                                                        |
|    `jobs`     |  否   |  列表  | 您的插件的作业列表。                                                        |
|    `bwcli`    |  否   |  字典  | 将 CLI 命令名称映射到存储在插件的 `bwcli` 目录中的文件，以公开 CLI 插件。     |
| `extensions`  |  否   |  字典  | 可选的控制平面扩展：API 路由、数据库表、配置编译器和声明。参见[扩展](#extensions)。 |

### 执行顺序

插件可以声明自己想在某个阶段中所处的位置。该键是可选的；以下内容只是提示，而非保证。

```json
{
  "id": "myplugin",
  "order": {
    "ssl_certificate": { "after": ["certificates"] },
    "access": { "before": ["antibot"] }
  }
}
```

- 阶段名称包括 `init`、`init_worker`、`set`、`rewrite`、`access`、`content`、`ssl_client_hello`、`ssl_client_hello_default`、`ssl_certificate`、`ssl_certificate_default`、`header`、`log`、`preread`、`log_stream`、`log_default`、`timer` 和 `init_workers`。`headers` 被接受为 `header` 的别名，与 `order.json` 中一致。
- `before` / `after` 是插件 ID 列表。不可用的插件，或未实现该阶段的插件，会被忽略并在 BunkerWeb 错误日志中记录一条警告。每个插件、每个阶段最多按名称列出五个这样的 ID；其余的会被汇总为一行 `… more unknown order id(s) for phase <phase>`，因此过长的列表不会刷屏日志。
- 相互矛盾的声明（形成循环）会被丢弃并记录警告：循环中各插件的声明会被跳过，顺序会在保留其余所有插件约束的情况下重新计算；只有当这次重试也失败时，才会保留默认顺序。格式错误的 `order` 块同样会被警告并丢弃；插件仍会正常加载。该检查是全有或全无的，配置生成器和运行时的行为完全一致：只要有一个条目无效——值不是字符串、ID 不匹配 `[A-Za-z0-9_.-]{1,64}` 或 `"*"`、阶段名称未知、`before`/`after` 旁出现未知键、`before`/`after` 不是列表——就会丢弃**整个 `order` 键**，包括其中格式正确的阶段。修复被报告的条目后，声明的其余部分就会恢复生效。空的 `before`/`after` 列表、空的阶段对象和空的 `order` 均被接受，表示"无约束"。
- `before` / `after` 可以包含通配符 `"*"`，表示实现该阶段且未相对于自身受约束的所有其他插件。`"before": ["*"]` 会将插件排在所有未自我固定位置的插件之前，`"after": ["*"]` 则将其排在最后。共享同一通配符的插件保持其默认列表顺序；显式的插件 ID 优先于另一个插件的通配符。

初始化完成后，计算出的 `plugins_order` 会被锁定：请在清单中声明 `order`，而不要尝试从插件代码中修改它。

**阶段内的优先级**，从高到低：

1. 操作员设置的 `PLUGINS_ORDER_<PHASE>`（全局或按服务）；
2. 声明的 `order` 约束，通过稳定排序解析；
3. PRO 插件按字母顺序，然后外部插件按字母顺序，然后核心插件按 `order.json` 顺序，最后是其余核心插件按字母顺序。

每个设置都有以下字段（键是在配置中使用的设置的 ID）：

|    字段    | 强制  |  类型  | 描述                                                  |
| :--------: | :---: | :----: | :---------------------------------------------------- |
| `context`  |  是   | 字符串 | 设置的上下文：`multisite` 或 `global`。               |
| `default`  |  是   | 字符串 | 设置的默认值。                                        |
|   `help`   |  是   | 字符串 | 关于插件的帮助文本（在 Web UI 中显示）。              |
|    `id`    |  是   | 字符串 | Web UI 用于 HTML 元素的内部 ID。                      |
|  `label`   |  是   | 字符串 | Web UI 显示的标签。                                   |
|  `regex`   |  是   | 字符串 | 用于验证用户提供的值的正则表达式。                    |
|   `type`   |  是   | 字符串 | 字段的类型：`text`、`check`、`select` 或 `password`。 |
| `multiple` |  否   | 字符串 | 用于将多个带有数字后缀的设置分组的唯一 ID。           |
|  `select`  |  否   |  列表  | 当 `type` 为 `select` 时，可能的字符串值列表。        |

每个作业都有以下字段：

|  字段   | 强制  |  类型  | 描述                                                                                              |
| :-----: | :---: | :----: | :------------------------------------------------------------------------------------------------ |
| `name`  |  是   | 字符串 | 作业的名称。                                                                                      |
| `file`  |  是   | 字符串 | 作业文件夹内的文件名。                                                                            |
| `every` |  是   | 字符串 | 作业调度频率：`minute`、`hour`、`day`、`week` 或 `once`（无频率，仅在（重新）生成配置之前一次）。 |
| `reload` | 否 | bool | 该任务的变更是否应触发 BunkerWeb 实例的重载。默认为 `false`。 |
| `async` | 否 | bool | 该任务是否路由到 `heavy` worker 队列。默认情况下运行独立的 default/heavy 进程；参见[Worker 队列隔离](concepts.md#worker-queue-isolation)。默认为 `false`。 |
| `regenerate` | 否 | bool | 该任务的变更是否需要**重新渲染** NGINX 配置，而不仅仅是下发。默认为 `false`。 |

核心 heavy 任务包括 `backup-data`、`bunkernet-register`、`bunkernet-data`、`push-configs`、`certbot-new`、`certbot-renew`、`download-plugins`、`download-crs-plugins` 和 `download-pro-plugins`；路由依据清单的 `async` 标志，而不是任务名称。

!!! info "被拒绝的清单在任何地方都会被拒绝"

    未通过以下任一限制的 `plugin.json` 会同时被配置生成器（Python）和 NGINX 运行时（Lua）拒绝：
    它会从生成的配置中移除，永远不会被加载、排序或执行。拒绝会被记录为一条 `ERROR`，其中会
    指明插件 ID、文件、失败的字段和对应的限制。

    长度限制按 **UTF-8 字节**计算，而不是字符数。`id`、`version` 和设置的 `id` 只允许 ASCII
    字符，因此这些字段的字节数和字符数始终一致。

    | 字段 | 限制 |
    | :---: | :--- |
    | `id` | 仅限 ASCII 字母、数字、`.`、`_`、`-`，1-64 字节 |
    | `name` | 最多 128 字节 |
    | `description` | 最多 256 字节 |
    | `version` | 必须匹配 `\d+\.\d+(\.\d+)?`（仅限 ASCII 数字） |
    | `stream` | `yes`、`no`、`partial` 之一 |
    | 设置 `id` | 仅限 ASCII 大写字母、数字、`_`，1-256 字节 |
    | 设置 `context` | `global`、`multisite` 之一 |
    | 设置 `default` | 最多 4096 字节 |
    | 设置 `help` | 最多 512 字节 |
    | 设置 `label` | 最多 256 字节 |
    | 设置 `regex` | 最多 1024 字节 |
    | 设置 `type` | `password`、`text`、`number`、`file`、`check`、`select`、`multiselect`、`multivalue`、`size`、`duration` 之一 |

    `extensions` 仅在 Python 端校验：NGINX 运行时从不读取它。作业字段（`jobs[]`）同样仅限
    Python 端，因为是 Worker 负责调度它们。

### 扩展 {#extensions}

可选的 `extensions` 对象让插件不仅能扩展 NGINX 运行时，还能扩展控制平面。它包含下列键；任何其他键都会被忽略。若清单的 `extensions` 不包含 `api`、`db`、`config`、`activation` 或 `certificate_source` 中的任何一个，该清单会被拒绝。

```json
{
  "id": "myplugin",
  "extensions": {
    "api": { "module": "api/router.py", "prefix": "/myplugin" },
    "db": { "models": "db/models.py", "methods": "db/methods.py", "table_prefix": "bw_myplugin_" },
    "activation": { "USE_MYPLUGIN": "no" }
  }
}
```

| 键 | 是否加载插件代码 | 用途 |
| --- | :---: | --- |
| `api` | 是 | 向 [API](api.md) 添加路由，挂载在 `/<插件 id>` 下。 |
| `db` | 是 | 向中央数据库添加表，并可选地添加查询方法。 |
| `config` | 是 | 在每次生成配置时，将存储的文档编译为设置和一个数据文件。 |
| `activation` | 否 | 告诉 Web UI 哪些设置会为某个服务启用该插件。 |
| `certificate_source` | 否 | 将该插件注册为证书清单中证书的所有者。 |
| `downgrade` | 否 | 声明该插件支持的 BunkerWeb 版本，用于降级检查。 |

模块路径（`module`、`models`、`methods`）必须是插件文件夹内的 `.py` 文件，以不含 `..` 的相对路径表示。

!!! warning "扩展代码运行在控制平面内部"
    `api`、`db` 和 `config` 会在 API、调度器和 worker 内部运行该插件的 Python 代码。核心插件和 PRO 插件是受信任的。除非在这些组件上设置了 `PLUGIN_API_EXTENSIONS_ALLOW_EXTERNAL=yes`，否则外部插件的 `api`、`db` 和 `config` 扩展会被跳过，并记录一条指明该插件的警告。即便如此，PRO 插件和外部插件也只有在其磁盘上的文件与插件安装时保存的校验和匹配时才会被加载；校验和不匹配或缺少记录会在导入其任何代码之前拒绝该扩展。`activation`、`certificate_source` 和 `downgrade` 不加载任何代码，且会为每个插件读取。

#### `api`

`module` 指定的文件必须暴露 `router = APIRouter(...)`（FastAPI）。API 会在启动时发现它，并将其挂载到 `/<插件 id>`；`prefix` 是可选的，若提供，必须等于 `/<插件 id>`。认证守卫和速率限制器会在路由器挂载时注入，因此该插件的每个路由都需要有效令牌，并计入速率限制，而插件无需声明二者中的任何一个。若插件的前缀与某个已存在的路由（如 `/instances` 这样的核心路由，或另一个插件）冲突，则该插件不会被挂载，API 会记录 `Refusing to mount plugin <id>: prefix /<id> collides with an existing router`。导入失败的插件会被记录并跳过；API 的其余部分继续运行。

核心插件 `bunkernet`、`customcert`、`letsencrypt`、`selfsigned` 和 `workflows` 使用了这一机制，这就是为什么它们的路由会出现在[能力映射表](api.md#api-surface-capability-map)中各自的前缀下。

#### `db`

`models` 指定一个在共享 `Base` 上声明 SQLAlchemy 表的模块；`methods` 可选地指定一个包含数据库 mixin 的模块。表名必须以前缀 `bw_<插件 id>_` 命名，其中 id 中的 `-` 和 `.` 会被替换为 `_`。该前缀由 id 计算得出：`table_prefix` 是可选的，若提供，必须与之相等，注册了超出该前缀的表的模块会被拒绝。两个 id 归约为相同前缀的插件（`a-b` 和 `a_b`）都会被拒绝。

#### `config`

`module` 必须暴露 `compile_config(db, config, logger)`，该函数在每次生成配置时调用一次，并返回 `{"variables": {...}, "data": {...}}`。`variables` 会被合并到模板所看到的设置中。每个值必须是字符串，每个名称必须以插件 id 的大写形式（其中 `-` 和 `.` 替换为 `_`）加上 `_` 开头；与现有设置同名的名称必须是插件自身声明的设置。`data`（若存在）会以 JSON 形式写入 `/var/cache/bunkerweb/<插件 id>/config.json`，并随其余作业缓存一起下发到各实例。每个编译器都会在写入任何内容之前运行，任何错误都会中止整个生成过程：实例会继续提供其上一次有效的配置。

#### `activation`

可以是 `"always"`（表示该插件始终生效且没有开关），也可以是插件自身设置到其未激活值的映射，例如 `{"USE_LIMIT_REQ": "no", "USE_LIMIT_CONN": "no"}`。只要列出的任一设置的值与其未激活值不同，该插件就被视为在某个服务上处于激活状态；Web UI 用它来按服务显示和切换插件。若映射中指定了插件未声明的设置，则整个映射会被忽略，此时 UI 会回退去查找 `USE_<插件 ID>` 设置。

#### `certificate_source`

`{"label": "Let's Encrypt", "renews": true}` 声明该插件可以在集中式证书清单中拥有证书。`label` 是为该来源显示的名称（默认为插件名称），`renews` 表示该来源是否自行续期其证书（默认 `false`）。已声明的来源会被添加到内置的 `letsencrypt`、`customcert` 和 `selfsigned` 之中；它们共同构成 `GET /certificates/sources` 返回的列表，证书只能使用该列表中的来源来创建、刷新或过滤。该列表会在每次调用时重新读取，因此新安装的来源无需重启任何内容即可被接受。该声明本身不会授予任何访问权限：插件仍需通过自己受保护的 API 路由或作业来写入证书。

#### `downgrade`

`{"min_version": "1.7.0", "max_version": "1.7.9"}` 声明了非核心插件（PRO、外部或通过 UI 安装的插件）所支持的 BunkerWeb 版本；两个边界都是可选的。`backup` 插件的降级检查会用到它：若某个插件的版本范围不包含目标版本，或某个非核心插件完全没有 `downgrade` 块，则会将降级限制为仅可恢复备份。核心插件不需要它。由于单独一个 `downgrade` 块不满足上面的规则，请将它与至少一个其他键一起声明。

插件翻译不是 `extensions` 的键：参见[插件翻译](#plugin-translations)。

### CLI 命令

插件可以使用在 `bwcli plugin <plugin_id> ...` 下运行的自定义命令扩展 `bwcli` 工具：

1. 在您的插件中添加一个 `bwcli` 目录，并为每个命令放置一个文件（例如 `bwcli/list.py`）。CLI 在执行文件之前将插件路径添加到 `sys.path`。
2. 在 `plugin.json` 的可选 `bwcli` 部分中声明命令，将每个命令名称映射到其可执行文件名。

```json
{
  "bwcli": {
    "list": "list.py",
    "save": "save.py"
  }
}
```

一旦安装了插件，调度程序就会自动公开声明的命令。核心插件（例如 `src/common/core/backup` 中的 `backup`）也遵循相同的模式。

### 配置

您可以通过添加一个名为 **confs** 的文件夹来添加自定义 NGINX 配置，其内容类似于[自定义配置](advanced.md#custom-configurations)。**confs** 内的每个子文件夹将包含 [jinja2](https://jinja.palletsprojects.com) 模板，这些模板将在相应的上下文（`http`、`server-http`、`default-server-http`、`stream`、`server-stream`、`modsec`、`modsec-crs`、`crs-plugins-before` 和 `crs-plugins-after`）下生成和加载。

这是一个名为 **example.conf** 的 **confs/server-http** 文件夹内的配置模板文件示例：

```nginx
location /setting {
  default_type 'text/plain';
    content_by_lua_block {
        ngx.say('{{ DUMMY_SETTING }}')
    }
}
```

`{{ DUMMY_SETTING }}` 将被插件用户选择的 `DUMMY_SETTING` 的值替换。

### 模板

有关更多信息，请查看[模板文档](concepts.md#templates)。

### LUA

#### 主脚本

在底层，BunkerWeb 使用 [NGINX LUA 模块](https://github.com/openresty/lua-nginx-module)在 NGINX 内部执行代码。需要执行代码的插件必须在插件文件夹的根目录下提供一个 lua 文件，使用 **plugin.json** 的 `id` 值作为其名称。这是一个名为 **myplugin.lua** 的示例：

```lua
local class     = require "middleclass"
local plugin    = require "bunkerweb.plugin"
local utils     = require "bunkerweb.utils"


local myplugin = class("myplugin", plugin)


function myplugin:initialize(ctx)
    plugin.initialize(self, "myplugin", ctx)
    self.dummy = "dummy"
end

function myplugin:init()
    self.logger:log(ngx.NOTICE, "init called")
    return self:ret(true, "success")
end

function myplugin:set()
    self.logger:log(ngx.NOTICE, "set called")
    return self:ret(true, "success")
end

function myplugin:access()
    self.logger:log(ngx.NOTICE, "access called")
    return self:ret(true, "success")
end

function myplugin:log()
    self.logger:log(ngx.NOTICE, "log called")
    return self:ret(true, "success")
end

function myplugin:log_default()
    self.logger:log(ngx.NOTICE, "log_default called")
    return self:ret(true, "success")
end

function myplugin:preread()
    self.logger:log(ngx.NOTICE, "preread called")
    return self:ret(true, "success")
end

function myplugin:log_stream()
    self.logger:log(ngx.NOTICE, "log_stream called")
    return self:ret(true, "success")
end

return myplugin
```

声明的函数会在特定的上下文中自动调用。以下是每个函数的详细信息：

|     函数      |                                           上下文                                            | 描述                                                                                 | 返回值                                                                                                                                                                                                                                                                                                                             |
| :-----------: | :-----------------------------------------------------------------------------------------: | :----------------------------------------------------------------------------------- | :--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
|    `init`     |          [init_by_lua](https://github.com/openresty/lua-nginx-module#init_by_lua)           | 当 NGINX 刚启动或收到重新加载命令时调用。典型的用例是准备插件将使用的任何数据。      | `ret`, `msg`<ul><li>`ret` (布尔值)：如果没有错误则为 true，否则为 false</li><li>`msg` (字符串)：成功或错误消息</li></ul>                                                                                                                                                                                                           |
|     `set`     |           [set_by_lua](https://github.com/openresty/lua-nginx-module#set_by_lua)            | 在服务器接收到每个请求之前调用。典型的用例是在访问阶段之前进行计算。                 | `ret`, `msg`<ul><li>`ret` (布尔值)：如果没有错误则为 true，否则为 false</li><li>`msg` (字符串)：成功或错误消息</li></ul>                                                                                                                                                                                                           |
|   `access`    |        [access_by_lua](https://github.com/openresty/lua-nginx-module#access_by_lua)         | 在服务器接收到每个请求时调用。典型的用例是在这里进行安全检查，并在需要时拒绝请求。   | `ret`, `msg`,`status`,`redirect`<ul><li>`ret` (布尔值)：如果没有错误则为 true，否则为 false</li><li>`msg` (字符串)：成功或错误消息</li><li>`status` (数字)：中断当前进程并返回 [HTTP 状态](https://github.com/openresty/lua-nginx-module#http-status-constants)</li><li>`redirect` (URL)：如果设置，将重定向到给定的 URL</li></ul> |
|     `log`     |           [log_by_lua](https://github.com/openresty/lua-nginx-module#log_by_lua)            | 当请求完成时（在它被记录到访问日志之前）调用。典型的用例是例如进行统计或计算计数器。 | `ret`, `msg`<ul><li>`ret` (布尔值)：如果没有错误则为 true，否则为 false</li><li>`msg` (字符串)：成功或错误消息</li></ul>                                                                                                                                                                                                           |
| `log_default` |           [log_by_lua](https://github.com/openresty/lua-nginx-module#log_by_lua)            | 与 `log` 相同，但仅在默认服务器上调用。                                              | `ret`, `msg`<ul><li>`ret` (布尔值)：如果没有错误则为 true，否则为 false</li><li>`msg` (字符串)：成功或错误消息</li></ul>                                                                                                                                                                                                           |
|   `preread`   | [preread_by_lua](https://github.com/openresty/stream-lua-nginx-module#preread_by_lua_block) | 与 `access` 函数类似，但用于流模式。                                                 | `ret`, `msg`,`status`<ul><li>`ret` (布尔值)：如果没有错误则为 true，否则为 false</li><li>`msg` (字符串)：成功或错误消息</li><li>`status` (数字)：中断当前进程并返回 [status](https://github.com/openresty/lua-nginx-module#http-status-constants)</li></ul>                                                                        |
| `log_stream`  |     [log_by_lua](https://github.com/openresty/stream-lua-nginx-module#log_by_lua_block)     | 与 `log` 函数类似，但用于流模式。                                                    | `ret`, `msg`<ul><li>`ret` (布尔值)：如果没有错误则为 true，否则为 false</li><li>`msg` (字符串)：成功或错误消息</li></ul>                                                                                                                                                                                                           |

**TLS ClientHello 钩子。** 插件还可以在选择证书之前看到每一次 TLS 握手（默认服务器和每个服务均适用），方法是从其主 Lua 模块导出一个模块级函数（不是方法，因此每次握手都不会创建插件对象）：

```lua
-- 位于 myplugin/myplugin.lua
function myplugin.client_hello(hello)
    -- hello（只读）：service（默认服务器上为 nil）、ip（客户端地址未知时为 nil）、raw 和 family
    --（ngx.ssl.raw_client_addr() 返回的二进制对端地址）、quic、proxy_protocol、real_ip、trusted、peer_trusted
    return nil -- 或 "drop" / "detect" 以及原因
end
```

返回 `"drop"` 将中止握手，返回 `"detect"` 仅记录该握手将被丢弃，不返回任何值则放行。出错或返回任何其他值都会放行握手。该函数对每次握手恰好运行一次，并且**不得让出（yield）**：不得使用 Redis、cosocket、`ngx.var`、`resty.lock` 或 sleep。可以调用共享字典和 `ngx.timer.at(0, ...)`。导出该函数的插件的顺序遵循 `PLUGINS_ORDER_SSL_CLIENT_HELLO`。导出 `client_hello` 的插件在默认服务器上不会再通过其 `ssl_client_hello_default` 方法被调用。插件可以通过 `require("bunkerweb.tlsdrop").CLIENT_HELLO_PLUGIN_HOOK == 1` 检测是否支持。当套接字对端匹配 PROXY 协议真实 IP 的受信任网络时，`hello.peer_trusted` 为 true，即使 PROXY 头中的地址与对端自身地址相同也是如此；未配置受信任列表时为 false。`hello.ip` 和 `hello.trusted` 不变。

从 ClientHello 阶段封禁的插件可以把 `{ if_absent = true }` 作为 `utils.add_ban` 的最后一个参数：仅当该地址和范围尚无封禁时才写入（共享字典和 Redis 中均如此），已有的封禁不会被替换或延长。此时第一个返回值是 `"added"`、`"exists"` 或 `"error"`（后跟一条消息），而不是布尔值。插件可以通过 `utils.ADD_BAN_IF_ABSENT == 1` 检测是否支持。

#### 库

[NGINX LUA 模块](https://github.com/openresty/lua-nginx-module)和 [NGINX stream LUA 模块](https://github.com/openresty/stream-lua-nginx-module)的所有指令都可用。此外，您可以使用 BunkerWeb 中包含的 LUA 库：有关完整列表，请参见[此脚本](https://github.com/bunkerity/bunkerweb/blobsrc/deps/clone.sh)。

如果您需要其他库，可以将它们放在插件的根文件夹中，并通过在它们前面加上您的插件 ID 来访问它们。这是一个名为 **mylibrary.lua** 的示例文件：

```lua
local _M = {}

_M.dummy = function ()
	return "dummy"
end

return _M
```

这是您如何从 **myplugin.lua** 文件中使用它的方法：

```lua
local mylibrary = require "myplugin.mylibrary"

...

mylibrary.dummy()

...
```

#### 助手

一些助手模块提供了常见的有用助手：

- `self.variables`：允许访问和存储插件的属性
- `self.logger`：打印日志
- `bunkerweb.utils`：各种有用的函数
- `bunkerweb.datastore`：访问一个实例上的全局共享数据（键/值存储）
- `bunkerweb.clusterstore`：访问 BunkerWeb 实例之间共享的 Redis 数据存储（键/值存储）

要访问这些函数，您首先需要**引用**这些模块：

```lua
local utils       = require "bunkerweb.utils"
local datastore   = require "bunkerweb.datastore"
local clustestore = require "bunkerweb.clustertore"
```

检索一个设置值：

```lua
local myvar = self.variables["DUMMY_SETTING"]
if not myvar then
    self.logger:log(ngx.ERR, "can't retrieve setting DUMMY_SETTING")
else
    self.logger:log(ngx.NOTICE, "DUMMY_SETTING = " .. value)
end
```

在本地缓存中存储一些东西：

```lua
local ok, err = self.datastore:set("plugin_myplugin_something", "somevalue")
if not ok then
    self.logger:log(ngx.ERR, "can't save plugin_myplugin_something into datastore : " .. err)
else
    self.logger:log(ngx.NOTICE, "successfully saved plugin_myplugin_something into datastore")
end
```

检查一个 IP 地址是否是全局的：

```lua
local ret, err = utils.ip_is_global(ngx.ctx.bw.remote_addr)
if ret == nil then
    self.logger:log(ngx.ERR, "error while checking if IP " .. ngx.ctx.bw.remote_addr .. " is global or not : " .. err)
elseif not ret then
    self.logger:log(ngx.NOTICE, "IP " .. ngx.ctx.bw.remote_addr .. " is not global")
else
    self.logger:log(ngx.NOTICE, "IP " .. ngx.ctx.bw.remote_addr .. " is global")
end
```

!!! tip "更多示例"

    如果您想查看可用函数的完整列表，可以查看仓库的 [lua 目录](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/src/bw/lua/bunkerweb)中存在的文件。

#### 无需重新加载即可应用设置 {#applying-settings-without-a-reload}

当插件支持时，BunkerWeb 可以[在不重新加载 NGINX 的情况下应用设置或作业文件的更改](concepts.md#applying-a-change)。什么都不声明的插件无需任何修改：其设置和作业的新文件会重新加载 NGINX，因此不会有过期内容（例外见本节末尾）。

要支持此功能，请在插件类上设置 `hot_apply`。发生更改后，每个正在运行的 worker 会在定时器中用新设置再次调用 `init()`，然后切换到新设置。

```lua
local class = require "middleclass"
local plugin = require "bunkerweb.plugin"
local utils = require "bunkerweb.utils"

local myplugin = class("myplugin", plugin)

-- init() 可能在运行中的 worker 里用新设置再次执行
myplugin.hot_apply = {}

function myplugin:initialize(ctx)
    plugin.initialize(self, "myplugin", ctx)
end

function myplugin:init()
    local variables, err = utils.get_multiple_variables({ "MYPLUGIN_GREETING" })
    if not variables then
        return self:ret(false, err)
    end
    local greetings = {}
    for scope, settings in pairs(variables) do
        greetings[scope] = settings["MYPLUGIN_GREETING"]
    end
    -- worker 存储（最后一个参数）。每次都写入，即使为空。
    local ok, set_err = self.internalstore:set("plugin_myplugin_greetings", greetings, nil, true)
    if not ok then
        return self:ret(false, set_err)
    end
    return self:ret(true, "greetings loaded")
end

function myplugin:access()
    local greetings, err = self.internalstore:get("plugin_myplugin_greetings", true)
    if not greetings then
        return self:ret(false, err)
    end
    local greeting = greetings[self.ctx.bw.server_name] or greetings["global"]
    self.logger:log(ngx.NOTICE, tostring(greeting))
    return self:ret(true, "success")
end

return myplugin
```

| 字段 | 含义 |
| --- | --- |
| `reload = { SETTING = true }` | 插件中仍需重新加载的设置，例如被每个 worker 只构建一次的对象所保留的设置。对于 `multiple` 设置，填写不带编号的名称。 |
| `with = { SETTING = true }` | 需要让 `init()` 再次执行的全局设置或其他插件的设置。`init()` 读取的内容会被记录，因此只有仅在部分配置下才读取的设置需要列出。 |
| `cache = true` | `init()` 读取 `/var/cache/bunkerweb/<plugin_id>/` 下的文件：其中的新文件会让 `init()` 再次执行，而不是重新加载。仅当没有其他插件在启动时读取这些文件、也没有 NGINX 指令加载它们时才设置。 |

由于此时 `init()` 在正在服务的 worker 的定时器中运行：

- 它没有 `self.ctx`，也没有 cosocket（不能调用 Redis、DNS 或 HTTP），并且不得写入共享字典（最后一个参数不是 `true` 的 `set()`）；
- 它根据设置构建的内容应保存在 worker 存储中，而不是模块变量中；
- 每次都写入所有条目，即使为空：未写入的条目会保留原值。不要删除或清空 worker 存储中的条目，处理中的请求仍在读取它们；
- 如果它失败，BunkerWeb 会改为重新加载 NGINX。

`init_worker()` 和 `init_workers()` 不会再次执行。如果它们建立的内容依赖某个设置，请把该设置列入 `reload`，或添加 `swapped()` 方法。当插件的设置、其 `init()` 读取的设置或其缓存文件发生变化时，该方法在切换后立即在每个 worker 中运行，并像其他方法一样返回 `self:ret(...)`。它同样没有 cosocket：网络调用请使用 `ngx.timer.at(0, ...)`。此时新设置已经生效，因此失败只会记录到日志。

BunkerWeb 会记录每个插件在启动时读取的设置，因此插件不会错过全局设置或其他插件设置的更改。如果是 `init()` 读取的，当插件声明了 `hot_apply` 时 `init()` 会再次执行，否则 NGINX 重新加载。如果是在 `require` 时或由 `init_worker()`/`init_workers()` 读取的，NGINX 会重新加载，除非插件有 `swapped()`。此时也要在 `init()` 中读取该设置，这样才会为它调用 `swapped()`。

BunkerWeb 无法发现以下情况。请避免它们，否则无论是否声明 `hot_apply`，更改后都可能继续使用旧值：

- 插件自行读取 `variables.env`；
- 在请求或定时器中读取并保存在模块变量中的值；
- 启动时读取其他插件的缓存文件；
- 在 `init()` 派生的轻线程中读取的设置。

### 作业

BunkerWeb 使用内部作业调度器来执行定期任务，例如使用 certbot 续订证书、下载黑名单、下载 MMDB 文件等。您可以通过将任务放入名为 **jobs** 的子文件夹中，并在 **plugin.json** 元数据文件中列出它们来添加您选择的任务。不要忘记为每个人添加执行权限，以避免用户克隆和安装您的插件时出现任何问题。

任务的退出码是一种协议：`sys.exit(1)` 表示"发生了变化"，会把该任务的缓存目录（`/var/cache/bunkerweb/<plugin_id>/`）下发给各实例并要求它们应用；除非插件声明了 [`cache = true`](#applying-settings-without-a-reload)，否则会重新加载 NGINX。`sys.exit(0)` 表示任务成功且没有任何变化；`sys.exit(3)` 表示任务已经改变了某些内容但本次运行失败（例如部分证书续期成功、另一些失败）：该次运行记为失败，但缓存目录仍会被下发，重载仍会被请求；其他任何返回码都视为失败。用 return 返回一个值而不是 exit 不会产生任何效果——返回值会被丢弃，并记录为 `0`。

只要实例是在**运行时**读取您的文件，下发缓存就已足够。但如果您某个 `confs/` 模板会*读取*该任务写入的内容——例如内联一份下载的列表，或用 `is_file()` 探测某个缓存证书——那么仅下发缓存就不够了：实例重载所用的配置是在您的任务运行之前渲染好的，并不会提及新内容。请在该任务上声明 `"regenerate": true`，BunkerWeb 就会重新渲染配置、下发并重载。这会带来一次完整渲染外加一次对您插件任务的额外调度开销，因此只应在某个模板确实会读取该缓存时才设置它，并确保任务在没有新内容可写时以 `0` 退出。

该标志会在**每次**退出码为 `1` 时触发。如果您的任务希望在更窄的条件下才渲染——它以 `1` 退出是为了让新文件被下发，但其中只有部分运行会改变模板的输出——请不要设置该标志，而是在您自己的条件下自行请求渲染：`JOB.db.checked_changes(["config"], plugins_changes=["<your plugin id>"], value=True)`。不要两者同时使用；既声明该标志又手动调用，会渲染两次。随附的 `modsecurity/download-crs-plugins` 任务就是一个完整示例。

!!! warning "未知的键会被拒绝"
    任务条目只接受 `name`、`file`、`every`、`reload`、`async` 和 `regenerate`，不接受其他任何键。拼写错误的键（如 `"regenrate"`）会导致整个插件校验失败并被忽略，日志中会点名出错的那个键——这是故意的，这样一个拼写错误就不会悄无声息地禁用某个标志。

#### 敏感的作业缓存条目 {#sensitive-job-cache-entries}

缓存机密（安装专属密钥、令牌、凭据）的作业，通过缓存条目的存储名称将其标记为敏感：

- 名称恰好为 `secret`，或以 `.secret` 结尾（例如 `token.secret`）。匹配区分大小写：`SECRET` 和 `token.SECRET` 是普通名称。
- 末尾的一个 `.tgz` 会被忽略，因此用 `cache_dir` 缓存的目录，只要其自身名称符合规则即为敏感：`state.secret` 存储为 `folder:<路径>/state.secret.tgz`。只看路径的最后一个组成部分，`folder:<路径>/secret/other.tgz` 是普通条目。

读取敏感条目随即受限：

- **API**：除非调用方以 HTTP Basic 身份作为 API 管理员认证，或使用 `API_TOKEN`，否则 `GET /cache/{service}/{plugin}/{job}/{file}` 返回 `403`。即使 Biscuit 令牌是为管理员签发的，也会被拒绝。`GET /cache?with_data=true` 对这些条目省略 `data` 和 `printable`，保留元数据（名称、校验和、最后更新时间）。`DELETE` 不变。
- **Web UI**：查看和下载返回 `403`，除非用户是超级管理员（`admin` 标志，而非分配的角色）。缓存页面仍会列出该条目。

此限制针对通过 API 和 Web UI 的读取。它不会加密已存储的字节，不会隐藏名称或校验和，也不会改变调度器恢复文件的方式。已命名为 `secret` 或 `*.secret` 的条目，以及以固定名称保存私钥或凭据的核心条目（证书私钥、Let's Encrypt 凭据和归档、上游 mTLS 客户端密钥、CrowdSec 配置，以及汇总整个作业缓存的故障转移备份归档），无需重命名即受到限制。

若要依赖该限制，请在运行时检测它，因为较旧的核心会向任何持有 `cache_read` Biscuit 的 API 调用方提供所有条目：

```python
try:
    from common_utils import SENSITIVE_JOB_CACHE_SUPPORTED  # type: ignore
except ImportError:
    SENSITIVE_JOB_CACHE_SUPPORTED = False
```

### 插件页面 {#plugin-page}

与 Web UI 相关的所有内容都位于 **ui** 子文件夹中，正如我们在[之前的结构部分](#structure)中看到的那样。

#### 先决条件

当您想要创建一个插件页面时，您需要两个文件：

- **template.html**，可以通过 **GET /plugins/<*plugin_id*>** 访问。

- **actions.py**，您可以在其中添加一些脚本和逻辑，通过 **POST /plugins/<*plugin_id*>** 访问。请注意，此文件**需要一个与插件同名的函数**才能工作。即使该函数为空，也需要此文件。

#### 基本示例

!!! info "Jinja 2 模板"
    **template.html** 文件是一个 Jinja2 模板，如果需要，请参阅 [Jinja2 文档](https://jinja.palletsprojects.com)。

我们可以先不考虑 **actions.py** 文件，**只在 GET 情况下使用模板**。模板可以访问应用程序上下文和库，因此您可以使用 Jinja、请求或 flask 实用程序。

例如，您可以在模板中像这样获取请求参数：

```html
<p>请求参数 : {{ request.args.get() }}.</p>
```

#### Actions.py

!!! warning "CSRF 令牌"

    请注意，每个表单提交都受到 CSRF 令牌的保护，您需要在您的表单中包含以下代码片段：
    ```html
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
    ```

当发送 **POST /plugins/<*plugin_id*>** 时，您可以使用 **actions.py** 文件为您的插件页面添加额外的脚本。

在 **actions.py** 中，您默认有两个函数：

**pre_render 函数**

这允许您在 **GET** 模板时检索数据，并使用 Jinja 中可用的 pre_render 变量来更动态地显示内容。

```python
def pre_render(**kwargs)
  return <pre_render_data>
```

BunkerWeb 会给您发送这种类型的响应：


```python
return jsonify({"status": "ok|ko", "code" : XXX, "data": <pre_render_data>}), 200
```

**<*plugin_id*> 函数**

这允许您在从模板端点进行 **POST** 时检索数据，该端点必须在 AJAX 中使用。

```python
def myplugin(**kwargs)
  return <plugin_id_data>
```

BunkerWeb 会给你发送这种类型的响应：

```python
return jsonify({"message": "ok", "data": <plugin_id_data>}), 200
```

**您可以从 action.py 访问什么**

以下是在 action.py 函数上传递和访问的参数：

```python
function(app=app, db=db, api_client=api_client, bw_instances_utils=bw_instances_utils, args=args, data=data)
```

`db` 是已退役的句柄，使用时会抛出 `RetiredDBError`；请改用 `api_client`。

!!! info "可用的 Python 库"

    BunkerWeb 的 Web UI 包含一组预安装的 Python 库，您可以在插件的 `actions.py` 或其他与 UI 相关的脚本中使用。这些库开箱即用，无需额外安装。

    以下是包含的库的完整列表：

    - **bcrypt** - 密码哈希库
    - **biscuit-python** - Biscuit 认证令牌
    - **certbot** - 用于 Let's Encrypt 的 ACME 客户端
    - **Flask** - Web 框架
    - **Flask-Login** - 用户会话管理
    - **Flask-Session[cachelib]** - 服务器端会话存储
    - **Flask-WTF** - 表单处理和 CSRF 保护
    - **gunicorn[gthread]** - WSGI HTTP 服务器
    - **pillow** - 图像处理
    - **psutil** - 系统和进程实用程序
    - **python_dateutil** - 日期和时间实用程序
    - **qrcode** - 二维码生成
    - **regex** - 高级正则表达式
    - **urllib3** - HTTP 客户端
    - **user_agents** - 用户代理解析

    !!! tip "在您的插件中使用库"
        要在您的 `actions.py` 文件中导入和使用这些库，只需使用标准的 Python `import` 语句。例如：

        ```python
        from flask import request
        import bcrypt
        ```

    ??? warning "外部库"
        如果您需要上面未列出的库，请将它们安装在您插件的 `ui` 文件夹中，并使用经典的 `import` 指令导入它们。请确保与现有环境兼容以避免冲突。

**一些例子**

- 检索表单提交的数据

```python
from flask import request

def myplugin(**kwargs) :
	my_form_value = request.form["my_form_input"]
  return my_form_value
```

- 访问应用程序配置

**action.py**
```python
from flask import request

def pre_render(**kwargs) :
	config = kwargs['app'].config["CONFIG"].get_config(methods=False)
  return config
```

**模板**
```html
<!-- 元数据 + 配置 -->
<div>{{ pre_render }}</div>
```

### Hooks.py

本文档概述了用于管理应用程序内请求不同阶段的生命周期钩子。每个钩子都与一个特定的阶段相关联。

=== "before_request"
    这些钩子在处理传入请求**之前**执行。它们通常用于预处理任务，例如身份验证、验证或日志记录。

    如果钩子返回一个响应对象，Flask 将跳过请求处理并直接返回该响应。这对于短路请求处理管道很有用。

    如果钩子抛出异常，或插件的钩子无法加载，Web UI 的每个页面（包括插件页面）都会返回 500，静态文件仍会正常提供。恢复方法：修复或删除磁盘上的插件文件，然后重启 UI（或向 gunicorn 主进程发送 HUP），也可以通过 API 删除该插件。

    **示例：**

    ```python
    from flask import request, Response

    def before_request():
        print("Before-request: Validating request...", flush=True)
        # 在此处执行身份验证、验证或日志记录
        if not is_valid_request(request): # 我们在应用程序上下文中
            return Response("Invalid request!", status=400)

    def is_valid_request(request):
        # 虚拟验证逻辑
        return "user" in request
    ```
=== "after_request"
    这些钩子在请求处理**之后**运行。它们非常适合后处理任务，例如清理、额外的日志记录或在发送回响应之前对其进行修改。

    它们接收响应对象作为参数，并可以在返回之前对其进行修改。第一个返回响应的 after_request 钩子将用作最终响应。

    **示例：**

    ```python
    from flask import request

    def after_request(response):
        print("After-request: Logging response...", flush=True)
        # 在此处执行日志记录、清理或响应修改
        log_response(response)
        return response

    def log_response(response):
        # 虚拟日志记录逻辑
        print("Response logged:", response, flush=True)
    ```
=== "teardown_request"
    当请求上下文被拆除时，会调用这些钩子。这些钩子用于释放资源或处理请求生命周期中发生的错误。

    **示例：**

    ```python
    def teardown_request(error=None):
        print("Teardown-request: Cleaning up resources...", flush=True)
        # 在此处执行清理、释放资源或处理错误
        if error:
            handle_error(error)
        cleanup_resources()

    def handle_error(error):
        # 虚拟错误处理逻辑
        print("Error encountered:", error, flush=True)

    def cleanup_resources():
        # 虚拟资源清理逻辑
        print("Resources have been cleaned up.", flush=True)
    ```
=== "context_processor"
    这些钩子用于向模板或视图注入额外的上下文。它们通过将通用数据（如用户信息或配置设置）传递给模板来丰富运行时上下文。

    如果上下文处理器返回一个字典，则键和值将添加到所有模板的上下文中。这允许您在多个视图或模板之间共享数据。

    **示例：**

    ```python
    def context_processor() -> dict:
        print("Context-processor: Injecting context data...", flush=True)
        # 返回一个包含模板/视图上下文数据的字典
        return {
            "current_user": "John Doe",
            "app_version": "1.0.0",
            "feature_flags": {"new_ui": True}
        }
    ```

这种生命周期钩子设计为管理请求生命周期的各个方面提供了一种模块化和系统化的方法：

- **模块化：** 每个钩子都负责一个独特的阶段，确保了关注点的分离。
- **可维护性：** 开发人员可以轻松地添加、修改或删除钩子实现，而不会影响请求生命周期的其他部分。
- **可扩展性：** 该框架是灵活的，允许随着应用程序需求的发展添加额外的钩子或增强功能。

通过明确定义每个钩子的职责及其相关的日志记录前缀，系统确保了请求处理的每个阶段都是透明和可管理的。

### 蓝图

在 Flask 中，**蓝图**是一种模块化的方式，用于组织应用程序中的相关组件——例如视图、模板和静态文件。它们允许您逻辑地对功能进行分组，并可用于创建应用程序的新部分或覆盖现有部分。

#### 创建一个蓝图

要定义一个蓝图，您需要创建一个 `Blueprint` 类的实例，并指定其名称和导入路径。然后，您可以定义与此蓝图关联的路由和视图。

**示例：定义一个新的蓝图**

```python
from os.path import dirname
from flask import Blueprint, render_template

# 定义蓝图
my_blueprint = Blueprint('my_blueprint', __name__, template_folder=dirname(__file__) + '/templates') # 设置 template_folder 是为了避免与原始蓝图冲突

# 在蓝图内定义一个路由
@my_blueprint.route('/my_blueprint')
def my_blueprint_page():
    return render_template('my_blueprint.html')
```


在此示例中，创建了一个名为 `my_blueprint` 的蓝图，并在其中定义了一个路由 `/my_blueprint`。

#### 覆盖现有蓝图

蓝图也可以覆盖现有的蓝图以修改或扩展功能。为此，请确保新蓝图的名称与您要覆盖的蓝图相同，并在原始蓝图之后注册它。

**示例：覆盖现有蓝图**

```python
from os.path import dirname
from flask import Flask, Blueprint

# 原始蓝图
instances = Blueprint('instances', __name__, template_folder=dirname(__file__) + '/templates') # 设置 template_folder 是为了避免与原始蓝图冲突

@instances.route('/instances')
def override_instances():
    return "我的新实例页面"
```

在这种情况下，访问 URL `/instances` 将显示“我的新实例页面”，因为最后注册的 `instances` 蓝图覆盖了原始的 `instances` 蓝图。

!!! warning "关于覆盖"
    在覆盖现有蓝图时要小心，因为它可能会影响应用程序的行为。确保更改与应用程序的要求一致，并且不会引入意外的副作用。

    所有现有的路由都将从原始蓝图中移除，因此如果需要，您需要重新实现它们。

#### 命名约定

!!! danger "重要"
    确保蓝图的名称与蓝图变量名称匹配，否则它将不被视为有效的蓝图，也不会被注册。

为了保持一致性和清晰度，建议遵循以下命名约定：

- **蓝图名称**：使用简短的全小写名称。可以使用下划线来提高可读性，例如 `user_auth`。

- **文件名**：将文件名与蓝图名称匹配，确保其全小写并根据需要使用下划线，例如 `user_auth.py`。

这种做法与 Python 的模块命名约定一致，有助于维护清晰的项目结构。

**示例：蓝图和文件名命名**

```
plugin /
    ui / blueprints / user_auth.py
                      templates / user_auth.html
```

在这种结构中，`user_auth.py` 包含 `user_auth` 蓝图，而 `user_auth.html` 是相关的模板，遵循了推荐的命名约定。

### 插件翻译 {#plugin-translations}

插件可以附带自己的翻译目录，并将其合并到管理界面中——无论是在浏览器端（`t()`）还是服务器端（Jinja 模板中的 `_()`）。无需在 `plugin.json` 中声明，也无需构建步骤。浏览器端提供的目录 URL 带有文件指纹，因此每当已安装插件的目录发生变化时，浏览器缓存都会自动刷新。

支持三种目录结构，按以下顺序检查：

1. 插件根目录下的 `locales/<lang>.json`，这是没有 UI 的插件唯一可用的结构。
2. `ui/blueprints/static/locales/<lang>.json`，适用于带 Flask 蓝图的插件。
3. `ui/static/locales/<lang>.json`，适用于简单的 `ui/template.html` 页面。

插件可以同时提供根目录结构和一种 `ui/` 结构——根目录结构用于 `plugin.json` / `template.json` 元数据（见下文），`ui/` 结构用于页面文本——两者会被合并：在 `meta`、`settings` 和 `templates` 键上以根目录结构为准，在其他任何键上以 `ui/` 结构为准，只有一方提供的键则原样传递。只提供一种结构的行为与以前完全相同；如果没有理由拆分，也可以把页面文本放在那里。

`en.json` 是必需的回退文件；其他语言文件均为可选。您目录中的每个顶层键**必须**是您的插件 ID，例如 `{"my_plugin": {"title": "..."}}`。任何其他顶层键都会被整体拒绝——不会被合并，也不只是冲突的叶子键——并记录一条命名您的插件及涉及键的警告；这正是为了防止一个插件的目录侵占或遮蔽另一个插件（或核心）的命名空间。在您自己的命名空间内，与现有值冲突的叶子键（核心的值，或先前加载的、与您插件 ID 完全相同的插件的值）会被丢弃并记录一条警告；您自己命名空间下的新叶子键则始终会被合并。包含 `.` 的插件 ID 无法拥有可访问的目录（`_()` 和 `t()` 都会按 `.` 拆分查找键），会被整体拒绝，并记录一条警告。

服务器端的 `_()` 无法像浏览器端的 `t()` 那样插值 `{{var}}` 占位符。需要替换内容的字符串请在浏览器端使用 `t()`。

#### 翻译插件元数据

同一个目录还可以翻译您的 `plugin.json` 文本以及插件附带的模板。请将下列键放在您的插件 id 下：

| 键 | 翻译内容 |
| --- | --- |
| `<id>.meta.name`、`<id>.meta.description` | `plugin.json` 中的 `name` 和 `description` |
| `<id>.settings.<SETTING>.label`、`<id>.settings.<SETTING>.help` | 某个设置的 `label` 和 `help` |
| `<id>.templates.<template>.name` | `templates/<template>.json` 的 `name` |
| `<id>.templates.<template>.steps.<n>.title`、`<id>.templates.<template>.steps.<n>.subtitle` | 某个模板步骤，从 0 开始编号 |

英文文本仍保留在 `plugin.json` 和 `templates/*.json` 中：这些键不需要 `en.json`。每个字符串会各自先回退到您自己的 `en.json`（如果其中有该键），再回退到 `plugin.json` 中的文本。不完整的目录永远不会显示原始键名。使用以下命令生成一个包含英文文本的骨架文件：

```shell
python3 misc/dev/i18n/plugin_meta_keys.py path/to/my_plugin > path/to/my_plugin/locales/fr.json
```

这些键仅在服务器端解析。它们不会随 `t()` 发送到浏览器，因此您的 JavaScript 无法使用它们。

`pre_render()`（参见[插件页面](#plugin-page)）返回的小部件同样可以翻译。在 `title` 和 `subtitle` 旁添加 `title_i18n` 和 `subtitle_i18n`，其值为相对于您插件 id 的键。例如，`"title_i18n": "widgets.status.title"` 会读取 `<id>.widgets.status.title`。`title` 和 `subtitle` 仍作为回退。

核心插件在 `src/common/core/<id>/locales/` 中附带这些目录，并有一个单元测试保持每种语言与清单的一致性。`src/common/settings.json` 中的设置没有插件目录，因此它们在核心目录中的 `general.settings.<SETTING>.label` 和 `.help` 下翻译。

### UI 插件支持的接口

Web UI 不持有数据库连接。插件的 UI 代码通过 **`PLUGIN_API`** 访问中央 API：

```python
from app.dependencies import PLUGIN_API


def my_page():
    return PLUGIN_API.get_services(with_drafts=True)
```

`ui/actions.py` 会以 `api_client` 的形式接收它：

```python
def pre_render(**kwargs):
    return {"services": kwargs["api_client"].get_services(with_drafts=True)}
```

这些方法是不同小版本之间的兼容性承诺；其他 UI 客户端方法均为内部方法。`PLUGIN_API` 并非安全边界：插件代码运行在 UI 进程中，因此只应安装您信任的插件。

| 方法 | 返回内容 |
| --- | --- |
| `get_global_settings(full=False, methods=False, with_drafts=False, filtered_settings=None, global_only=True)` | 以扁平字典形式返回的配置。 |
| `get_plugins(type="all", with_data=False, only_enabled=False, with_settings=True)` | 已安装的插件及其设置模式。 |
| `get_services(with_drafts=True)` / `get_service(service_id, full=False, methods=True, with_drafts=True)` | 服务列表或单个服务的配置。 |
| `get_configs(service=None, type=None, with_drafts=True, with_data=False)` / `get_config_item(service, type, name, with_data=True)` | 自定义配置。 |
| `create_config(**kwargs)` / `update_config(service, type, name, body=None, **kwargs)` / `delete_config(service, type, name)` | 自定义配置的写入操作。 |
| `get_cache_files(service=None, plugin=None, job_name=None, with_data=False)` / `get_cache_file(service, plugin, job, filename, download=False)` | 作业缓存条目。 |
| `get_jobs()` / `get_last_job_run(name)` | 已注册的作业及其最近一次运行记录。 |
| `readonly` | 数据库为只读时为 `True`。 |

在所有集成环境中，Web 界面插件都可以通过 `PLUGIN_API.call_extension` 调用 PRO 插件和已获授权的外部插件的 API 路由。

插件验证用户身份后，可以调用 `PLUGIN_LOGIN.sign_in(username)` 为用户登录。即使用户名或 IP 地址因密码错误而被锁定，插件仍可登录，密码验证失败次数保持不变。登录成功后请重定向用户，因为会话从下一次请求起生效。启用双因素认证时，TOTP 页面仍会检查锁定状态并要求验证第二个因素。

设置项不会通过 `PLUGIN_API` 写入：请使用会先进行校验的 `BW_CONFIG.edit_global_conf()` 或 `BW_CONFIG.edit_service()`。

**从 1.6 迁移。** `app.dependencies.DB` 已退役；使用它会抛出一个指明插件名称的 `RuntimeError`。请将 `DB.get_config(...)` 替换为 `PLUGIN_API.get_global_settings(...)` 或 `PLUGIN_API.get_service(...)`，将自定义配置相关调用替换为对应的 `get_config*` / 配置写入方法，将作业缓存相关调用替换为 `get_cache_files(..., with_data=True)`，并将 `ui/actions.py` 中的 `kwargs["db"]` 替换为 `kwargs["api_client"]`。`DB._db_session()` 没有替代方案：UI 没有数据库会话。`DB` 本身为 falsy，因此在访问它之前，请将 `if DB is not None:` 替换为 `if DB:`。
