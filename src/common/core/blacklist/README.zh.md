黑名单插件通过根据各种客户端属性阻止访问来为您的网站提供强大的保护。此功能通过根据 IP 地址、网络、反向 DNS 条目、ASN、用户代理和特定的 URI 模式拒绝访问来防御已知的恶意实体、扫描器和可疑访问者。

**工作原理：**

1.  该插件会根据多个黑名单标准（IP 地址、网络、rDNS、ASN、用户代理或 URI 模式）检查传入的请求。
2.  黑名单可以直接在您的配置中指定，也可以从外部 URL 加载。
3.  如果访问者匹配任何黑名单规则（并且不匹配任何忽略规则），访问将被拒绝。
4.  黑名单会根据配置的 URL 定期自动更新。
5.  您可以根据您的特定安全需求自定义要检查和忽略的确切标准。

### 如何使用

请按照以下步骤配置和使用黑名单功能：

1.  **启用该功能：** 黑名单功能默认启用。如果需要，您可以使用 `USE_BLACKLIST` 设置来控制此功能。
2.  **配置阻止规则：** 定义应阻止的 IP、网络、rDNS 模式、ASN、用户代理或 URI。
3.  **设置忽略规则：** 指定应绕过黑名单检查的任何例外情况。
4.  **添加外部源：** 配置 URL 以自动下载和更新黑名单数据。
5.  **监控有效性：** 查看 [web UI](web-ui.md) 以查看有关被阻止请求的统计信息。

!!! info "流模式"
    当使用流模式时，只会执行 IP、rDNS 和 ASN 检查。

### 配置设置

**通用**

| 设置                        | 默认值                                                  | 上下文    | 多个 | 描述                                                          |
| --------------------------- | ------------------------------------------------------- | --------- | ---- | ------------------------------------------------------------- |
| `USE_BLACKLIST`             | `yes`                                                   | multisite | 否   | **启用黑名单：** 设置为 `yes` 以启用黑名单功能。              |
| `BLACKLIST_URLS_REFRESH_INTERVAL` | `1h` | multisite | 否 | **URL 刷新间隔：** 再次下载前缓存必须达到的最短时间。接受不带单位的秒数或时间后缀（`ms`、`s`、`m`、`h`、`d`、`w`、`M`、`y`）。 |
| `BLACKLIST_COMMUNITY_LISTS` | `ip:danmeuk-tor-exit ua:mitchellkrogza-bad-user-agents` | multisite | 否   | **社区黑名单：** 选择预配置的社区维护的黑名单以包含在阻止中。 |

=== "社区黑名单"
    **这是做什么的：** 使您能够快速添加维护良好的、来自社区的黑名单，而无需手动配置 URL。

    `BLACKLIST_COMMUNITY_LISTS` 设置允许您从精选的黑名单源中进行选择。可用选项包括：

    | ID                                        | 描述                                                                                                                                                                        | 来源                                                                                                                                  |
    | ----------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
    | `ip:danmeuk-tor-exit`                     | Tor 出口节点 IP (dan.me.uk)                                                                                                                                                 | `https://www.dan.me.uk/torlist/?exit`                                                                                                 |
    | `ua:mitchellkrogza-bad-user-agents`       | Nginx 阻止不良机器人、垃圾邮件引荐来源、漏洞扫描器、用户代理、恶意软件、广告软件、勒索软件、恶意网站，具有反 DDOS、Wordpress 主题检测器阻止和针对重复违规者的 Fail2Ban Jail | `https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list`        |
    | `ip:laurent-minne-data-shield-aggressive` | Data-Shield IPv4 Blocklist (Community Standard) - Laurent M.                                                                                                                | `https://raw.githubusercontent.com/duggytuxy/Data-Shield_IPv4_Blocklist/refs/heads/main/prod_data-shield_ipv4_blocklist.txt`          |

    !!! info "Data-Shield Pro"
        [Data-Shield Pro](https://data-shield.eu/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs) 是付费订阅，包含 Critical 配置：在 Standard 列表的基础上增加更多被阻止的来源，用于更严格的入站过滤，但误拦合法流量的风险更高。原 `ip:laurent-minne-data-shield-critical` 预设已停用，现在下载免费的 Community Standard 列表。

        Pro 源需要身份验证，而 BunkerWeb 没有单独的订阅源凭据设置。嵌入 URL 设置中的凭据（`http://user:pass@url`）会保存在该设置中，并显示在 Web 界面和日志里。因此请遵循[供应商指南](https://data-shield.eu/docs/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs)：不要把设备令牌放进 URL，而是在您自己的网络中使用中继，即一个向上游进行身份验证、并仅向您的 BunkerWeb 实例提供该文件的服务，然后将中继 URL 添加到 `BLACKLIST_IP_URLS`。HTTP Basic 选项以设备 ID 作为用户名、令牌作为密码，但这会把令牌保存在该设置中。订阅用户可在[订阅者门户](https://feeds.data-shield.eu/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs)中管理设备。

    **配置：** 指定多个列表，以空格分隔。例如：
    ```yaml
    BLACKLIST_COMMUNITY_LISTS: "ip:danmeuk-tor-exit ua:mitchellkrogza-bad-user-agents"
    ```

    !!! tip "社区与手动配置"
        社区黑名单提供了一种方便的方式来开始使用经过验证的黑名单源。您可以将它们与手动 URL 配置一起使用，以实现最大的灵活性。

=== "IP 地址"
    **这是做什么的：** 根据访问者的 IP 地址或网络阻止访问。

    | 设置                       | 默认值                                | 上下文    | 多个 | 描述                                                                    |
    | -------------------------- | ------------------------------------- | --------- | ---- | ----------------------------------------------------------------------- |
    | `BLACKLIST_IP`             |                                       | multisite | 否   | **IP 黑名单：** 要阻止的 IP 地址或网络（CIDR 表示法）列表，以空格分隔。 |
    | `BLACKLIST_IGNORE_IP`      |                                       | multisite | 否   | **IP 忽略列表：** 应绕过 IP 黑名单检查的 IP 地址或网络列表。            |
    | `BLACKLIST_IP_URLS`        | `https://www.dan.me.uk/torlist/?exit` | multisite | 否   | **IP 黑名单 URL：** 包含要阻止的 IP 地址或网络的 URL 列表，以空格分隔。 |
    | `BLACKLIST_IGNORE_IP_URLS` |                                       | multisite | 否   | **IP 忽略列表 URL：** 包含要忽略的 IP 地址或网络的 URL 列表。           |
    !!! info "列表格式"
        URL 列表可以包含每行一个条目（以 `#` 或 `;` 开头的行是注释，每行只读取第一个词）、CSV、JSON 文档或 JSON Lines。IP 列表中，逗号也用于分隔字段；JSON 列表会保留每个值为 IP 地址或网络的字符串。添加片段可筛选 JSON 列表的一部分：`#key` 保留 `key` 下的值，`#key=value` 保留 `key` 等于或包含 `value` 的对象，`&` 用于组合条件。例如：`https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`。URL 带有片段时只保留片段选中的内容；如果列表不是 JSON 格式，则不会保留任何内容。


    默认的 `BLACKLIST_IP_URLS` 设置包含一个提供**已知 Tor 出口节点列表**的 URL。这是恶意流量的常见来源，对于许多网站来说是一个很好的起点。

=== "反向 DNS"
    **这是做什么的：** 根据访问者的反向域名阻止访问。这对于根据其组织域名阻止已知的扫描器和爬虫非常有用。

    | 设置                         | 默认值                  | 上下文    | 多个 | 描述                                                                     |
    | ---------------------------- | ----------------------- | --------- | ---- | ------------------------------------------------------------------------ |
    | `BLACKLIST_RDNS`             | `.shodan.io .censys.io` | multisite | 否   | **rDNS 黑名单：** 要阻止的反向 DNS 后缀列表，以空格分隔。                |
    | `BLACKLIST_RDNS_GLOBAL`      | `yes`                   | multisite | 否   | **仅限 rDNS 全局：** 当设置为 `yes` 时，仅对全局 IP 地址执行 rDNS 检查。 |
    | `BLACKLIST_IGNORE_RDNS`      |                         | multisite | 否   | **rDNS 忽略列表：** 应绕过 rDNS 黑名单检查的反向 DNS 后缀列表。          |
    | `BLACKLIST_RDNS_URLS`        |                         | multisite | 否   | **rDNS 黑名单 URL：** 包含要阻止的反向 DNS 后缀的 URL 列表，以空格分隔。 |
    | `BLACKLIST_IGNORE_RDNS_URLS` |                         | multisite | 否   | **rDNS 忽略列表 URL：** 包含要忽略的反向 DNS 后缀的 URL 列表。           |

    默认的 `BLACKLIST_RDNS` 设置包括常见的扫描器域名，如 **Shodan** 和 **Censys**。这些通常被安全研究人员和扫描器用来识别易受攻击的网站。

    !!! info "正向确认反向 DNS (FCrDNS)"
        `BLACKLIST_IGNORE_RDNS` 后缀会经过正向确认：匹配的 PTR 主机名会被解析回一个 IP，只有当它与客户端 IP 匹配时，该绕过才会生效。无法通过正向确认的 PTR 会被视为可能的伪造，因此不会授予绕过。这可以防止控制自己 PTR 记录的攻击者将其设置为被忽略的后缀（例如 `.googlebot.com`）来跳过 rDNS 黑名单检查。

=== "ASN"
    **这是做什么的：** 阻止来自特定网络提供商的访问者。ASN 就像互联网的邮政编码——它们标识一个 IP 属于哪个提供商或组织。

    | 设置                        | 默认值 | 上下文    | 多个 | 描述                                                            |
    | --------------------------- | ------ | --------- | ---- | --------------------------------------------------------------- |
    | `BLACKLIST_ASN`             |        | multisite | 否   | **ASN 黑名单：** 要阻止的自治系统号列表，以空格分隔。           |
    | `BLACKLIST_IGNORE_ASN`      |        | multisite | 否   | **ASN 忽略列表：** 应绕过 ASN 黑名单检查的 ASN 列表。           |
    | `BLACKLIST_ASN_URLS`        |        | multisite | 否   | **ASN 黑名单 URL：** 包含要阻止的 ASN 的 URL 列表，以空格分隔。 |
    | `BLACKLIST_IGNORE_ASN_URLS` |        | multisite | 否   | **ASN 忽略列表 URL：** 包含要忽略的 ASN 的 URL 列表。           |

=== "用户代理"
    **这是做什么的：** 根据访问者声称使用的浏览器或工具来阻止访问。这对于诚实地表明自己身份的机器人（例如“ScannerBot”或“WebHarvestTool”）是有效的。

    | 设置                               | 默认值                                                                                                                         | 上下文    | 多个 | 描述                                                                           |
    | ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ | --------- | ---- | ------------------------------------------------------------------------------ |
    | `BLACKLIST_USER_AGENT`             |                                                                                                                                | multisite | 否   | **用户代理黑名单：** 要阻止的用户代理模式（PCRE 正则表达式）列表，以空格分隔。 |
    | `BLACKLIST_IGNORE_USER_AGENT`      |                                                                                                                                | multisite | 否   | **用户代理忽略列表：** 应绕过用户代理黑名单检查的用户代理模式列表。            |
    | `BLACKLIST_USER_AGENT_URLS`        | `https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list` | multisite | 否   | **用户代理黑名单 URL：** 包含要阻止的用户代理模式的 URL 列表。                 |
    | `BLACKLIST_IGNORE_USER_AGENT_URLS` |                                                                                                                                | multisite | 否   | **用户代理忽略列表 URL：** 包含要忽略的用户代理模式的 URL 列表。               |

    默认的 `BLACKLIST_USER_AGENT_URLS` 设置包含一个提供**已知恶意用户代理列表**的 URL。这些通常被恶意机器人和扫描器用来识别易受攻击的网站。

=== "URI"
    **这是做什么的：** 阻止对您网站上特定 URL 的请求。这对于阻止尝试访问管理页面、登录表单或其他可能成为攻击目标的敏感区域非常有用。

    | 设置                        | 默认值 | 上下文    | 多个 | 描述                                                                    |
    | --------------------------- | ------ | --------- | ---- | ----------------------------------------------------------------------- |
    | `BLACKLIST_URI`             |        | multisite | 否   | **URI 黑名单：** 要阻止的 URI 模式（PCRE 正则表达式）列表，以空格分隔。 |
    | `BLACKLIST_IGNORE_URI`      |        | multisite | 否   | **URI 忽略列表：** 应绕过 URI 黑名单检查的 URI 模式列表。               |
    | `BLACKLIST_URI_URLS`        |        | multisite | 否   | **URI 黑名单 URL：** 包含要阻止的 URI 模式的 URL 列表，以空格分隔。     |
    | `BLACKLIST_IGNORE_URI_URLS` |        | multisite | 否   | **URI 忽略列表 URL：** 包含要忽略的 URI 模式的 URL 列表。               |

=== "复合规则（AND）"
    **作用：** 同时满足多项条件。上面的平面列表使用 OR，任意一项匹配即可拒绝访客。规则使用 AND，只有所有条件都匹配才生效。这样可以阻止特定行为，而不封锁整个网络。

    | 设置 | 默认值 | 上下文 | 多个 | 描述 |
    | ---- | ------ | ------ | ---- | ---- |
    | `BLACKLIST_RULE` | | multisite | yes | **黑名单规则：** 条件以 ` AND ` 连接，必须全部匹配。 |

    条件使用字面量 ` AND ` 分隔：大写，左右各一个空格。语法为：

    ```
    <rule> := <term> ( " AND " <term> )*
    <term> := [ "NOT " ] <kind> ":" <value>
    <kind> := ip | country | asn | rdns | ua | uri
    ```

    `user_agent` 是 `ua` 的别名。`<value>` 可以是 `@office` 等资源组标记，按条件类型解析。规则使用数字后缀，例如 `BLACKLIST_RULE_1`、`BLACKLIST_RULE_2`。

    ```yaml
    USE_BLACKLIST: "yes"
    # a scraper, but only when it hits the expensive endpoint
    BLACKLIST_RULE_1: "ua:^ScrapyBot AND uri:^/search"
    # a hosting provider's ASN, except its own monitoring range
    BLACKLIST_RULE_2: "asn:64500 AND NOT ip:198.51.100.0/24"
    ```

    !!! warning "规则之间是 OR，单条规则内部是 AND"
        多条规则彼此之间，以及规则与平面列表之间都是 **OR**：匹配 `BLACKLIST_IP` 或任意一条规则即可拒绝。单条规则内的条件是 **AND**，必须全部匹配。把两个条件写成两条规则是 OR；把它们放进同一规则才是 AND。

    !!! info "限制"
        * 请求无法提供所需信息时，条件为 **unknown**；含未知条件的规则永不匹配，`NOT` 也不能改变这一点。stream 模式中 `ua:` 和 `uri:` 始终未知；没有 `User-Agent` 头时 `ua:` 也未知。GeoIP 数据库缺失或解析错误同样未知；私网客户端 IP 则不是未知：它确定没有 ASN，国家为 `local`，因此 `NOT asn:…` 可以合法匹配。
        * 含 `ua:` 或 `uri:` 的规则在 stream 服务中无法匹配。由于同一配置也可能服务 HTTP，不会拒绝该规则，但加载配置时会记录带规则名的警告。
        * 只含 `NOT` 的规则有效，但会匹配几乎所有请求；也会通过相同日志渠道警告。
        * 不支持转义语法。由于 ` AND ` 是分隔符，`ua:` 或 `uri:` 正则表达式不能包含任何大小写形式的 " and "；保存时会拒绝这样的规则。
        * `rdns:` 与平面 `BLACKLIST_RDNS` 一样，仅匹配 PTR 记录，不做正向确认。伪造 PTR 以进入拒绝列表不构成攻击；强制正向解析反而会让没有 A 记录的客户端绕过规则。灰名单和白名单则会正向确认。

    !!! info "忽略列表也作用于规则，但按类型限定"
        `BLACKLIST_IGNORE_*` 与平面列表使用相同的按类型豁免范围。`BLACKLIST_IGNORE_IP` 只有在规则含 `ip:` 条件时才豁免该规则；规则未检查的类型不会影响结果。

        例如 `BLACKLIST_RULE_1: "ip:203.0.113.0/24 AND country:CN"` 配合 `BLACKLIST_IGNORE_URI: "^/static"`，如果任意忽略项都能豁免规则，客户端只需请求 `/static` 就能绕过整个规则，因此不能这样处理。

        对应关系为 `ip:` ↔ `BLACKLIST_IGNORE_IP`、`rdns:` ↔ `BLACKLIST_IGNORE_RDNS`、`asn:` ↔ `BLACKLIST_IGNORE_ASN`、`ua:` ↔ `BLACKLIST_IGNORE_USER_AGENT`、`uri:` ↔ `BLACKLIST_IGNORE_URI`。`country:` 没有忽略列表，所以仅含国家条件的规则不能被豁免；需要例外时添加 `ip:` 或 `asn:` 条件。

=== "请求头"
    **功能说明：** 根据指定请求头拦截请求，或反过来豁免请求；按名称匹配，并可选地用 PCRE 正则匹配其值。忽略规则优先于任何黑名单命中，包括缓存的判定结果。

    | 设置                            | 默认值 | 上下文    | 多选 | 描述                                                                                    |
    | ------------------------------- | ------ | --------- | ---- | --------------------------------------------------------------------------------------- |
    | `BLACKLIST_HEADER_NAME`         |        | multisite | 是   | **请求头名称：** 使请求加入黑名单的请求头名称。成对编号：`_NAME_1` 与 `_VALUE_1` 配对。 |
    | `BLACKLIST_HEADER_VALUE`        |        | multisite | 是   | **请求头值：** 请求头值必须匹配的 PCRE 正则表达式。留空则仅检查该请求头是否存在。       |
    | `BLACKLIST_IGNORE_HEADER_NAME`  |        | multisite | 是   | **请求头名称：** 使请求绕过黑名单的请求头名称。成对编号：`_NAME_1` 与 `_VALUE_1` 配对。 |
    | `BLACKLIST_IGNORE_HEADER_VALUE` |        | multisite | 是   | **请求头值：** 请求头值必须匹配的 PCRE 正则表达式。留空则仅检查该请求头是否存在。       |

    !!! warning "请求头规则是共享密钥"
        任何客户端都能发送请求头，因此请求头规则是一种持有者令牌，而非网络层控制。请仅通过 HTTPS 提供，用 `^` 和 `$` 锚定正则（默认不锚定，`abc` 也会匹配 `xabcx`），并定期轮换其值。若 BunkerWeb 位于代理之后，该代理必须覆盖客户端自行发送的同名请求头。 这些规则仅适用于 HTTP：stream 服务不携带请求头，因此在那里不会有任何匹配。

!!! info "URL 格式支持"
    所有 `*_URLS` 设置都支持 HTTP/HTTPS URL 以及使用 `file:///` 前缀的本地文件路径。使用 `http://user:pass@url` 格式支持基本身份验证。

!!! tip "定期更新"
    任务每小时运行一次。`BLACKLIST_URLS_REFRESH_INTERVAL` 设置再次下载前 URL 缓存必须达到的最短时间（默认：`1h`）。对于每天最多允许下载一次的提供商，请使用 `24h`；设置为 `0` 则每次任务运行时都下载。缓存仍有效或下载失败时，会保留上次的有效条目。在此插件内，各服务共享 URL 缓存：最短的间隔可能触发下载，因此对于有下载频率限制的同一 URL，请在所有使用它的服务上设置相同的间隔。

### 示例配置

=== "基本的 IP 和用户代理保护"

    一个简单的配置，使用社区黑名单阻止已知的 Tor 出口节点和常见的恶意用户代理：

    ```yaml
    USE_BLACKLIST: "yes"
    BLACKLIST_COMMUNITY_LISTS: "ip:danmeuk-tor-exit ua:mitchellkrogza-bad-user-agents"
    ```

    或者，您可以使用手动 URL 配置：

    ```yaml
    USE_BLACKLIST: "yes"
    BLACKLIST_IP_URLS: "https://www.dan.me.uk/torlist/?exit"
    BLACKLIST_USER_AGENT_URLS: "https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list"
    ```

=== "带有自定义规则的高级保护"

    一个更全面的配置，带有自定义黑名单条目和例外情况：

    ```yaml
    USE_BLACKLIST: "yes"

    # 自定义黑名单条目
    BLACKLIST_IP: "192.168.1.100 203.0.113.0/24"
    BLACKLIST_RDNS: ".shodan.io .censys.io .scanner.com"
    BLACKLIST_ASN: "16509 14618"  # AWS 和 Amazon 的 ASN
    BLACKLIST_USER_AGENT: "(?:\b)SemrushBot(?:\b) (?:\b)AhrefsBot(?:\b)"
    BLACKLIST_URI: "^/wp-login\.php$ ^/administrator/"

    # 自定义忽略规则
    BLACKLIST_IGNORE_IP: "192.168.1.200 203.0.113.42"

    # 外部黑名单源
    BLACKLIST_IP_URLS: "https://www.dan.me.uk/torlist/?exit https://www.spamhaus.org/drop/drop.txt"
    BLACKLIST_USER_AGENT_URLS: "https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list"
    ```

=== "使用本地文件"

    使用本地文件作为黑名单的配置：

    ```yaml
    USE_BLACKLIST: "yes"
    BLACKLIST_IP_URLS: "file:///path/to/ip-blacklist.txt"
    BLACKLIST_RDNS_URLS: "file:///path/to/rdns-blacklist.txt"
    BLACKLIST_ASN_URLS: "file:///path/to/asn-blacklist.txt"
    BLACKLIST_USER_AGENT_URLS: "file:///path/to/user-agent-blacklist.txt"
    BLACKLIST_URI_URLS: "file:///path/to/uri-blacklist.txt"
    ```

### 使用本地列表文件

Whitelist、Greylist 和 Blacklist 插件提供的 `*_URLS` 设置共用同一个下载器。当你引用 `file:///` URL 时：

- 路径会在 **scheduler** 容器内解析（Docker 部署通常为 `bunkerweb-scheduler`）。请将文件挂载到该容器，并确保 scheduler 用户拥有读取权限。
- 每个文件都是 UTF-8 编码的纯文本，每行一个条目。空行会被忽略，注释行必须以 `#` 或 `;` 开头。不支持 `//` 注释。
- 各类列表的条目要求：
  - **IP 列表** 接受 IPv4/IPv6 地址或 CIDR 网段（例如 `192.0.2.10` 或 `2001:db8::/48`）。
  - **rDNS 列表** 需要没有空格的后缀（例如 `.search.msn.com`），并会自动转换为小写。
  - **ASN 列表** 可以仅包含编号（`32934`），或带 `AS` 前缀的编号（`AS15169`）。
  - **User-Agent 列表** 视为 PCRE 模式，整行（包括空格）都会保留。请把注释放在独立行，避免被当成模式。
  - **URI 列表** 必须以 `/` 开头，可以使用 `^`、`$` 等 PCRE 标记。

符合格式的示例文件：

```text
# /etc/bunkerweb/lists/ip-blacklist.txt
192.0.2.10
198.51.100.0/24

# /etc/bunkerweb/lists/ua-blacklist.txt
(?:^|\s)FriendlyScanner(?:\s|$)
TrustedMonitor/\d+\.\d+
```
