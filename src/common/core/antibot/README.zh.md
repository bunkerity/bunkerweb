攻击者通常使用自动化工具（机器人）来尝试利用您的网站。为了防止这种情况，BunkerWeb 包含一个“Antibot”功能，它会挑战用户以证明他们是人类。如果用户成功完成挑战，他们将被授予访问您网站的权限。此功能默认禁用。

**工作原理：**

1.  当用户访问您的网站时，BunkerWeb 会检查他们是否已经通过了 antibot 挑战。
2.  如果没有，用户将被重定向到一个挑战页面。
3.  用户必须完成挑战（例如，解决一个 CAPTCHA，运行 JavaScript）。
4.  如果挑战成功，用户将被重定向回他们最初试图访问的页面，并可以正常浏览您的网站。

### 如何使用

请按照以下步骤启用和配置 Antibot 功能：

1.  **选择一个挑战类型：** 决定使用哪种类型的 antibot 挑战（例如，[captcha](#__tabbed_3_3)、[hcaptcha](#__tabbed_3_5)、[capjs](#__tabbed_3_8)、[javascript](#__tabbed_3_2)）。
2.  **启用该功能：** 在您的 BunkerWeb 配置中将 `USE_ANTIBOT` 设置为您选择的挑战类型。
3.  **配置设置：** 根据需要调整其他 `ANTIBOT_*` 设置。对于 reCAPTCHA、hCaptcha 和 Turnstile，请在相应的服务上创建账户并获取 API 密钥。对于 mCaptcha 和 Cap.js，您可以自行托管提供程序，或使用托管服务，然后配置所需的站点密钥和密钥。
4.  **重要提示：** 确保 `ANTIBOT_URI` 是您网站上一个未被使用的唯一 URL。

!!! important "关于 `ANTIBOT_URI` 设置"
    确保 `ANTIBOT_URI` 是您网站上一个未被使用的唯一 URL。

!!! warning "集群环境中的会话配置"
    antibot 功能使用 cookie 来跟踪用户是否已完成挑战。如果您在集群环境中运行 BunkerWeb（多个 BunkerWeb 实例），您**必须**正确配置会话管理。这涉及在所有 BunkerWeb 实例中将 `SESSIONS_SECRET` 和 `SESSIONS_NAME` 设置设置为**相同的值**。如果您不这样做，用户可能会被反复提示完成 antibot 挑战。您可以在[此处](#sessions)找到有关会话配置的更多信息。

### 通用设置 {#通用设置}

以下设置在所有挑战机制中共享：

| 设置                   | 默认值       | 上下文    | 多个 | 描述                                                                                        |
| ---------------------- | ------------ | --------- | ---- | ------------------------------------------------------------------------------------------- |
| `ANTIBOT_URI`          | `/challenge` | multisite | 否   | **挑战 URL：** 用户将被重定向到以完成挑战的 URL。确保此 URL 未用于您网站上的任何其他内容。  |
| `ANTIBOT_TIME_RESOLVE` | `1m`         | multisite | 否   | **挑战时间限制：** 用户完成挑战的最长时间（以秒为单位）。此时间过后，将生成新的挑战。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `ANTIBOT_TIME_VALID`   | `1d`         | multisite | 否   | **挑战有效期：** 已完成的挑战的有效时间（以秒为单位）。此时间过后，用户将必须解决新的挑战。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `ANTIBOT_SUCCESS_URI`  |              | multisite | 否   | **成功后重定向 URL：** 用户成功解决挑战后重定向到的固定 URL，而不是他们最初请求的页面。留空则将用户返回其原始目标页面。 |

### 从挑战中排除流量

BunkerWeb 允许您指定某些用户、IP 或请求应完全绕过 antibot 挑战。这对于将受信任的服务、内部网络或应始终无需挑战即可访问的特定页面列入白名单非常有用：

| 设置                            | 默认值   | 上下文       | 多个  | 描述                                                                                  |
| ----------------------------- | ----- | --------- | --- | ----------------------------------------------------------------------------------- |
| `ANTIBOT_IGNORE_URI`          |       | multisite | 否   | **排除的 URL：** 应绕过挑战的以空格分隔的 URI 正则表达式模式列表。模式会匹配规范化后的路径，既可单独匹配，也可匹配路径后接 `?` 和查询字符串的形式。 |
| `ANTIBOT_INCLUDE_URI`          |       | multisite | 否   | **包含的 URL：** 仅对匹配这些以空格分隔的 PCRE 模式的 URI 发起挑战。留空表示所有 URI。匹配规范化路径，或路径后接 `?` 和查询字符串。`ANTIBOT_IGNORE_URI` 优先。 |
| `ANTIBOT_IGNORE_IP`           |       | multisite | 否   | **排除的 IP：** 应绕过挑战的以空格分隔的 IP 地址或 CIDR 范围列表。                                          |
| `ANTIBOT_IGNORE_RDNS`         |       | multisite | 否   | **排除的反向 DNS：** 应绕过挑战的以空格分隔的反向 DNS 后缀列表。                                             |
| `ANTIBOT_RDNS_GLOBAL`         | `yes` | multisite | 否   | **仅限全局 IP：** 如果设置为 `yes`，则仅对公共 IP 地址执行反向 DNS 检查。                                    |
| `ANTIBOT_IGNORE_ASN`          |       | multisite | 否   | **排除的 ASN：** 应绕过挑战的以空格分隔的 ASN 编号列表。                                                 |
| `ANTIBOT_IGNORE_USER_AGENT`   |       | multisite | 否   | **排除的用户代理：** 应绕过挑战的以空格分隔的用户代理正则表达式模式列表。                                             |
| `ANTIBOT_IGNORE_HEADER_NAME`  |       | multisite | 是   | **请求头名称：** 使请求绕过 antibot 挑战的请求头名称。成对编号：`_NAME_1` 与 `_VALUE_1` 配对。                   |
| `ANTIBOT_IGNORE_HEADER_VALUE` |       | multisite | 是   | **请求头值：** 请求头值必须匹配的 PCRE 正则表达式。留空则仅检查该请求头是否存在。                                      |
| `ANTIBOT_IGNORE_COUNTRY`      |       | multisite | 否   | **排除的国家：** 应绕过挑战的 ISO 3166-1 alpha-2 国家代码（用空格分隔）列表。                                 |
| `ANTIBOT_ONLY_COUNTRY`        |       | multisite | 否   | **仅挑战的国家：** 必须完成挑战的 ISO 3166-1 alpha-2 国家代码列表，其他国家将被跳过。                             |

!!! warning "请求头规则是共享密钥"
    任何客户端都能发送请求头，因此请求头规则是一种持有者令牌，而非网络层控制。请仅通过 HTTPS 提供，用 `^` 和 `$` 锚定正则（默认不锚定，`abc` 也会匹配 `xabcx`），并定期轮换其值。若 BunkerWeb 位于代理之后，该代理必须覆盖客户端自行发送的同名请求头。 这些规则仅适用于 HTTP：stream 服务不携带请求头，因此在那里不会有任何匹配。

!!! note "国家设置的行为"
      - 当同时设置 `ANTIBOT_IGNORE_COUNTRY` 和 `ANTIBOT_ONLY_COUNTRY` 时，忽略列表优先——同时出现在两个列表中的国家将绕过挑战。
      - 当设置了 `ANTIBOT_ONLY_COUNTRY` 且 IP 为私有或无法解析的地址时，由于无法确定国家代码，请求会绕过挑战。

!!! tip "在子域之间共享挑战状态"
    antibot 状态（包括 `turnstile`、`hcaptcha`、`recaptcha`、`mcaptcha`、`captcha`、`javascript` 和 `cookie`）会保存在 BunkerWeb 的[会话 Cookie](#sessions) 中。默认情况下，该 Cookie 仅作用于设置它的确切主机，因此用户如果在 `a.example.com` 上完成了挑战，在 `b.example.com` 上仍会再次被挑战。若要让同一可注册域名下的所有同级子域只需完成一次挑战，请为**每个相关服务器**将 [`SESSIONS_DOMAIN`](#sessions) 设置为父域名（例如 `example.com`）。`SESSIONS_DOMAIN` 是一项 multisite 设置，应按服务器分别配置，这样同一 BunkerWeb 实例上托管的无关租户就不会收到跨租户共享的 `Domain` 属性。

!!! warning "将忽略模式锚定在路径开头"
    `ANTIBOT_IGNORE_URI` 会匹配两次：先匹配规范化后的路径，再匹配该路径加上 `?` 和客户端发送的查询字符串。因此，没有锚定在开头的模式（例如 `\.css$` 或 `/static/`）可能命中精心构造的查询（`/login?a=x.css`、`/login?next=/static/`），从而绕过挑战。请以 `^` 开头，并用 `[^?]*` 防止模式越过路径部分：`^/static/` 或 `^[^?]*\.css$`。

**示例：**

- `ANTIBOT_INCLUDE_URI=^/search(/|$) ^/login(/|$)`
  仅对 `/search`、`/login` 及其子路径发起挑战；列表为空时涵盖所有 URI。模式默认不锚定，因此单独使用 `^/search` 也会匹配 `/searchengine`。

- `ANTIBOT_IGNORE_URI: "^/api/ ^/webhook/ ^/assets/"`
  这将从 antibot 挑战中排除所有以 `/api/`、`/webhook/` 或 `/assets/` 开头的 URI。

- `ANTIBOT_IGNORE_URI: "^/index[.]php[?]a=b&c=d$"`
  这将从 antibot 挑战中排除精确的 `/index.php?a=b&c=d` 请求。

- `ANTIBOT_IGNORE_IP: "192.168.1.0/24 10.0.0.1"`
  这将从 antibot 挑战中排除内部网络 `192.168.1.0/24` 和特定 IP `10.0.0.1`。

- `ANTIBOT_IGNORE_RDNS: ".googlebot.com .bingbot.com"`
  这将从 antibot 挑战中排除来自反向 DNS 以 `googlebot.com` 或 `bingbot.com` 结尾的主机的请求。

!!! info "正向确认的反向 DNS (FCrDNS)"
    `ANTIBOT_IGNORE_RDNS` 后缀会经过正向确认：将匹配的 PTR 主机名重新解析回一个 IP，只有当它与客户端 IP 匹配时才会绕过挑战。无法通过正向确认的 PTR 会被视为可能的伪造，此时挑战仍将被执行。这可以防止控制自己 PTR 记录的攻击者将其设置为被忽略的后缀（例如 `.googlebot.com`）来绕过挑战。

- `ANTIBOT_IGNORE_ASN: "15169 8075"`
  这将从 antibot 挑战中排除来自 ASN 15169 (Google) 和 ASN 8075 (Microsoft) 的请求。

- `ANTIBOT_IGNORE_USER_AGENT: "^Mozilla.+Chrome.+Safari"`
  这将从 antibot 挑战中排除用户代理与指定正则表达式模式匹配的请求。

- `ANTIBOT_IGNORE_COUNTRY: "US CA"`
  这将使来自美国或加拿大的访问者绕过 antibot 挑战。

- `ANTIBOT_ONLY_COUNTRY: "CN RU"`
  这将仅要求来自中国或俄罗斯的访问者完成挑战。来自其他国家（或私有 IP 范围）的请求将被跳过。

### 支持的挑战机制

=== "Cookie"

    Cookie 挑战是一种轻量级的机制，它依赖于在用户的浏览器中设置一个 cookie。当用户访问网站时，服务器会向客户端发送一个 cookie。在后续的请求中，服务器会检查这个 cookie 是否存在，以验证用户是否是合法的。这种方法对于基本的机器人防护简单有效，无需额外的用户交互。

    **工作原理：**

    1.  服务器生成一个唯一的 cookie 并将其发送给客户端。
    2.  客户端必须在后续的请求中返回该 cookie。
    3.  如果 cookie 缺失或无效，用户将被重定向到挑战页面。

    **配置设置：**

    | 设置          | 默认值 | 上下文    | 多个 | 描述                                                    |
    | ------------- | ------ | --------- | ---- | ------------------------------------------------------- |
    | `USE_ANTIBOT` | `no`   | multisite | no   | **启用 Antibot：** 设置为 `cookie` 以启用 Cookie 挑战。 |

    有关其他配置选项，请参阅[通用设置](#通用设置)。

=== "JavaScript"

    JavaScript 挑战要求客户端使用 JavaScript 解决一个计算任务。这种机制确保客户端启用了 JavaScript 并且可以执行所需的代码，这通常超出了大多数机器人的能力。

    **工作原理：**

    1.  服务器向客户端发送一个 JavaScript 脚本。
    2.  该脚本执行一个计算任务（例如，哈希）并将结果提交回服务器。
    3.  服务器验证结果以确认客户端的合法性。

    **主要特点：**

    -   该挑战为每个客户端动态生成一个独特的任务。
    -   计算任务涉及具有特定条件的哈希（例如，找到具有某个前缀的哈希）。

    挑战的成本由 `ANTIBOT_JAVASCRIPT_DIFFICULTY` 设置，单位是前导零比特数（16 到 28，默认 16）；每多一比特，平均求解时间翻倍。如果你使用 PRO 自定义 JavaScript 挑战页面，请在把此设置提高到默认值以上之前重新生成它们，否则它们仍会证明旧的、更低的难度，从而被拒绝。

    **配置设置：**

    | 设置                            | 默认值 | 上下文    | 多个 | 描述                                                            |
    | ------------------------------- | ------ | --------- | ---- | --------------------------------------------------------------- |
    | `USE_ANTIBOT`                    | `no`   | multisite | no   | **启用 Antibot：** 设置为 `javascript` 以启用 JavaScript 挑战。 |
    | `ANTIBOT_JAVASCRIPT_DIFFICULTY`  | `16`   | multisite | no   | **JavaScript 难度：** 工作量证明难度，单位为前导零比特数（16 到 28）。 |

    有关其他配置选项，请参阅[通用设置](#通用设置)。

=== "Captcha"

    Captcha 挑战是一种自制的机制，它可以在您的 BunkerWeb 环境中完全托管生成基于图像的挑战。它测试用户识别和解释随机字符的能力，确保在不依赖外部服务的情况下有效阻止自动化机器人。

    **工作原理：**

    1.  服务器生成一个包含随机字符的 CAPTCHA 图像。
    2.  用户必须将图像中显示的字符输入文本字段。
    3.  服务器根据生成的 CAPTCHA 验证用户的输入。

    **主要特点：**

    -   完全自托管，无需第三方 API。
    -   动态生成的挑战确保每个用户会话的唯一性。
    -   使用可自定义的字符集生成 CAPTCHA。

    **支持的字符：**

    CAPTCHA 系统支持以下字符类型：

    -   **字母：** 所有小写 (a-z) 和大写 (A-Z) 字母
    -   **数字：** 2, 3, 4, 5, 6, 7, 8, 9（不包括 0 和 1 以避免混淆）
    -   **特殊字符：** ```+-/=%"'&_(),.;:?!§`^ÄÖÜßäöüé''‚""„```

    要获取支持的完整字符集，请参阅用于 CAPTCHA 的字体的[字体字符映射](https://www.dafont.com/moms-typewriter.charmap?back=theme)。

    **配置设置：**

    | 设置                       | 默认值                                                 | 上下文    | 多个 | 描述                                                                                                                                                                 |
    | -------------------------- | ------------------------------------------------------ | --------- | ---- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`                                                   | multisite | no   | **启用 Antibot：** 设置为 `captcha` 以启用 Captcha 挑战。                                                                                                            |
    | `ANTIBOT_CAPTCHA_ALPHABET` | `abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ` | multisite | no   | **Captcha 字母表：** 用于生成 CAPTCHA 的字符字符串。支持的字符：所有字母 (a-z, A-Z)、数字 2-9（不包括 0 和 1）以及特殊字符：```+-/=%"'&_(),.;:?!§`^ÄÖÜßäöüé''‚""„``` |

    有关其他配置选项，请参阅[通用设置](#通用设置)。

=== "reCAPTCHA"

    启用后，reCAPTCHA 会在后台运行 (v3)，根据用户行为分配一个分数。低于配置阈值的分数将提示进一步验证或阻止请求。对于可见的挑战 (v2)，用户必须与 reCAPTCHA 小部件交互才能继续。

    现在有两种集成 reCAPTCHA 的方法：
    - 经典版本（站点/密钥，v2/v3 验证端点）
    - 使用 Google Cloud 的新版本（项目 ID + API 密钥）。经典版本仍然可用，可以通过 `ANTIBOT_RECAPTCHA_CLASSIC` 进行切换。

    对于经典版本，请从 [Google reCAPTCHA 管理控制台](https://www.google.com/recaptcha/admin)获取您的站点和密钥。
    对于新版本，请在您的 Google Cloud 项目中创建一个 reCAPTCHA 密钥，并使用项目 ID 和一个 API 密钥（请参阅 [Google Cloud reCAPTCHA 控制台](https://console.cloud.google.com/security/recaptcha)）。仍然需要一个站点密钥。

    **配置设置：**

    | 设置                           | 默认值 | 上下文    | 多个 | 描述                                                                     |
    | ------------------------------ | ------ | --------- | ---- | ------------------------------------------------------------------------ |
    | `USE_ANTIBOT`                  | `no`   | multisite | no   | 启用 antibot；设置为 `recaptcha` 以启用 reCAPTCHA。                      |
    | `ANTIBOT_RECAPTCHA_CLASSIC`    | `yes`  | multisite | no   | 使用经典 reCAPTCHA。设置为 `no` 以使用新的基于 Google Cloud 的版本。     |
    | `ANTIBOT_RECAPTCHA_SITEKEY`    |        | multisite | no   | reCAPTCHA 站点密钥。经典版和新版都需要。                                 |
    | `ANTIBOT_RECAPTCHA_SECRET`     |        | multisite | no   | reCAPTCHA 密钥。仅经典版需要。                                           |
    | `ANTIBOT_RECAPTCHA_PROJECT_ID` |        | multisite | no   | Google Cloud 项目 ID。仅新版需要。                                       |
    | `ANTIBOT_RECAPTCHA_API_KEY`    |        | multisite | no   | 用于调用 reCAPTCHA Enterprise API 的 Google Cloud API 密钥。仅新版需要。 |
    | `ANTIBOT_RECAPTCHA_JA3`        |        | multisite | no   | 可选的 JA3 TLS 指纹，包含在企业评估中。                                  |
    | `ANTIBOT_RECAPTCHA_JA4`        |        | multisite | no   | 可选的 JA4 TLS 指纹，包含在企业评估中。                                  |
    | `ANTIBOT_RECAPTCHA_SCORE`      | `0.7`  | multisite | no   | 通过所需的最低分数（适用于经典 v3 和新版本）。                           |

    有关其他配置选项，请参阅[通用设置](#通用设置)。

=== "hCaptcha"

    启用后，hCaptcha 提供了一个有效的 reCAPTCHA 替代方案，它通过验证用户交互而无需依赖评分机制。它用一个简单的交互式测试来挑战用户，以确认他们的合法性。

    要将 hCaptcha 与 BunkerWeb 集成，您必须从 hCaptcha 仪表板 [hCaptcha](https://www.hcaptcha.com) 获取必要的凭据。这些凭据包括一个站点密钥和一个密钥。

    **配置设置：**

    | 设置                       | 默认值 | 上下文    | 多个 | 描述                                                                 |
    | -------------------------- | ------ | --------- | ---- | -------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`   | multisite | no   | **启用 Antibot：** 设置为 `hcaptcha` 以启用 hCaptcha 挑战。          |
    | `ANTIBOT_HCAPTCHA_SITEKEY` |        | multisite | no   | **hCaptcha 站点密钥：** 您的 hCaptcha 站点密钥（从 hCaptcha 获取）。 |
    | `ANTIBOT_HCAPTCHA_SECRET`  |        | multisite | no   | **hCaptcha 密钥：** 您的 hCaptcha 密钥（从 hCaptcha 获取）。         |

    有关其他配置选项，请参阅[通用设置](#通用设置)。

=== "Turnstile"

    Turnstile 是一种现代、注重隐私的挑战机制，它利用 Cloudflare 的技术来检测和阻止自动化流量。它以一种无缝、后台的方式验证用户交互，为合法用户减少了摩擦，同时有效地阻止了机器人。

    要将 Turnstile 与 BunkerWeb 集成，请确保您从 [Cloudflare Turnstile](https://www.cloudflare.com/turnstile) 获取了必要的凭据。

    **配置设置：**

    | 设置                        | 默认值 | 上下文    | 多个 | 描述                                                                     |
    | --------------------------- | ------ | --------- | ---- | ------------------------------------------------------------------------ |
    | `USE_ANTIBOT`               | `no`   | multisite | no   | **启用 Antibot：** 设置为 `turnstile` 以启用 Turnstile 挑战。            |
    | `ANTIBOT_TURNSTILE_SITEKEY` |        | multisite | no   | **Turnstile 站点密钥：** 您的 Turnstile 站点密钥（从 Cloudflare 获取）。 |
    | `ANTIBOT_TURNSTILE_SECRET`  |        | multisite | no   | **Turnstile 密钥：** 您的 Turnstile 密钥（从 Cloudflare 获取）。         |

    有关其他配置选项，请参阅[通用设置](#通用设置)。

=== "mCaptcha"

    mCaptcha 是一种替代的 CAPTCHA 挑战机制，它通过呈现一个与其他 antibot 解决方案类似的交互式测试来验证用户的合法性。启用后，它会用 mCaptcha 提供的 CAPTCHA 来挑战用户，确保只有真正的用户才能绕过自动安全检查。

    mCaptcha 的设计考虑了隐私。它完全符合 GDPR，确保挑战过程中涉及的所有用户数据都遵守严格的数据保护标准。此外，mCaptcha 提供了自托管的灵活性，允许组织完全控制其数据和基础设施。这种自托管能力不仅增强了隐私，还优化了性能和定制，以适应特定的部署需求。

    要将 mCaptcha 与 BunkerWeb 集成，您必须从 [mCaptcha](https://mcaptcha.org/) 平台或您自己的提供商那里获取必要的凭据。这些凭据包括用于验证的站点密钥和密钥。

    **配置设置：**

    | 设置                       | 默认值                      | 上下文    | 多个 | 描述                                                                 |
    | -------------------------- | --------------------------- | --------- | ---- | -------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`                        | multisite | no   | **启用 Antibot：** 设置为 `mcaptcha` 以启用 mCaptcha 挑战。          |
    | `ANTIBOT_MCAPTCHA_SITEKEY` |                             | multisite | no   | **mCaptcha 站点密钥：** 您的 mCaptcha 站点密钥（从 mCaptcha 获取）。 |
    | `ANTIBOT_MCAPTCHA_SECRET`  |                             | multisite | no   | **mCaptcha 密钥：** 您的 mCaptcha 密钥（从 mCaptcha 获取）。         |
    | `ANTIBOT_MCAPTCHA_URL`     | `https://demo.mcaptcha.org` | multisite | no   | **mCaptcha 域：** 用于 mCaptcha 挑战的域。                           |

    有关其他配置选项，请参阅[通用设置](#通用设置)。

=== "Cap.js"

    [Cap.js](https://capjs.js.org/) 是一种自托管、开源、注重隐私的工作量证明 CAPTCHA。它不把验证交给第三方服务，而是由您自己运行 Cap.js 服务器，BunkerWeb 会向该服务器验证令牌。

    前端 URL 是浏览器可访问并用于加载小组件的端点。如果 BunkerWeb 可以通过内部地址访问 Cap.js 服务器，请将后端 URL 设置为该内部端点；否则保持为空，BunkerWeb 会使用前端 URL 进行 `/siteverify`。

    **配置设置：**

    | 设置                         | 默认值 | 上下文    | 多个 | 描述                                                                                                     |
    | ---------------------------- | ------ | --------- | ---- | -------------------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`                | `no`   | multisite | no   | **启用 Antibot：** 设置为 `capjs` 以启用 Cap.js 挑战。                                                   |
    | `ANTIBOT_CAPJS_FRONTEND_URL` |        | multisite | no   | **Cap.js 前端 URL：** 浏览器可访问的 Cap.js 服务器 URL，用于加载小组件。                                  |
    | `ANTIBOT_CAPJS_BACKEND_URL`  |        | multisite | no   | **Cap.js 后端 URL：** BunkerWeb 用于 `/siteverify` 的可选内部 URL；如果为空，则回退到前端 URL。           |
    | `ANTIBOT_CAPJS_SITEKEY`      |        | multisite | no   | **Cap.js 站点密钥：** Cap.js 挑战的站点密钥。                                                            |
    | `ANTIBOT_CAPJS_SECRET`       |        | multisite | no   | **Cap.js 密钥：** BunkerWeb 用于验证 Cap.js 令牌的密钥。                                                  |

    !!! note "运行要求"
        - 在生产环境中为 `ANTIBOT_CAPJS_FRONTEND_URL` 使用 HTTPS。浏览器 worker 需要在安全上下文中使用 `crypto.subtle`，HTTPS 也能防止小组件加载过程中的 MITM 篡改。
        - 在 Cap.js 站点密钥上配置 CORS，以允许受保护的来源。
        - 将 `ANTIBOT_CAPJS_FRONTEND_URL` 和 `ANTIBOT_CAPJS_BACKEND_URL` 都设置为仅 origin：scheme、host 和可选端口，不包含路径。
        - 请使用 Cap.js 小组件 **0.1.48 或更高版本**。BunkerWeb 下发严格的基于 nonce 的 CSP；较旧的小组件会破坏 instrumentation 挑战，因为隔离 `srcdoc` iframe 内注入的内联 `<script>` 不会传递 nonce。如果您自托管 `tiago2/cap`，请固定到较新的标签（如 `tiago2/cap:3.1.2` 或更高），或将 `WIDGET_VERSION` 设置为 `0.1.48` 或更高。
        - Cap.js **instrumentation 挑战**（默认开启）通过 `eval` 执行服务器提供的 JavaScript，nonce 无法对其授权。BunkerWeb 在同源隔离 iframe 中运行小组件，由该 iframe 携带所需的 `'unsafe-eval'`，因此主挑战页面保持严格的、无 `eval` 的 CSP——无需任何配置。

    有关其他配置选项，请参阅[通用设置](#通用设置)。

=== "ALTCHA"

    ALTCHA 提供工作量证明挑战。请在您控制的 HTTPS 源（例如 `https://altcha.example.com`）上托管浏览器组件和挑战端点，并运行自己的验证服务。将 [官方 npm 包 `altcha@2.2.4`](https://www.npmjs.com/package/altcha/v/2.2.4) 中的 `dist/altcha.js` 原样部署为 `/assets/altcha.min.js` 上的 JavaScript 模块。框架会检查模块的完整性。通过 `GET /v1/challenge?apiKey=<sitekey>` 提供标准 v1 SHA 挑战，省略 `X-Altcha-Config` 覆盖项。在模块和挑战端点的 CORS 策略中允许受保护站点的 HTTPS 源，并将挑战及挑战页面排除在反向代理或 CDN 的共享缓存之外。

    浏览器访问的 HTTPS 源和所有 HTTPS 验证服务都必须使用 DNS 主机名。将 `ANTIBOT_ALTCHA_BACKEND_URL` 留空即可使用前端进行验证。内部 HTTP 验证服务可以使用 IP 地址。

    | 设置                          | 默认值 | 上下文    | 多个 | 描述                                  |
    | ----------------------------- | ------ | --------- | ---- | ------------------------------------- |
    | `USE_ANTIBOT`                 | `no`   | multisite | 否   | 设为 `altcha` 以启用此挑战。          |
    | `ANTIBOT_ALTCHA_FRONTEND_URL` |        | multisite | 否   | 提供浏览器组件和挑战端点的 HTTPS 源。 |
    | `ANTIBOT_ALTCHA_BACKEND_URL`  |        | multisite | 否   | 验证服务的内部源。留空时使用前端源。  |
    | `ANTIBOT_ALTCHA_SITEKEY`      |        | multisite | 否   | 发送到挑战端点的公开站点密钥。        |
    | `ANTIBOT_ALTCHA_SECRET`       |        | multisite | 否   | 验证请求所需的服务端密钥。            |

    两个 URL 都只填写源，即协议、主机和可选端口。验证端点应仅供 BunkerWeb 访问，即使它与前端共用同一个源。组件在受保护站点的隔离框架中运行。

    挑战表单向 BunkerWeb 提交 `altcha` 和 `next`。BunkerWeb 向 `POST /v1/verify/signature` 发送 JSON，字段为 `"payload"`（表单中的 `altcha` 值）和 `"secret"`。只有响应为 HTTP 200，且 JSON 对象中包含 `"verified": true` 和与配置的站点密钥完全一致的 `"apiKey"` 字符串时，BunkerWeb 才接受验证结果。验证服务必须验证证明及其站点绑定，检查有效期，并确保每份证明只能在所有副本间原子地使用一次。

    免费的开源 ALTCHA 组件和 SDK 可与运营方提供的、实现此 v1 接口约定的验证服务搭配使用。Sentinel 是独立的付费自托管产品。部署前请确认具体的 Sentinel 版本符合上述接口约定。[ALTCHA 许可与产品对比](https://altcha.org/docs/open-source-vs-paid/)

    **使用 Helm 和 Kubernetes Ingress**

    对于 BunkerWeb 已发现的 `app.example.com` 服务，请先配置服务端密钥。在调度器所在的命名空间创建名为 `altcha-app` 的 Secret，键名为 `secret`。在以下 Helm values 中引用它。`app.example.com_` 前缀将此设置限定在该服务。

    ```yaml
    scheduler:
      extraEnvs:
        - name: app.example.com_ANTIBOT_ALTCHA_SECRET
          valueFrom:
            secretKeyRef:
              name: altcha-app
              key: secret
    ```

    将以下注解添加到现有 Ingress。为每个服务配置独立的站点密钥及其对应的服务端密钥。在此处设置前后端源和站点密钥，服务端密钥使用上面的 Secret 引用。

    ```yaml
    metadata:
      annotations:
        bunkerweb.io/USE_ANTIBOT: "altcha"
        bunkerweb.io/ANTIBOT_ALTCHA_FRONTEND_URL: "https://altcha.example.com"
        bunkerweb.io/ANTIBOT_ALTCHA_BACKEND_URL: "https://altcha-verifier.example.com"
        bunkerweb.io/ANTIBOT_ALTCHA_SITEKEY: "app-site-key"
    ```

    回滚时，在 Ingress 中恢复之前的 `USE_ANTIBOT` 值及相应设置。等待 BunkerWeb 应用变更，并验证之前的提供方能完成挑战。随后删除不再使用的 ALTCHA 设置和 Secret 引用。

### 示例配置

=== "Cookie 挑战"

    启用 Cookie 挑战的示例配置：

    ```yaml
    USE_ANTIBOT: "cookie"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "JavaScript 挑战"

    启用 JavaScript 挑战的示例配置：

    ```yaml
    USE_ANTIBOT: "javascript"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Captcha 挑战"

    启用 Captcha 挑战的示例配置：

    ```yaml
    USE_ANTIBOT: "captcha"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ANTIBOT_CAPTCHA_ALPHABET: "23456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    ```

    注意：上面的示例使用了数字 2-9 和所有字母，这是 CAPTCHA 挑战最常用的字符。您可以根据需要自定义字母表以包含特殊字符。

=== "reCAPTCHA 经典版"

    经典 reCAPTCHA（站点/密钥）的示例配置：

    ```yaml
    USE_ANTIBOT: "recaptcha"
    ANTIBOT_RECAPTCHA_CLASSIC: "yes"
    ANTIBOT_RECAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_RECAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_RECAPTCHA_SCORE: "0.7"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "reCAPTCHA (新)"

    新的基于 Google Cloud 的 reCAPTCHA（项目 ID + API 密钥）的示例配置：

    ```yaml
    USE_ANTIBOT: "recaptcha"
    ANTIBOT_RECAPTCHA_CLASSIC: "no"
    ANTIBOT_RECAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_RECAPTCHA_PROJECT_ID: "your-gcp-project-id"
    ANTIBOT_RECAPTCHA_API_KEY: "your-gcp-api-key"
    # 可选的指纹以改善企业评估
    # ANTIBOT_RECAPTCHA_JA3: "<ja3-fingerprint>"
    # ANTIBOT_RECAPTCHA_JA4: "<ja4-fingerprint>"
    ANTIBOT_RECAPTCHA_SCORE: "0.7"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "hCaptcha 挑战"

    启用 hCaptcha 挑战的示例配置：

    ```yaml
    USE_ANTIBOT: "hcaptcha"
    ANTIBOT_HCAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_HCAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Turnstile 挑战"

    启用 Turnstile 挑战的示例配置：

    ```yaml
    USE_ANTIBOT: "turnstile"
    ANTIBOT_TURNSTILE_SITEKEY: "your-site-key"
    ANTIBOT_TURNSTILE_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "mCaptcha 挑战"

    启用 mCaptcha 挑战的示例配置：

    ```yaml
    USE_ANTIBOT: "mcaptcha"
    ANTIBOT_MCAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_MCAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_MCAPTCHA_URL: "https://demo.mcaptcha.org"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Cap.js 挑战"

    启用 Cap.js 挑战的示例配置：

    ```yaml
    USE_ANTIBOT: "capjs"
    ANTIBOT_CAPJS_FRONTEND_URL: "https://cap.example.com"
    ANTIBOT_CAPJS_BACKEND_URL: "http://cap-server:3000"
    ANTIBOT_CAPJS_SITEKEY: "your-site-key"
    ANTIBOT_CAPJS_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```
