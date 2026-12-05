# 参与贡献

## 提交 issue

- 报告异常时, 选择 [问题反馈](https://github.com/Hayston1001/astrbot_plugin_minecraft_motd/issues/new?template=bug_report.yml). 请附上实际发送的消息, AstrBot 和插件版本, 服务器类型及相关配置. 查询问题请写明是否指定了端口.
- 安装和配置问题可先查 [README](README.md), 也可到 [GitHub Discussions](https://github.com/Hayston1001/astrbot_plugin_minecraft_motd/discussions) 提问或讨论功能建议. 如果用空白 issue 提功能建议, 请先搜索已有 issue, 再说明使用场景和希望得到的结果.
- issue 和附件是公开的. 请删去账号凭据, 群号, 会话 ID 和不宜公开的服务器地址. 安全漏洞请通过 [GitHub 私密报告](https://github.com/Hayston1001/astrbot_plugin_minecraft_motd/security/advisories/new) 提交.

## 提交 PR

使用 [PR 模板](.github/pull_request_template.md). 说明用户会看到什么变化, 关联已有 issue, 并写明验证环境, 步骤和结果. 涉及配置时, 写清默认值, WebUI 显隐条件, 与其他配置的关系, 以及旧配置缺少新字段时的行为.

## 本地开发

插件没有构建步骤, 也没有单独的依赖清单. 使用符合 [metadata.yaml](metadata.yaml) 中 `astrbot_version` 要求的 AstrBot 实例, Python 版本随该实例的要求. 插件运行时使用 AstrBot API 和 `aiohttp`.

将检出目录放在 `AstrBot/data/plugins/astrbot_plugin_minecraft_motd/`, 或将 `main.py`, `metadata.yaml` 和 `_conf_schema.json` 复制到测试实例的该目录. 改动后在 WebUI 中重载插件. 测试用配置在 WebUI 中编辑, 不随 PR 提交.

- `main.py`: AstrBot 入口, 包含指令, Java 和基岩版查询, 代理子服查询, 头像/图标缓存和卡片渲染.
- `_conf_schema.json`: WebUI 配置及显隐条件. 改配置时同时核对 `main.py` 的读取逻辑.
- `metadata.yaml`: 插件市场元数据及版本要求.
- `README.md` 和 `assets/`: 使用说明与图片预览. 用户可见的指令或配置发生变化时同步文档.

## 验证改动

仓库没有提交到 Git 的自动化测试套件. 可先在仓库根目录检查 Python 语法和 JSON 格式:

```bash
python -m py_compile main.py
python -m json.tool _conf_schema.json
```

在 AstrBot 测试实例上复现改动涉及的行为:

- 指令或配置: 检查带斜杠和不带斜杠的指令, 也测自定义触发词, 确认每条消息只查一次. 如果改了权限或会话范围, 分别验证允许和拒绝的场景.
- 查询: 用改动涉及的 Java 服, 基岩服或代理服验证一次成功和一次失败. 改到 Java API 回退时, 也确认直连成功不请求 API.
- 卡片或发送: 对比图片和文本输出. 图片有改动时附截图; 涉及回退时, 验证图片发不出后还能收到纯文本.
- 本机检出如有 `preview/`, 可按 [开发技能的验证说明](.agents/skills/dev/references/verification.md) 运行相关脚本. 这些脚本不随仓库分发; PR 请注明实际跑过的检查.

## 打包与发布

发布由维护者完成. 版本号只改 `metadata.yaml` 中的 `version`, 并在 [CHANGELOG.md](CHANGELOG.md) 顶部添加对应的 `## vX.Y.Z` 小节. 推送 `vX.Y.Z` tag 后, [发布工作流](.github/workflows/release.yml) 校验版本号, 读取对应的更新说明, 并创建 Release.

发布包包含 `main.py`, `metadata.yaml`, `_conf_schema.json`, `README.md`, `CHANGELOG.md`, `LICENSE`, `logo.png` 和群配置页面 `views/`. README 的预览图片和开发文件不随包分发.

## 许可证

本项目采用 [MIT 许可证](LICENSE). 提交的代码和资源应允许以该许可证分发.
