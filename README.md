<p align="center"><img src="https://cdn.jsdelivr.net/gh/Hayston1001/astrbot_plugin_minecraft_motd@main/logo.png?v=2" width="96" alt="logo"></p>

# MC 服务器状态查询

[![AstrBot 市场下载](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fcloud.astrbot.app%2Fapi%2Fv1%2Fmarket%2Fplugins%2Fhayston1001-astrbot-plugin-minecraft-motd-21a7b3c7bf5646d7&query=%24.data.downloads&label=AstrBot%20%E5%B8%82%E5%9C%BA%E4%B8%8B%E8%BD%BD&color=2ea44f&style=flat-square&cacheSeconds=3600)](https://cloud.astrbot.app/plugin/Hayston1001/astrbot_plugin_minecraft_motd)
[![AstrBot](https://img.shields.io/badge/AstrBot-%3E%3D4.17.0-24292f?style=flat-square)](https://github.com/AstrBotDevs/AstrBot)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-3DA639?style=flat-square)](LICENSE)

AstrBot 插件, 查询 Minecraft Java / 基岩版服务器状态, 输出像素风图片卡片或纯文本.

> [!TIP]
> 如果这个插件对你有帮助, 欢迎点个 [star](https://github.com/Hayston1001/astrbot_plugin_minecraft_motd).

<!-- 随图片同步更新 cache buster ?v=版本 -->
![Java 版查询效果](https://cdn.jsdelivr.net/gh/Hayston1001/astrbot_plugin_minecraft_motd@main/assets/preview_java.png?v=2)
![基岩版查询效果](https://cdn.jsdelivr.net/gh/Hayston1001/astrbot_plugin_minecraft_motd@main/assets/preview_bedrock.png?v=2)
![代理查询效果](https://cdn.jsdelivr.net/gh/Hayston1001/astrbot_plugin_minecraft_motd@main/assets/preview_proxy.png?v=2)

## 功能

- Java / 基岩版查询, 自动解析 SRV(使用默认端口 25565 时), 自动适配 RakNet 与 NetherNet
- 兼容 ViaVersion 多版本和 Velocity / BungeeCord 代理, 可查询代理子服
- 图片卡片: 像素风 MOTD, 服务器图标, 在线玩家头像, 查询延迟
- 还原 MOTD 颜色码, 格式码和 JSON 组件
- 自定义关键词, 可按群设置默认服务器和关键词
- 直连失败可回退 mcstatus.io API(带连接 ID 的地址除外)
- 头像和图标本地缓存, 后台刷新, 查询不等待下载
- 会话白名单, 配置指令仅管理员可用

## 安装

1. 在 AstrBot 官方插件市场搜索 "Minecraft 服务器 motd 查询" 安装.
2. 或在 WebUI 插件页选择从文件安装本仓库的 zip.

> [!WARNING]
> 从 zip 安装后无法自动检测更新. 在插件卡片右下角菜单选择"更换插件源" → "默认插件源"即可恢复.

## 配置

在 WebUI 插件配置页设置, 也可编辑 `data/config/astrbot_plugin_minecraft_motd_config.json`.

| 配置项 | 说明 |
|--------|------|
| `default_java_server` / `default_bedrock_server` | Java / 基岩默认查询地址, 可带端口 (默认 25565 / 19132). Java 地址可带连接 ID (`?_id=ID` 或 `ID@host`) |
| `enable_group_defaults` | 启用按群配置 |
| `keyword_routes` | 全局关键词列表, 仅关闭按群配置时使用 |
| `query_type` | `normal` 查单个服务器; `proxy` 查代理及其子服, 仅影响 Java |
| `proxy_query_method` | `velostat` 或 `direct` |
| `velostat_api_url` | velostat API 地址, 如 `http://IP:8080` |
| `sub_servers` | 子服列表, 如 `lobby:host:port,survival:host:port`; 需要连接 ID 时在端口后加 `?_id=ID` |
| `enable_all_sessions` / `enabled_sessions` | 会话白名单, 仅在关闭按群配置时生效 |
| `use_api` | Java 直连失败后回退 mcstatus.io |
| `query_timeout` | 单次查询总超时(秒) |
| `output_mode` | `image` 图片卡片或 `text` 纯文本 |
| `card_height_mode` | `auto` 随内容自适应; `fixed` 固定 720px |
| `show_server_icon` / `show_player_list` / `show_latency` | 显示图标 / 玩家列表 / 查询延迟 |
| `prefetch_avatars` / `avatar_cache_ttl` / `avatar_neg_cache_ttl` | 头像本地缓存, 刷新周期(小时), 失败负缓存(分钟) |

图片发送失败会自动改发文本.

### 按群配置

启用 `enable_group_defaults` 后, 在插件卡片的 "MOTD 按群配置页" 为每个群设置 Java / 基岩默认地址和关键词.

- 每个群只响应本群关键词; 私聊和未配置关键词的群不触发查询.
- 关键词不指定地址时, 查询本群对应类型的默认地址.
- 会话白名单在此模式下隐藏且不生效, 关闭后恢复.

关闭按群配置时, 使用 `keyword_routes` 中的全局关键词和全局默认地址.

### 代理查询

- **velostat**: 在 Velocity 上安装 [velostat](https://modrinth.com/plugin/velostat), 把 `velostat_api_url` 指向它的 HTTP API.
- **子服直连**: 在 `sub_servers` 中逐个填写子服地址, 用于 BungeeCord 或没有 velostat 的场景.

查询地址按以下顺序选择: 消息中指定的地址 > 关键词指定的地址 > 默认地址.

Java 服务器启用 26.4 的 `allowed-connection-ids` 时, 地址需带连接 ID: `host?_id=ID`, 或简写 `ID@host`, 例如 `motd example.com?_id=abc123`. 子服配置可写 `lobby:host:port?_id=ID`.

## 使用

默认关键词:

| 关键词 | 说明 |
|--------|------|
| `motd` | 查询 Java 默认服 |
| `motd <地址[:端口]>` | 查询指定 Java 服, 默认端口 25565 |
| `motd-bedrock` / `motdb` | 查询基岩默认服 |
| `motd-bedrock <地址[:端口]>` / `motdb <地址[:端口]>` | 查询指定基岩服, 默认端口 19132 |

关键词前可加 `/`. 也可以在关键词后加空格和地址, 临时查询其他服务器.

在 "关键词列表" 中可添加自定义关键词:

- 每条可填多个词, 每项一个, 不带空格或斜杠.
- 选择 Java 或基岩类型; 不指定地址时查询对应类型的默认服.
- 同一范围重复配置同一个词时, 以第一条有效配置为准.

### 管理员指令

| 指令 | 说明 |
|------|------|
| `/motdconfig default <地址:端口>` | 关闭按群配置时设置 Java 默认服 |
| `/motdconfig get` | 查看当前配置; 按群配置下显示本群默认地址 |
| `/motdr` | 清空头像和图标缓存, 下次查询重新下载 |

> [!NOTE]
> 配置指令仅管理员可用.

### QQ 官方机器人

群里无需 @机器人 即可查询, 需要在手机 QQ 的群设置中开启「机器人主动在群聊内发言」, 并把消息范围设为「获取群内全部消息」.

Webhook 接入还需在 QQ 开放平台勾选 `GROUP_MESSAGE_CREATE` 群事件. 图片固定为 png 格式.

## 常见问题

### 发送 `motd` 没有反应

- 查看日志中是否有 `[MOTD]` 输出, 确认插件已加载.
- 确认已设置对应类型的默认地址, 或关键词指定了查询地址.
- 关闭按群配置时, 检查会话白名单; 启用时, 检查该群的关键词和默认地址.
- QQ 官方机器人检查群设置和 Webhook 事件订阅.

### 版本显示为多版本范围或异常

插件会自动识别 Velocity / BungeeCord 等代理以及 `supportedVersions`, 无需配置. 显示仍异常时, 将日志级别设为 DEBUG, 把 `[MOTD]` 相关的版本解析日志、服务器地址和所用代理发给作者.

### 代理查询失败

- velostat: 确认插件已安装运行, API 地址可访问: `curl http://代理IP:8080/status`.
- 子服直连: 确认地址格式为 `名称:host:port`, 需要连接 ID 时写 `名称:host:port?_id=ID`, 且子服端口可访问.

### 查询超时或连接被拒绝

- 检查服务器地址和端口.
- 保持 `use_api` 开启, Java 直连失败时会回退 API.
- 适当增大 `query_timeout`.

### 头像或图标不显示

- 新玩家头像首次在后台下载, 下次查询生效; `/motdr` 可清空缓存立即重新下载.
- 离线玩家和从未获取成功的头像显示占位块.
- 不需要头像可关闭 `prefetch_avatars` 或 `show_player_list`.
- 服务器图标沿用最后一次成功获取的值, 关闭 `show_server_icon` 可隐藏.

## 日志

日志以 `[MOTD]` 开头. INFO 记录查询开始与结果, DEBUG 记录诊断细节, WARNING 和 ERROR 记录降级与失败. 排查时在 AstrBot WebUI 的「系统设置 → 常规 → 日志」中把级别设为 `DEBUG`.

## 许可证

[MIT](LICENSE)