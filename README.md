<p align="center"><img src="https://cdn.jsdelivr.net/gh/Hayston1001/astrbot_plugin_minecraft_motd@main/logo.png?v=2" width="96" alt="logo"></p>

# MC 服务器状态查询(AstrBot MOTD 查询插件)

默认直连查询; 支持图片渲染/文本输出; 支持 Java/基岩; 兼容 ViaVersion; 支持代理子服查询

> [!TIP]
> 如果你喜欢此插件, 请给我 [star](https://github.com/Hayston1001/astrbot_plugin_minecraft_motd)

<!-- 随图片同步更新cache buster ?v=版本 -->
![插件输出图片效果预览图1](https://cdn.jsdelivr.net/gh/Hayston1001/astrbot_plugin_minecraft_motd@main/assets/preview_java.png?v=2)
![插件输出图片效果预览图2](https://cdn.jsdelivr.net/gh/Hayston1001/astrbot_plugin_minecraft_motd@main/assets/preview_bedrock.png?v=2)
![插件输出图片效果预览图3](https://cdn.jsdelivr.net/gh/Hayston1001/astrbot_plugin_minecraft_motd@main/assets/preview_proxy.png?v=2)

## 功能特性

- **按群配置**: 每个群可单独设置默认服务器和查询关键词(v3.6+)
- **自定义触发词**: 支持中文和多个关键词, 可指定查询其他服务器(v3.6+)
- **直连查询**: 支持失败回退 API 查询
- **支持 SRV**: 直连查询自动解析 SRV 记录(与原版客户端行为一致), 显式指定端口时不查询 SRV(v2.4+)
- **像素风卡片**: 泥土纹理背景 + MC GUI 浮雕面板 + 物品栏格子槽 + XP 条式玩家进度条(v2+)
- **MOTD 还原**: 支持颜色码/格式码/JSON 组件树(v2+)
- **服务器图标**: 无图标时显示像素占位块(v2+)
- **在线玩家头像列表**: 展示最多 8 名在线玩家的头像与昵称(v2+)
- **双平台支持**: 同时支持 Java 版和基岩版服务器查询; 基岩版兼容传统 RakNet 与 26.50+ 的 NetherNet 传输(v3.5.1+)
- **ViaVersion 兼容**: 正确识别 ViaVersion 多版本(`send-supported-versions: true`)(v3+)
- **代理服务器查询**: 支持查询 Velocity 代理及其子服状态
- **默认服务器**: Java 版和基岩版可分别设置默认查询地址, 也可按群覆盖(v3.6+)
- **头像/图标磁盘缓存**: 头像后台静默刷新, 查询零等待, 刷新失败自动沿用旧缓存. `/motdr` 立即刷新(v2.1+)
- **离线玩家识别**: 自动识别离线玩家 UUID 并跳过头像下载(v2.2+)
- **会话控制**: 可设置对哪些群聊/私聊生效
- **管理员权限**: 插件配置仅管理员可修改
- **完善报错**: 详细的错误提示和帮助信息

## QQ 官方机器人使用前提

在 QQ 官方机器人(bot.q.qq.com)的群里使用无需 @机器人的查询指令, 需要在 **手机 QQ 群设置** 中：

1. 开启「**机器人主动在群聊内发言**」
2. 消息范围设置为「**获取群内全部消息**」(否则仅 @机器人 可触发)

使用 Webhook 接入时, 还需在 QQ 开放平台的回调配置中勾选 `GROUP_MESSAGE_CREATE` 群事件。

> [!NOTE]
> 图片卡片经 AstrBot 图床以公网 URL 发送, QQ 官方平台仅支持 png/jpg 格式, 本插件固定输出 png, 无需额外配置. 

## ViaVersion 兼容性

| 服务器形态 | 上报内容 | 插件显示 |
|------|----------|----------|
| Velocity / BungeeCord / Waterfall 代理 | 版本名自带范围 | 版本范围 |
| ping 响应携带 `supportedVersions` | 协议号数组 | 版本范围 |
| 版本名自带范围/列举 | 版本名即范围 | 解析为版本区间 |
| 协议号 `-1/0`(部分代理/网关) | 识别为多版本模式 | 正确显示 |

显示版本范围的场景: 

1. `plugins/ViaVersion/config.yml` 设置 `send-supported-versions: true`
2. 使用 Velocity/BungeeCord 代理

## 代理服务器查询(v1.6+)

支持查询 Velocity/BungeeCord 代理服务器及其子服状态. 

### 查询模式

| 模式 | 说明 | 适用场景 |
|------|------|----------|
| **普通查询** | 直接查询单个服务器 | 非代理服务器 |
| **代理服务器查询** | 查询代理及其子服 | Velocity/BungeeCord 代理 |

### 代理查询方式

| 方式 | 说明 | 支持的代理 |
|------|------|-----------|
| **velostat** | 通过 velostat 插件 HTTP API 查询 | 仅 Velocity |
| **子服直连** | 手动配置子服地址分别查询 | Velocity/BungeeCord |

### 使用 velostat 模式(推荐)

1. 在 Velocity 代理上安装 [velostat](https://modrinth.com/plugin/velostat) 插件
2. 配置插件：
   - 查询类型：代理服务器查询
   - 代理查询方式：通过 velostat 插件查询
   - velostat API 地址：`http://代理IP:8080`

### 使用子服直连模式

适用于：
- BungeeCord 代理(无 velostat 插件支持)
- 子服端口对外暴露的场景

配置：
- 查询类型：代理服务器查询
- 代理查询方式：子服直连查询
- 子服地址列表：`lobby:127.0.0.1:25566,survival:127.0.0.1:25567`

> [!NOTE]
> BungeeCord 目前没有类似 velostat 的 HTTP API 插件, 只能使用子服直连模式. 

## 安装方法

### 方法一: 在官方插件市场中搜索 "Minecraft 服务器 motd 查询"

### 方法二: 在本仓库下载插件 zip 文件, 在 WebUI 中选择从文件安装插件

> [!WARNING]
> 使用`方法二`会导致无法自动检测更新! 解决方法: 已安装的插件卡片 → 右下角三个点 → 更换插件源 → 默认插件源 → 使用该插件源

## 配置方法

### 1. 在 WebUI 中配置

| 配置项 | 说明 | 建议值 |
|--------|------|--------|
| `default_java_server` | Java 默认查询地址 | `n.rainplay.cn:46861` |
| `default_bedrock_server` | 基岩默认查询地址 | `mc.example.com:19132` |
| `enable_group_defaults` | 启用按群配置 | `false` |
| `group_default_servers` | 群配置列表, 设置各群的默认服及关键词 | `[]` |
| `keyword_routes` | 关键词列表(关闭按群配置时使用). 每条可配置多个词, 并选择查默认服或指定服务器 | `motd`, `motd-bedrock`, `motdb` |
| `query_type` | 查询类型 | `normal` |
| `proxy_query_method` | 代理查询方式 | `velostat` |
| `velostat_api_url` | velostat API 地址 | `http://代理IP:8080` |
| `sub_servers` | 子服地址列表 | `lobby:host:port,survival:host:port` |
| `enable_all_sessions` | 关闭后只允许白名单内的会话查询. 启用按群配置时此项隐藏不生效 | true |
| `enabled_sessions` | 只允许名单内的会话查询. 从 AstrBot 已识别的会话中选择, 也可手动填写完整会话 ID | `[]` |
| `use_api` | Java 版直连失败后回退调用 mcstatus.io API | true |
| `output_mode` | 输出模式: `image` 渲染像素风图片卡片 / `text` 纯文本(跳过渲染与头像预取, 几乎零开销) | `image` |
| `card_height_mode` | 卡片高度: `auto` 随内容自适应(紧凑无留白) / `fixed` 固定高度 720px(玩家少时补白, 尺寸统一) | `auto` |
| `show_server_icon` | 显示服务器图标 | true |
| `show_player_list` | 显示在线玩家列表 | true |
| `show_latency` | 显示查询延迟 | true |
| `query_timeout` | 查询总超时时间(秒), 单次查询的总死线 | `5` |
| `prefetch_avatars` | 从本地获取玩家头像并内嵌渲染图(过期/缺失项后台静默刷新) | true |
| `avatar_cache_ttl` | 头像刷新周期(小时), 过期后由后台静默刷新 | `12` |
| `avatar_neg_cache_ttl` | 头像后台下载失败负缓存(分钟), 该时长内不再重复入队重试; 0 为关闭 | `30` |

**按群配置:** 在插件卡片打开"MOTD 按群配置页", 启用按群配置, 点击"添加群配置". 关闭按群配置后, 在常规配置页分别设置 Java 和基岩默认查询地址, 并在全局关键词列表中添加条目.

- **群配置条目:** 从下拉框选群, 设置 Java 和基岩默认地址, 再在本条目内添加关键词. 默认地址留空表示本群没有该类型的默认服.
- **关键词条目:** 可添加多个词, 选择服务器类型. 默认查询本群对应类型的默认服; 打开"使用非本群默认地址"后, 可单独填写查询地址.

下拉框显示 AstrBot 已识别的群. 找不到目标群时, 在群里发一条能唤醒机器人的消息, 再重新打开页面. Discord 按频道配置, Telegram 群的话题也可分别配置. 旧版 AstrBot 若不支持插件页面, 可在常规配置页分别编辑群默认地址和群关键词.

启用按群配置后, 每个群只响应本群关键词. 私聊和未配置关键词的群不触发查询. 关闭按群配置后, 群聊和私聊使用已保存的全局关键词及其对应类型的默认地址. 某条全局关键词需要查其他服务器时, 打开该条目的"使用非默认地址".

会话白名单只在关闭按群配置时生效. 启用按群配置后, 白名单选项在配置页隐藏且不再参与判断, 已填的值保留; 关闭按群配置后原样恢复.

关键词匹配且会话获准后, 按这个顺序选地址: 消息中指定的地址 > 关键词指定的地址 > 当前模式下对应服务器类型的默认地址. 缺少地址时会提示设置. 查询类型、超时和输出方式由插件配置统一控制. 代理模式只影响 Java 查询, 子服仍按代理设置查询.

### 2. 配置文件方式

也可以直接编辑 `data/config/astrbot_plugin_minecraft_motd_config.json`：

**普通查询模式**：
```json
{
    "default_java_server": "",
    "default_bedrock_server": "",
    "query_type": "normal",
    "enable_all_sessions": true,
    "enabled_sessions": [],
    "admin_only_config": true,
    "query_timeout": 5,
    "use_api": true,
    "output_mode": "image",
    "card_height_mode": "auto",
    "prefetch_avatars": true,
    "avatar_cache_ttl": 12,
    "avatar_neg_cache_ttl": 30,
    "show_server_icon": true,
    "show_player_list": true,
    "show_latency": true
}
```

**代理查询模式(velostat)**：
```json
{
    "default_java_server": "",
    "default_bedrock_server": "",
    "query_type": "proxy",
    "proxy_query_method": "velostat",
    "velostat_api_url": "http://proxy.example.com:8080",
    "enable_all_sessions": true,
    "query_timeout": 5,
    "use_api": true,
    "output_mode": "image",
    "card_height_mode": "auto",
    "prefetch_avatars": true,
    "avatar_cache_ttl": 12,
    "avatar_neg_cache_ttl": 30,
    "show_server_icon": true,
    "show_player_list": true,
    "show_latency": true
}
```

**代理查询模式(子服直连)**：
```json
{
    "default_java_server": "proxy.example.com:25565",
    "default_bedrock_server": "",
    "query_type": "proxy",
    "proxy_query_method": "direct",
    "sub_servers": "lobby:127.0.0.1:25566,survival:127.0.0.1:25567",
    "enable_all_sessions": true,
    "query_timeout": 5,
    "use_api": true,
    "output_mode": "image",
    "card_height_mode": "auto",
    "prefetch_avatars": true,
    "avatar_cache_ttl": 12,
    "avatar_neg_cache_ttl": 30,
    "show_server_icon": true,
    "show_player_list": true,
    "show_latency": true
}
```

## 使用方法

### 查询关键词

在 AstrBot WebUI 的"关键词列表"中添加条目, 并选择服务器类型. 启用按群配置时, 在对应群的"关键词列表"中添加. 每条可填多个词, 填写时每项一个, 不带空格或斜杠. 例如:

- 填 `motd` 和 `查服`, 查询地址留空: 两个词都查默认服.
- 填 `服务器1` 和 `服1`, 查询地址填 `a.example.com`: 两个词都查 A 服.
- 再添加一条, 填 `服务器2` 和 `服2`, 查询地址填 `b.example.com:25566`: 两个词都查 B 服.

发送 `查服` 或 `/查服` 都可以查询. 也可在词后加空格和地址, 临时查询其他服务器. 同一范围内重复配置同一个词时, 采用列表中的第一条有效配置.

从 v3.5.1 升级时, 原来共用的默认地址和端口会复制到 Java 和基岩的默认查询地址. 原有的两份关键词列表分别迁为对应类型的全局关键词条目, "使用非默认地址"保持关闭. 旧列表为空时, 对应版本不会新增关键词. 迁移只执行一次.

默认地址可带端口. 省略时 Java 用 `25565`, 基岩用 `19132`.

> [!NOTE]
> 本插件会自动并行探测 RakNet 与 NetherNet(含仅接受 HTTPS 的服务器)，无需额外配置

### 默认查询指令（无需斜杠）

以下指令适用于保留默认触发词的配置。

| 指令 | 说明 | 示例 |
|------|------|------|
| `motd` | 查询默认服务器 | `motd` |
| `motd <地址>` | 查询指定服务器(使用标准端口 25565) | `motd mc.hypixel.net` |
| `motd <地址:端口>` | 查询指定服务器(使用指定端口) | `motd n.rainplay.cn:46861` |
| `motd-bedrock` | 查询默认基岩版服务器 | `motd-bedrock` |
| `motd-bedrock <地址:端口>` | 查询指定基岩版服务器 | `motd-bedrock mc.example.com:19132` |
| `motdb` | 查询默认基岩版服务器(`motd-bedrock` 的短别名) | `motdb` |
| `motdb <地址:端口>` | 查询指定基岩版服务器(`motd-bedrock` 的短别名) | `motdb mc.example.com:19132` |

### 默认查询指令（带斜杠）

| 指令 | 说明 |
|------|------|
| `/motd [地址:端口]` | Java 版服务器查询 |
| `/motd-bedrock [地址:端口]` | 基岩版服务器查询 |
| `/motdb [地址:端口]` | 基岩版服务器查询(`/motd-bedrock` 的短别名) |

### 管理员配置指令

| 指令 | 说明 | 示例 |
|------|------|------|
| `/motdconfig default <地址:端口>` | 关闭按群配置时设置 Java 默认查询地址 | `/motdconfig default n.rainplay.cn:46861` |
| `/motdconfig get` | 查看当前配置; 启用按群配置后, 在群内显示本群默认地址和识别信息 | `/motdconfig get` |
| `/motdr` | 清空头像/图标缓存, 下次查询重新下载(立即刷新) | `/motdr` |

> ⚠️ **注意**: 配置指令仅管理员可用. 

## 故障排查

### 问题：发送 `motd` 没有反应？

**排查步骤：**

1. **检查插件是否加载**
   - 查看 AstrBot 日志, 搜索 `[MOTD]`
   - 应该看到类似：`[MOTD] 插件已加载 vX.X.X`

2. **检查配置是否正确**
   - 在 WebUI 中查看插件配置
   - 确认当前模式下已设置该服务器类型的默认地址, 或为关键词指定查询地址
   - 关闭按群配置时, 确认 `enable_all_sessions` 为 true

3. **检查日志级别**
   - INFO 级别下发送 motd 查询, 应看到成对的 `[MOTD] 开始查询: ...` 与 `[MOTD] 查询完成: ...`; 没有则说明指令未被触发
   - 指令路由细节(如 `[MOTD] 匹配到查询触发词`、`[MOTD] 收到 /motd 指令`)为 DEBUG 级别, 可在 AstrBot WebUI 的「系统设置 → 常规 → 日志」中将控制台日志级别设为 `DEBUG`

4. **检查白名单**
   - 仅在关闭按群配置时检查. 如果关闭了"对所有会话生效", 在插件配置的会话白名单里从已识别会话中选择; 列表中没有目标会话时, 先在该会话发一条能唤醒机器人的消息, 或手动填写 `/sid` 返回的完整会话 ID
   - 或者在 WebUI 中重新开启"对所有会话生效"
   - 启用按群配置时白名单不生效, 群没反应应先检查该群的关键词和默认地址

5. **QQ 官方机器人**
   - 确认群设置已开启「机器人主动在群聊内发言」与「获取群内全部消息」; Webhook 接入还需订阅 `GROUP_MESSAGE_CREATE` 事件(见上文使用前提)

### 问题：ViaVersion 服务器版本显示异常？

本插件已内置 ViaVersion 兼容性处理：
- 版本名原样展示, 代理/多版本识别靠四条名称启发式(代理软件关键词、范围格式、多版本列举、`supportedVersions` 协议号数组经映射表翻译)
- 支持 Paper/Spigot/Bukkit/Purpur 等常见服务端
- 支持 Velocity/BungeeCord/Waterfall 等代理软件

**排查步骤：**

1. **查看版本解析日志(DEBUG 级别)**
   - 在 AstrBot WebUI 的「系统设置 → 常规 → 日志」中将控制台日志级别设为 `DEBUG`, 发送查询后在日志中搜索 `[MOTD] 版本解析输出`
   - DEBUG 日志会显示完整的解析链路：
     ```
     [MOTD] API 返回原始数据: version.name_raw='Velocity 1.7.2-1.21.4', version.name_clean='...', version.name='...', version.protocol=null
     [MOTD] 代理检测命中: 'velocity' -> Velocity
     [MOTD] 版本范围解析: all_versions=['1.7.2', '1.21.4'], sv=[], mc_versions=['1.7.2', '1.21.4']
     [MOTD] 版本解析输出: server='Velocity 1.7.2-1.21.4', client='1.7.2 ~ 1.21.4', via_hint='Velocity', is_multi_version=True, detect_reason='关键词匹配: velocity'
     ```

2. **检查代理检测结果**
   - 如果服务器使用代理软件, DEBUG 日志会显示 `代理检测命中` 或 `多版本检测命中 supportedVersions`
   - 支持的代理：Velocity、BungeeCord、Waterfall、FlameCord、Geyser 等

3. **反馈问题时请提供**
   - DEBUG 级别下完整的 `[MOTD]` 相关日志
   - 服务器地址和端口
   - 服务器使用的代理软件(如有)

### 问题：代理服务器查询失败？

**velostat 模式：**

1. 确认 velostat 插件已安装并运行
2. 确认 velostat API 地址正确(默认端口 8080)
3. 检查 velostat API 是否可访问：`curl http://代理IP:8080/status`

**子服直连模式：**

1. 确认子服地址格式正确：`服务器名:host:port`
2. 确认子服端口对外暴露
3. 检查子服是否在线

### 问题：查询超时或连接被拒绝？

1. 确认服务器地址和端口是否正确
2. Java 版可保持 `use_api: true`(默认开启), 直连失败且仍有剩余查询时间时回退调用 mcstatus.io API
3. 增加 `query_timeout` 配置值
4. 检查服务器是否在线
5. 检查 AstrBot 运行的网络环境

### 问题：收到的卡片没有颜色 / 头像不显示？

- 头像由插件预取并内嵌到渲染图(mc-heads → crafatar → minotar 三源自动回退 + 磁盘缓存, 默认 12 小时刷新周期), 查询路径零网络等待；缓存过期/缺失时本次照常显示旧图或占位块, 同时在**后台静默刷新**(低带宽下也不会拖慢查询), 新图下次查询生效
- 启动时插件会按「最近玩家名单」限速预热头像(每张间隔约 5 秒, 并发上限 2), 重启或长期无人查询后的第一次查询也能命中缓存；预热完成会输出一行 INFO
- 从未成功获取过的玩家回退为「首字母 + 哈希色」占位块, 后台下载成功后下次查询自动变为真实头像, 不影响卡片其余部分
- 头像显示为旧皮肤时属正常缓存现象(后台尚未刷新完成), 可执行 `/motdr` 立即清空缓存, 或调低 `avatar_cache_ttl`
- 如完全不希望发起头像请求, 可在配置中关闭 `prefetch_avatars` 或 `show_player_list`
- 离线玩家一律显示占位块属正常现象: 插件通过 UUID 本地识别盗版服玩家并自动跳过头像下载(此类 UUID 在 Mojang 数据库中不存在, 头像必然获取失败), 避免每次查询的无效网络请求(v2.2.0+)
- 服务器图标保留最后一次成功获取的值：某次查询未返回图标时自动沿用旧图标, 从未获取到过图标才显示像素占位块；可在配置中关闭 `show_server_icon` 隐藏图标槽

## 日志解读指南

插件输出的所有日志都以 `[MOTD]` 为前缀, 按级别分层：

- **INFO**: 精简主干, 每次查询通常只有「开始查询 + 查询完成」两条(发生直连失败回退 API 或代理子服查询时, 另加对应行)
- **DEBUG**: 详细诊断(指令路由、SRV 解析、版本解析链路、原始数据等), 默认不显示; 可在 AstrBot WebUI 的「系统设置 → 常规 → 日志」中将控制台日志级别设为 `DEBUG`
- **WARNING**: 可自动恢复的降级(缓存写入失败、畸形数据丢弃等)
- **ERROR**: 最终失败(发送失败、查询异常等, 附完整堆栈)

### 启动日志(INFO)

```
[MOTD] 插件初始化完成, 版本 X.X.X
[MOTD] 插件已加载 vX.X.X(Java/基岩 MOTD 查询, ViaVersion/Velocity/BungeeCord 多版本兼容)
[MOTD] 配置摘要: 默认服务器=xxx:25565, 查询类型=normal, 超时=5s, 输出模式=图片, API回退=开, 头像预取=开, 生效范围=全部会话
[MOTD] 代理模式: 方式=velostat, 详情=http://代理IP:8080      # 仅 query_type=proxy 时输出
```

### 查询流程日志(INFO)

```
[MOTD] 开始查询: server='mc.example.com', is_java=True, 超时=5s, 会话=aiocqhttp:GroupMessage:123456
[MOTD] 查询完成: source=direct, 版本=1.21.11, 玩家=10/100, 图标=有, 耗时=123ms   # source=direct/api 标明数据来源
```

直连失败触发 API 回退时, 两条之间会出现回退链 INFO:

```
[MOTD] 直连失败(连接被拒绝), 回退 API 查询(剩余死线 3.2s)
[MOTD] API 回退成功(823ms)
```

### 代理查询日志(INFO)

```
[MOTD] 开始代理查询: method=velostat, server='proxy.example.com', 超时=5s
[MOTD] 子服查询汇总: 成功 3 个, 失败/异常 0 条
```

### 管理操作日志(INFO)

```
[MOTD] 收到 /motdr 指令
[MOTD] 手动清空缓存(/motdr): 玩家头像 12 个, 服务器图标 3 个, 会话=...
[MOTD] 收到 /motdconfig 指令: action=default, value=...
[MOTD] 配置已保存: mc.example.com:25565
[MOTD] 头像预热完成: 名单 32 人, 入队后台刷新 5 个    # 启动预热, 仅实际入队时输出(后台限速逐张刷新)
```

### 诊断细节日志(DEBUG)

```
[MOTD] 匹配到查询触发词: motd mc.example.com              # 无斜杠指令路由
[MOTD] 收到 /motd 指令: server='mc.example.com'           # 斜杠指令路由
[MOTD] 使用指定服务器: mc.example.com:25565
[MOTD] SRV 解析成功: mc.example.com -> play.example.com:25565
[MOTD] API 返回原始数据: version.name_raw='...', version.protocol=...
[MOTD] 代理检测命中: 'velocity' -> Velocity
[MOTD] 版本范围解析: all_versions=['1.7.2', '1.21.4'], sv=[], mc_versions=['1.7.2', '1.21.4']
[MOTD] 版本解析输出: server='Velocity 1.7.2-1.21.4', client='1.7.2 ~ 1.21.4', via_hint='Velocity', is_multi_version=True, detect_reason='关键词匹配: velocity'
[MOTD] Java 版原始数据: version={...}, players=10/100, 样例(前8)=[...]
[MOTD] 格式化结果: server_version='...', client_version='...', players=10/100, via_hint='...'
[MOTD] 头像缓存命中: 4/4 个
[MOTD] 头像后台刷新入队 2 个(新图下次查询生效)          # 过期/缺失项转入后台, 查询零等待
```

### 错误与降级日志(WARNING/ERROR)

```
[MOTD] 子服配置解析失败: ... (错误原因)                   # WARNING: 配置写错, 其余子服照常解析
[MOTD] 服务器上报图标未通过校验, 已丢弃: ...              # WARNING: 畸形/恶意图标, 自动丢弃
[MOTD] MOTD 组件树解析失败, 降级纯文本: ...               # WARNING: 畸形描述, 渲染为纯文本
[MOTD] 玩家头像预取失败(不影响查询结果): ...              # WARNING
[MOTD] 查询完成(失败): 连接超时, 请检查服务器地址和端口是否正确   # INFO: 服务器离线属预期失败
[MOTD] 查询超时(>5s): mc.example.com:25565                # ERROR
[MOTD] 查询异常: mc.example.com:25565 ...                 # ERROR: 附完整堆栈
[MOTD] 图片渲染/发送失败, 回退到文本: ...                 # ERROR: 第一级降级, 自动改发文本卡片
[MOTD] 文本回退发送失败(放弃): ...                        # ERROR: 文本也失败, 仅记日志, 不阻塞主流程
```

## 许可证

[MIT](LICENSE)
