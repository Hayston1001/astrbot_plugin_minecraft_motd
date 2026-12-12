"""
AstrBot MOTD 查询插件
用于查询 Minecraft 服务器状态
"""

import socket
import struct
import json
import time
import re
import random
import os
import base64
import hashlib
import ssl
import queue
import threading
import http.client
from pathlib import Path
import asyncio
from collections.abc import Iterator
from urllib.parse import quote
import aiohttp
from typing import Optional, Dict, Any, Tuple, List

from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api.platform import MessageType
from astrbot.api.star import Context, Star, StarTools, register
from astrbot.api import logger, AstrBotConfig
import astrbot.api.message_components as Comp

try:
    from astrbot.api import web as astrbot_web
except ImportError:
    astrbot_web = None


# Java 版标准端口
JAVA_DEFAULT_PORT = 25565


def _read_plugin_version() -> str:
    """从插件目录的 metadata.yaml 读取版本号(版本号唯一手工来源, 避免多处手动同步)"""
    try:
        text = (Path(__file__).resolve().parent / "metadata.yaml").read_text("utf-8")
    except OSError:
        return ""
    m = re.search(r'^version:\s*["\']?([0-9][0-9A-Za-z.\-]*)', text, re.MULTILINE)
    return m.group(1) if m else ""


# 发版只改 metadata.yaml 的 version 字段; main.py 的 @register 与两条启动日志均引用此常量
PLUGIN_VERSION = _read_plugin_version() or "0.0.0"
if PLUGIN_VERSION == "0.0.0":
    logger.warning("[MOTD] 未能从 metadata.yaml 读取版本号, 回退 0.0.0(请检查插件目录完整性)")
# 基岩版标准端口
BEDROCK_DEFAULT_PORT = 19132

_GLOBAL_DEFAULT_SERVER_FIELDS = {True: "default_java_server", False: "default_bedrock_server"}
_DEFAULT_JAVA_TRIGGERS = ("motd",)
_DEFAULT_BEDROCK_TRIGGERS = ("motd-bedrock", "motdb")
_DEFAULT_QUERY_TRIGGERS = {
    **dict.fromkeys(_DEFAULT_JAVA_TRIGGERS, True),
    **dict.fromkeys(_DEFAULT_BEDROCK_TRIGGERS, False),
}
_ADMIN_TRIGGERS = {"motdconfig", "motdr"}

# ============================================================
# 协议号 → 版本名 完整映射(2026-06 更新)
# 格式: protocol: (显示版本, 主版本号)
# 注: 26.x 起 Minecraft 采用按年份启用的新大版本序号(26.1/26.2/…), 比较语义同普通数字版本
# ============================================================
PROTOCOL_VERSION_MAP: Dict[int, Tuple[str, str]] = {
    4:    ("1.7.2-1.7.5", "1.7"),
    5:    ("1.7.6-1.7.10", "1.7"),
    47:   ("1.8.x", "1.8"),
    107:  ("1.9", "1.9"),
    108:  ("1.9.1", "1.9"),
    109:  ("1.9.2", "1.9"),
    110:  ("1.9.3-1.9.4", "1.9"),
    210:  ("1.10.x", "1.10"),
    315:  ("1.11", "1.11"),
    316:  ("1.11.1-1.11.2", "1.11"),
    335:  ("1.12", "1.12"),
    338:  ("1.12.1", "1.12"),
    340:  ("1.12.2", "1.12"),
    393:  ("1.13", "1.13"),
    401:  ("1.13.1", "1.13"),
    404:  ("1.13.2", "1.13"),
    477:  ("1.14", "1.14"),
    480:  ("1.14.1", "1.14"),
    485:  ("1.14.2", "1.14"),
    490:  ("1.14.3", "1.14"),
    498:  ("1.14.4", "1.14"),
    573:  ("1.15", "1.15"),
    575:  ("1.15.1", "1.15"),
    578:  ("1.15.2", "1.15"),
    735:  ("1.16", "1.16"),
    736:  ("1.16.1", "1.16"),
    751:  ("1.16.2", "1.16"),
    753:  ("1.16.3", "1.16"),
    754:  ("1.16.4-1.16.5", "1.16"),
    755:  ("1.17", "1.17"),
    756:  ("1.17.1", "1.17"),
    757:  ("1.18-1.18.1", "1.18"),
    758:  ("1.18.2", "1.18"),
    759:  ("1.19", "1.19"),
    760:  ("1.19.1-1.19.2", "1.19"),
    761:  ("1.19.3", "1.19"),
    762:  ("1.19.4", "1.19"),
    763:  ("1.20-1.20.1", "1.20"),
    764:  ("1.20.2", "1.20"),
    765:  ("1.20.3-1.20.4", "1.20"),
    766:  ("1.20.5-1.20.6", "1.20"),
    767:  ("1.21-1.21.1", "1.21"),
    768:  ("1.21.2-1.21.3", "1.21"),
    769:  ("1.21.4", "1.21"),
    770:  ("1.21.5", "1.21"),
    771:  ("1.21.6", "1.21"),
    772:  ("1.21.7-1.21.8", "1.21"),
    773:  ("1.21.9-1.21.10", "1.21"),
    774:  ("1.21.11", "1.21"),
    775:  ("26.1-26.1.2", "26.1"),
    776:  ("26.2", "26.2"),
    777:  ("26.3", "26.3"),
    778:  ("26.4", "26.4"),
}

# 直连握手自报的协议号: 取映射表中最新协议(随版本映射更新自动跟进)
# 非法协议号可能被部分严格实现直接断连(见 minecraft.wiki Server List Ping 页警告)
_HANDSHAKE_PROTOCOL = max(PROTOCOL_VERSION_MAP)

# 已知代理/跨版本软件关键词 → 显示名
_PROXY_KEYWORDS = {
    "velocity": "Velocity",
    "bungeecord": "BungeeCord",
    "bungee": "BungeeCord",
    "waterfall": "Waterfall",
    "flamecord": "FlameCord",
    "viaversion": "ViaVersion",
    "viabackwards": "ViaBackwards",
    "viaforwarders": "ViaForwarders",
    "geyser": "Geyser",
    "wynnproxy": "WynnProxy",
}

# Minecraft 颜色码 → CSS 颜色值
MINECRAFT_COLOR_MAP = {
    '0': '#000000', '1': '#0000aa', '2': '#00aa00', '3': '#00aaaa',
    '4': '#aa0000', '5': '#aa00aa', '6': '#ffaa00', '7': '#aaaaaa',
    '8': '#555555', '9': '#5555ff', 'a': '#55ff55', 'b': '#55ffff',
    'c': '#ff5555', 'd': '#ff55ff', 'e': '#ffff55', 'f': '#ffffff',
}

# Minecraft JSON 组件 color 字段命名色 → CSS 颜色值
_MC_NAMED_COLORS = {
    'black': '#000000', 'dark_blue': '#0000AA', 'dark_green': '#00AA00', 'dark_aqua': '#00AAAA',
    'dark_red': '#AA0000', 'dark_purple': '#AA00AA', 'gold': '#FFAA00', 'gray': '#AAAAAA',
    'dark_gray': '#555555', 'blue': '#5555FF', 'green': '#55FF55', 'aqua': '#55FFFF',
    'red': '#FF5555', 'light_purple': '#FF55FF', 'yellow': '#FFFF55', 'white': '#FFFFFF',
}

# § 格式码 → 状态键(颜色码在 MINECRAFT_COLOR_MAP 中处理, §k 混淆码忽略)
_MC_FORMAT_CODES = {'l': 'bold', 'o': 'italic', 'n': 'underline', 'm': 'strike'}

# MOTD § 码切分正则(含大小写变体)
_MOTD_SECTION_RE = re.compile(r'(§[0-9a-fk-or])', re.IGNORECASE)

# 无头像时玩家占位块配色(MC 调色板, 按玩家名哈希取色, 保证同名稳定)
_PLAYER_AVATAR_COLORS = ['#55FF55', '#FFAA00', '#55FFFF', '#FF5555', '#FF55FF', '#FFFF55', '#5555FF', '#00AAAA', '#AA00AA', '#AAAAAA']

# 查询数据源 → 展示名
_SOURCE_LABELS = {
    'api': 'mcstatus.io API',
    'direct': 'TCP 直连',
    'bedrock_udp': 'UDP 直连',
    'bedrock_nethernet': 'NetherNet 直连',
}

# ============================================================
# QQ 官方平台表情映射(type=1 系统表情)
# 值: (QQ 系统表情 ID 或 None, 各平台通用 Unicode emoji)
# ID 来源: https://bot.q.qq.com/wiki/develop/api-v2/openapi/emoji/model.html
# 说明: QQ 无对应系统表情时 qq_id 置 None, 全平台统一用 Unicode emoji
# ============================================================
EMOJI_MAP = {
    'searching': '🔍',  # 查询中
    'success':   '✅',  # 查询成功
    'fail':      '❌',  # 查询失败
    'online':    '🟢',  # 在线
    'offline':   '🟠',  # 离线/未启动
    'proxy':     '🌐',  # 代理
}


def _player_color(name: str) -> str:
    """根据玩家名生成稳定的标识色(无头像时的占位块边框/文字色)"""
    idx = sum(ord(c) for c in (name or '?')) % len(_PLAYER_AVATAR_COLORS)
    return _PLAYER_AVATAR_COLORS[idx]


def _default_motd_state() -> dict:
    """MOTD 渲染默认样式状态(MC 默认文字为白色、无格式)"""
    return {"color": "#FFFFFF", "bold": False, "italic": False, "underline": False, "strike": False}


def _apply_section_code(state: dict, code: str) -> None:
    """将一个 § 格式码应用到状态上(MC 语义: 颜色码会重置已有格式, §r 全部重置)"""
    code = code.lower()
    if code == 'r':
        state.update(_default_motd_state())
    elif code in MINECRAFT_COLOR_MAP:
        state.update(_default_motd_state())
        state["color"] = MINECRAFT_COLOR_MAP[code]
    elif code == 'k':
        pass  # 混淆码(§k): 静态渲染环境无动态效果, 忽略
    elif code in _MC_FORMAT_CODES:
        state[_MC_FORMAT_CODES[code]] = True


def _parse_motd_segments(data, state: dict, out: list, depth: int = 0) -> None:
    """递归解析 MOTD 数据(§ 码字符串 / JSON 组件树 / 列表)为样式段列表
    JSON 组件树语义: 子组件继承父组件样式, 自身字段可覆盖(显式 false 也覆盖)
    """
    if data is None:
        return
    if isinstance(data, str):
        cur = dict(state)
        for seg in _MOTD_SECTION_RE.split(data):
            if not seg:
                continue
            if len(seg) == 2 and seg.startswith('§'):
                _apply_section_code(cur, seg[1])
            else:
                out.append({"text": seg, **cur})
    elif isinstance(data, dict):
        cur = dict(state)
        color = data.get('color')
        if isinstance(color, str):
            color_l = color.lower()
            resolved = MINECRAFT_COLOR_MAP.get(color_l) or _MC_NAMED_COLORS.get(color_l)
            if resolved is None and color_l.startswith('#') and re.fullmatch(r'#[0-9a-fA-F]{3,8}', color):
                # 直接使用 hex 颜色(JSON 组件树允许 #RRGGBB); 严格白名单,
                # 防止 color 字段夹带引号/尖括号击穿 style 属性(审计 F002)
                resolved = color
            if resolved:
                cur['color'] = resolved
            elif color_l == 'reset':
                cur = _default_motd_state()
        # JSON 组件格式字段: 存在即覆盖(含显式 false)
        for key, fmt in (('bold', 'bold'), ('italic', 'italic'),
                         ('underlined', 'underline'), ('strikethrough', 'strike')):
            if data.get(key) is not None:
                cur[fmt] = bool(data[key])
        if depth >= _MOTD_MAX_DEPTH:
            return
        _parse_motd_segments(data.get('text', ''), cur, out, depth + 1)
        for item in data.get('extra') or []:
            _parse_motd_segments(item, cur, out, depth + 1)
    elif isinstance(data, list):
        for item in data:
            _parse_motd_segments(item, state, out)
    else:
        out.append({"text": str(data), **state})


def _render_motd_segments(segments: list) -> str:
    """合并相邻同样式段并渲染为 HTML span 序列(默认样式不加 span, 减少体积)"""
    merged = []
    for seg in segments:
        text = seg.get('text', '')
        if not text:
            continue
        style = (seg.get('color'), seg.get('bold'), seg.get('italic'), seg.get('underline'), seg.get('strike'))
        if merged and merged[-1][0] == style:
            merged[-1] = (style, merged[-1][1] + text)
        else:
            merged.append((style, text))

    html = []
    for (color, bold, italic, underline, strike), text in merged:
        esc = _html_escape(text)
        props = []
        if color and color.upper() != '#FFFFFF':
            props.append(f'color:{color}')
        if bold:
            props.append('font-weight:bold')
        if italic:
            props.append('font-style:italic')
        deco = []
        if underline:
            deco.append('underline')
        if strike:
            deco.append('line-through')
        if deco:
            props.append('text-decoration:' + ' '.join(deco))
        if props:
            html.append(f'<span style="{";".join(props)}">{esc}</span>')
        else:
            html.append(esc)
    return ''.join(html)

# 版本号正则(匹配 1.x.y 或 1.x)
# 审计 F003: 版本 token 源 —— 小数位允许为 'x'(BungeeCord '1.8.x-26.x' 的 '26.x' 点后无数字)
_VERSION_TOKEN_SRC = r'\d+\.(?:\d+(?:\.\d+)?|x)'
_VERSION_RE = re.compile(r'(' + _VERSION_TOKEN_SRC + r')')

def _norm_ver_token(token: str) -> str:
    """版本 token 规范化: 去掉 '.x' 通配尾段(审计 F003), 如 '1.8.x'->'1.8', '26.x'->'26'"""
    t = (token or "").strip()
    if t.endswith(".x"):
        t = t[:-2]
    return t


def _ver_sort_key(v: str):
    """版本排序键(容错非数字段, 审计 F003)"""
    key = []
    for part in str(v).split("."):
        try:
            key.append(int(part))
        except ValueError:
            key.append(0)
    return key


def _is_mc_version_token(token: str) -> bool:
    """判断 token 是否像 Minecraft 版本号(1.x 系或 26.x 起新大版本系)"""
    parts = _norm_ver_token(token).split(".")
    try:
        major = int(parts[0])
    except (ValueError, IndexError):
        return False
    if major == 1 and len(parts) >= 2:
        try:
            return 0 <= int(parts[1])
        except ValueError:
            return False
    return major >= 26


def _html_escape(text: str) -> str:
    """HTML 转义"""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


# ============================================================
# 共享 HTTP 会话(避免每次查询重建连接 / TLS 握手)
# ============================================================
_HTTP_SESSION: Optional[aiohttp.ClientSession] = None


# 全局共享 HTTP 会话的 User-Agent: 显式声明身份, 规避 Cloudflare 按浏览器签名(error 1010)封禁
# Python 默认 UA 的问题; 不带版本号, 避免成为需要同步维护的第五处版本位置
_HTTP_SESSION_UA = "astrbot-plugin-minecraft-motd (+https://github.com/Hayston1001/astrbot_plugin_minecraft_motd)"


# 审计 F001/F005/F006/F007: 渲染端 Jinja2 不转义(autoescape=False), 服务器可控数据
# 必须在进入模板前经白名单/转义处理; 模板内文本插值点统一使用 |e 过滤器。
_UUID_RE = re.compile(r'^[0-9a-fA-F-]{8,36}$')
_ICON_RE = re.compile(r'^data:image/(?:png|jpe?g|gif|webp);base64,[A-Za-z0-9+/=]+$', re.IGNORECASE)
_ICON_MAX_BYTES = 64 * 1024
_MOTD_MAX_DEPTH = 20


def _is_valid_icon_data_uri(value) -> bool:
    """校验服务器上报的图标 data URI: 格式白名单 + 解码后尺寸上限(审计 F001/F014)"""
    if not isinstance(value, str) or len(value) > _ICON_MAX_BYTES * 4 // 3 + 160:
        return False
    if not _ICON_RE.match(value):
        return False
    try:
        data = base64.b64decode(value.split(",", 1)[1], validate=True)
    except Exception:
        return False
    return 0 < len(data) <= _ICON_MAX_BYTES


def _safe_uuid(value) -> str:
    """玩家 UUID 白名单(审计 F006: uuid 会拼进头像 URL, 只允许 hex 与连字符)"""
    if isinstance(value, str) and _UUID_RE.match(value):
        return value
    return ""


def _get_http_session() -> aiohttp.ClientSession:
    # 审计 F034: terminate() 后若仍有在途查询调用本函数, 会重建新会话——这是有意的
    # 自愈语义(重载/重启用), 旧查询拿到新会话正常工作, 不视为泄漏; 会话由下次 terminate 统一释放。
    """获取全局共享的 aiohttp 会话(懒加载, 由插件 terminate() 释放)"""
    global _HTTP_SESSION
    if _HTTP_SESSION is None or _HTTP_SESSION.closed:
        _HTTP_SESSION = aiohttp.ClientSession(headers={"User-Agent": _HTTP_SESSION_UA})
    return _HTTP_SESSION


async def _close_http_session() -> None:
    """关闭并释放共享会话(插件卸载/重载时调用)"""
    global _HTTP_SESSION
    if _HTTP_SESSION is not None and not _HTTP_SESSION.closed:
        await _HTTP_SESSION.close()
    _HTTP_SESSION = None


# ============================================================
# 磁盘持久缓存: 玩家头像 / 服务器图标
# 目录规范(AstrBot 插件大文件存储标准):
#   data/plugin_data/astrbot_plugin_minecraft_motd/avatars/  玩家头像
#   data/plugin_data/astrbot_plugin_minecraft_motd/icons/    服务器图标
# 下载时间写入文件 mtime; TTL 仅作为后台刷新周期: 过期后由后台任务静默重新下载
# (查询路径零网络等待, 新图下次查询生效), 下载失败继续使用旧缓存
# (文件永不因过期删除, 仅 /motdr 手动清空)
# ============================================================
AVATAR_TTL_HOURS_DEFAULT = 12   # 玩家头像刷新周期(小时, 可在配置中调整)
NEG_CACHE_TTL_MINUTES_DEFAULT = 10   # 头像后台下载失败负缓存默认时长(分钟, 可在配置 avatar_neg_cache_ttl 中调整, 0=关闭)
# 头像后台子系统固定值(v3.4.0 起, 与查询统一死线完全解耦):
_AVATAR_BG_REQUEST_TIMEOUT = 10.0  # 后台刷新单请求超时(秒): 后台无死线压力, 放宽换成功率
_AVATAR_BG_CONCURRENCY = 2         # 后台刷新并发上限: 低带宽下限制同时握手数, 不与查询抢占带宽
_AVATAR_PREHEAT_DELAY = 20.0       # 启动后延迟开始预热的秒数(避开 AstrBot 启动高峰)
_AVATAR_PREHEAT_PACE = 5.0         # 预热逐张入队节奏(秒): 细水长流, 满名单最坏约 2.5 分钟消化完; 并发闸门 2 才是主力限流
_AVATAR_PREHEAT_MAX_PLAYERS = 32   # 最近玩家名单容量上限(LRU, 磁盘持久, 供启动预热)
_RECENT_PLAYERS_FILENAME = "recent_players.json"  # 存于缓存根目录(avatars/ 外, /motdr 不清空)
_NEG_CACHE: Dict[str, float] = {}
_AVATAR_BG_SEM = asyncio.Semaphore(_AVATAR_BG_CONCURRENCY)
_AVATAR_INFLIGHT: set = set()      # 正在后台刷新的缓存键(入队去重)
_AVATAR_BG_TASKS: set = set()      # 后台任务引用集(防 GC, terminate 时统一取消)
_MEM_CACHE_MAX_ENTRIES = 1024   # 审计 F035: 内存缓存容量上限(仅内存态, 不涉及磁盘文件)


def _put_capped(cache: dict, key, value) -> None:
    """带容量上限的内存缓存写入(FIFO 淘汰最旧条目, 防任意 key 撑爆内存)"""
    cache[key] = value
    while len(cache) > _MEM_CACHE_MAX_ENTRIES:
        oldest = next(iter(cache))
        cache.pop(oldest, None)


def _get_cache_dir(subdir: str = "") -> Optional[Path]:
    """获取缓存子目录(自动创建), 失败返回 None; subdir 为空串返回缓存根目录"""
    base: Path
    try:
        base = Path(StarTools.get_data_dir("astrbot_plugin_minecraft_motd"))
    except Exception as e:
        logger.warning(f"[MOTD] 获取插件数据目录失败, 回退到相对路径: {e}")
        base = Path("data") / "plugin_data" / "astrbot_plugin_minecraft_motd"
    try:
        d = base / subdir if subdir else base
        d.mkdir(parents=True, exist_ok=True)
        return d
    except OSError as e:
        logger.warning(f"[MOTD] 创建缓存目录失败({subdir}): {e}")
        return None


def _safe_filename(key: str) -> str:
    """将缓存键转为安全文件名

    审计 F036: 超过 100 字符的键截断时追加内容哈希后缀, 避免不同长键
    截断后同名互串(服务器自报超长玩家名可互相错用头像)。
    """
    safe = re.sub(r'[^0-9a-zA-Z._-]', '_', key)
    if len(safe) <= 100:
        return safe
    return safe[:89] + "-" + hashlib.md5(key.encode("utf-8")).hexdigest()[:10]


def _cache_read_any(path: Path) -> Optional[bytes]:
    """读取缓存文件(不检查 TTL: 即使过期也返回, 供“刷新失败沿用旧缓存”使用)

    审计 F037: 空文件视为损坏(写盘中断的产物), 返回 None 走重新下载。
    """
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if not data:
        return None
    return data


def _cache_write(path: Path, data: bytes) -> bool:
    """写入缓存文件(mtime 即下载时间), 失败不抛出

    审计 F037: 先写临时文件再 os.replace 原子落盘, 断电/崩溃不会留下半截文件。
    """
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
        os.utime(path, None)
        return True
    except OSError as e:
        logger.warning(f"[MOTD] 缓存写入失败({path.name}): {e}")
        return False


def clear_disk_cache() -> Tuple[int, int]:
    """清空头像与图标磁盘缓存及失败负缓存, 返回(删除头像数, 删除图标数)"""
    counts = []
    for subdir in ("avatars", "icons"):
        n = 0
        cache_dir = _get_cache_dir(subdir)
        if cache_dir is not None:
            for f in cache_dir.iterdir():
                try:
                    if f.is_file():
                        f.unlink()
                        n += 1
                except OSError:
                    pass
        counts.append(n)
    _NEG_CACHE.clear()
    return counts[0], counts[1]


def _normalize_uuid(uuid: str) -> str:
    """UUID 规范化为带连字符形式(crafatar 等下载源要求), 无效返回空串"""
    u = (uuid or "").strip().lower().replace("-", "")
    if len(u) != 32 or any(c not in "0123456789abcdef" for c in u):
        return ""
    return f"{u[0:8]}-{u[8:12]}-{u[12:16]}-{u[16:20]}-{u[20:32]}"


def _avatar_cache_key(uuid: str, name: str) -> str:
    """头像缓存键: 有 UUID 用 UUID, 否则用玩家名(保证查询与渲染两侧一致)"""
    u = _normalize_uuid(uuid)
    if u:
        return f"u:{u}"
    return f"n:{(name or '?').strip().lower()}"


def _offline_uuid(name: str) -> str:
    """离线模式玩家 UUID: 等价 Java UUID.nameUUIDFromBytes("OfflinePlayer:" + name)

    盗版服(离线模式)按玩家名 MD5 推导 UUID, Mojang 数据库中不存在对应档案, 
    头像源按 UUID 查询必然查无此人. 
    """
    data = bytearray(hashlib.md5(("OfflinePlayer:" + name).encode("utf-8")).digest())
    data[6] = (data[6] & 0x0F) | 0x30   # 版本位置 3
    data[8] = (data[8] & 0x3F) | 0x80   # 变体位置 IETF RFC 4122
    h = data.hex()
    return f"{h[0:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


def _is_offline_uuid(uuid: str, name: str) -> bool:
    """判断服务器下发的 UUID 是否为离线模式推导 UUID(盗版服玩家标志)"""
    norm = _normalize_uuid(uuid)
    if not norm or not name or name == '?':
        return False
    return norm == _offline_uuid(name)


def _avatar_source_urls(uuid: str, name: str) -> list:
    """头像下载源列表(按顺序回退): UUID 优先, 无 UUID 时用玩家名"""
    urls = []
    if uuid:
        urls.append(f"https://mc-heads.net/avatar/{uuid}/32")
        urls.append(f"https://crafatar.com/avatars/{uuid}?overlay&size=32")
        urls.append(f"https://minotar.net/helm/{uuid}/32")
    if name and name != '?':
        urls.append(f"https://mc-heads.net/avatar/{quote(name)}/32")
        urls.append(f"https://minotar.net/helm/{quote(name)}/32")
    return urls


async def _fetch_image_bytes(url: str, timeout: float = _AVATAR_BG_REQUEST_TIMEOUT) -> Optional[bytes]:
    """下载图片字节, 失败返回 None(仅头像后台刷新使用, 超时为后台子系统固定值)"""
    try:
        async with _get_http_session().get(
                url, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            if resp.status != 200:
                return None
            # 审计 F038: 流式读取并即时限长(100KB), 超限立即中止, 不再全量缓冲后才发现
            chunks = []
            total = 0
            async for chunk in resp.content.iter_chunked(16384):
                total += len(chunk)
                if total > 100_000:  # 32px 头像通常 <5KB, 防御异常大响应
                    return None
                chunks.append(chunk)
            data = b"".join(chunks)
            if data:
                return data
    except Exception:
        pass
    return None


def _avatar_cache_path(key: str) -> Optional[Path]:
    """头像磁盘缓存文件路径(缓存目录不可用时返回 None)"""
    cache_dir = _get_cache_dir("avatars")
    if cache_dir is None:
        return None
    return cache_dir / f"{_safe_filename(key)}.png"


def _avatar_cache_fresh(path: Optional[Path], ttl_seconds: int, now: float) -> bool:
    """磁盘缓存文件是否新鲜(mtime + TTL 判定; 文件缺失/mtime 不可读视为过期)"""
    if path is None:
        return False
    try:
        return now - path.stat().st_mtime <= ttl_seconds
    except OSError:
        return False


def _load_recent_players() -> list:
    """读取最近玩家名单(磁盘持久, 供启动预热; 缺失/损坏返回空列表)"""
    base = _get_cache_dir("")
    if base is None:
        return []
    try:
        raw = json.loads((base / _RECENT_PLAYERS_FILENAME).read_text("utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    return [p for p in raw if isinstance(p, dict) and (p.get("name") or "").strip()]


def _remember_recent_players(players: list) -> None:
    """把本次 sample 玩家并入最近玩家名单(LRU, 原子写盘; 仅供启动预热, 失败不影响查询)"""
    base = _get_cache_dir("")
    if base is None:
        return
    path = base / _RECENT_PLAYERS_FILENAME
    try:
        merged: Dict[str, Dict[str, str]] = {}
        for item in _load_recent_players():
            _name = (item.get("name") or "?").strip() or "?"
            _uuid = item.get("uuid") or ""
            merged[_uuid or f"n:{_name.lower()}"] = {"name": _name, "uuid": _uuid}
        for p in players:
            if not isinstance(p, dict):
                continue
            name = (p.get("name") or "").strip()
            if not name or name == "?":
                continue
            uuid = _normalize_uuid(p.get("uuid") or p.get("id") or "")
            k = uuid or f"n:{name.lower()}"
            merged.pop(k, None)  # LRU: 已有键重新置尾
            merged[k] = {"name": name, "uuid": uuid}
            while len(merged) > _AVATAR_PREHEAT_MAX_PLAYERS:
                merged.pop(next(iter(merged)))
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(list(merged.values()), ensure_ascii=False), "utf-8")
        os.replace(tmp, path)
    except OSError as e:
        logger.debug(f"[MOTD] 最近玩家名单写入失败(不影响查询): {e}")


def _avatar_bg_enqueue(key: str, uuid: str, name: str, neg_ttl_minutes: float) -> bool:
    """把头像刷新任务入队后台(查询路径零等待). 返回是否真正入队

    入队闸门: 同键在途不重复; 离线模式 UUID 完全跳过(与查询路径判定一致);
    后台失败负缓存(neg_ttl_minutes, 分钟, 0=关闭)期内不再入队(仅限重试频率, 不影响旧缓存展示).
    """
    if key in _AVATAR_INFLIGHT:
        return False
    if _is_offline_uuid(uuid, name):
        return False
    neg_ttl = max(0.0, float(neg_ttl_minutes)) * 60
    if neg_ttl > 0 and _NEG_CACHE.get(key, 0) + neg_ttl > time.monotonic():  # 审计 F039: 单调时钟
        return False
    _AVATAR_INFLIGHT.add(key)
    task = asyncio.create_task(_avatar_bg_fetch(key, uuid, name), name=f"motd-avatar-bg:{key}")
    _AVATAR_BG_TASKS.add(task)
    task.add_done_callback(_AVATAR_BG_TASKS.discard)
    return True


async def _avatar_bg_fetch(key: str, uuid: str, name: str) -> None:
    """后台刷新单个头像: 成功写盘缓存(下次查询生效并清负缓存), 失败写负缓存(入队闸门限频)

    无外层总闸: 单请求自带 _AVATAR_BG_REQUEST_TIMEOUT 超时, 逐源串行任务必然有限时长结束;
    并发闸门 _AVATAR_BG_SEM 限制同时在飞的下载数, 低带宽下不与查询抢占带宽.
    """
    try:
        async with _AVATAR_BG_SEM:
            for url in _avatar_source_urls(_normalize_uuid(uuid), name):
                data = await _fetch_image_bytes(url)
                if data:
                    path = _avatar_cache_path(key)
                    if path is not None:
                        _cache_write(path, data)
                    _NEG_CACHE.pop(key, None)  # 刷新成功: 清除历史负缓存
                    logger.debug(f"[MOTD] 头像后台刷新成功: {name}")
                    return
        _put_capped(_NEG_CACHE, key, time.monotonic())  # 审计 F039: 单调时钟
        logger.debug(f"[MOTD] 头像后台刷新失败(负缓存限频): {name}")
    except asyncio.CancelledError:
        raise
    except Exception as e:
        logger.debug(f"[MOTD] 头像后台刷新异常: {name} {e}")
    finally:
        _AVATAR_INFLIGHT.discard(key)


async def get_player_avatars(players: list, ttl_hours: float = AVATAR_TTL_HOURS_DEFAULT,
                             neg_ttl_minutes: float = NEG_CACHE_TTL_MINUTES_DEFAULT) -> Dict[str, str]:
    """批量获取玩家头像 data URI(磁盘持久缓存 + 后台异步刷新, 查询路径零网络等待)

    TTL 语义(stale-while-revalidate 完整形态, v3.4.0 起): TTL 仅作为后台刷新周期——
    - 缓存存在(无论是否过期): 直接用于本次展示, 查询路径不做任何网络请求; 
    - 缓存未过期: 结束, 不发起任何动作; 
    - 缓存已过期: 展示旧图的同时入队后台刷新(新图写盘后下次查询生效); 
    - 从未缓存过: 本次渲染用占位块/浏览器回退, 同时入队后台下载(延迟一拍出现); 
    - 入队闸门: 后台失败负缓存(neg_ttl_minutes, 分钟, 0=关闭)内不再入队; 离线模式 UUID(盗版服按名推导)本地判定后完全跳过; 同键在途不重复; 
    - 缓存文件永不因过期删除(仅 /motdr 手动清空). 
    同时把玩家并入磁盘最近玩家名单, 供启动预热(见 _preheat_avatars).

    players: [{"name": str, "uuid": str}, ...]
    返回: {缓存键: data:image/png;base64,...}(缺失键由模板回退渲染)
    """
    ttl = max(1, int(ttl_hours * 3600))
    result: Dict[str, str] = {}
    offline_names: list = []  # 本次检测到的离线模式玩家名(仅用于日志)
    enqueued = 0
    now = time.time()         # 墙钟: 与磁盘文件 mtime 比较
    _remember_recent_players(players)
    for p in players:
        if not isinstance(p, dict):
            continue
        name = (p.get("name") or "?").strip() or "?"
        uuid = p.get("uuid") or p.get("id") or ""
        key = _avatar_cache_key(uuid, name)
        path = _avatar_cache_path(key)
        data = _cache_read_any(path) if path else None
        if data is not None:
            result[key] = "data:image/png;base64," + base64.b64encode(data).decode()
            if _avatar_cache_fresh(path, ttl, now):
                continue  # 缓存未过期: 直接使用, 不发起任何动作
        # 无缓存或已过期: 本次照常用旧图/占位块, 刷新移入后台(查询路径零等待)
        if _is_offline_uuid(uuid, name):
            # 离线模式 UUID(盗版服): Mojang 库无此档案, UUID 头像源必然 404, 
            # 跳过下载与预热入队(渲染用占位块); 纯本地判定零网络成本, 也不进负缓存
            offline_names.append(name)
            continue
        if _avatar_bg_enqueue(key, uuid, name, neg_ttl_minutes):
            enqueued += 1

    if offline_names:
        logger.debug(f"[MOTD] 检测到离线模式玩家(盗版服 UUID), 跳过头像下载: {', '.join(offline_names)}")
    if enqueued:
        logger.debug(f"[MOTD] 头像后台刷新入队 {enqueued} 个(新图下次查询生效)")
    return result


def cache_server_icon(server_address: str, icon_data_uri: str) -> None:
    """将查询结果自带的服务器图标 data URI 写入磁盘缓存(每次成功查询自动刷新)"""
    if not _is_valid_icon_data_uri(icon_data_uri):
        return
    try:
        data = base64.b64decode(icon_data_uri.split(",", 1)[1])
    except Exception:
        return
    cache_dir = _get_cache_dir("icons")
    if cache_dir is not None:
        _cache_write(cache_dir / f"{_safe_filename(server_address)}.png", data)


def get_cached_server_icon(server_address: str) -> Optional[str]:
    """读取磁盘缓存的服务器图标 data URI(本次查询未返回图标时回退显示)

    不设 TTL 门限: 图标随每次查询自带最新值(即“尝试获取”), 
    只要曾经成功获取过就持续沿用旧缓存, 从未获取过才返回 None. 
    """
    cache_dir = _get_cache_dir("icons")
    if cache_dir is None:
        return None
    data = _cache_read_any(cache_dir / f"{_safe_filename(server_address)}.png")
    if not data:
        return None
    return "data:image/png;base64," + base64.b64encode(data).decode()


async def query_java_server_api(host: str, port: int = JAVA_DEFAULT_PORT, *, timeout: float) -> Dict[str, Any]:
    """使用第三方 API 查询 Java 版服务器状态

    timeout 必传(统一死线语义): 回退场景下由调用方传入**死线剩余部分**(query_timeout − 直连已耗时), 函数内部无任何固定超时值. 
    返回的 version.protocol 原样透传(显示层已不使用协议号, 版本名原样展示). 
    """
    _t0 = time.perf_counter()
    try:
        # 复用全局共享 HTTP 会话: 会话由 terminate() 统一释放
        # 显式 User-Agent: Cloudflare 会按 UA 指纹封禁(实测无 UA / Python-urllib 默认 UA 触发 1010 错误返回 403), 
        # aiohttp 默认 UA(Python/x aiohttp/x)目前未被列入黑名单
        session = _get_http_session()
        url = f"https://api.mcstatus.io/v2/status/java/{host}:{port}"
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            if resp.status == 200:
                data = await resp.json()
                if data.get("online"):
                    version_data = data.get("version", {})
                    # Bug Fix: API 返回的是 name_raw/name_clean, 不是 name
                    version_name_raw = version_data.get("name_raw") or version_data.get("name_clean") or version_data.get("name", "")
                    protocol_raw = version_data.get("protocol")

                    logger.debug(f"[MOTD] API 返回原始数据: version.name_raw='{version_data.get('name_raw')}', "
                                f"version.name_clean='{version_data.get('name_clean')}', "
                                f"version.name='{version_data.get('name')}', "
                                f"version.protocol={protocol_raw}")

                    players_data = data.get("players", {})
                    # 玩家样例列表(mcstatus.io v2 字段为 list, 直连为 sample, 统一映射为 sample)
                    sample = [
                        {"name": p.get("name_clean") or p.get("name_raw") or p.get("name", ""), "uuid": p.get("uuid", "")}
                        for p in (players_data.get("list") or []) if isinstance(p, dict)
                    ]
                    # MOTD 自渲染: 优先取 raw JSON 组件树(保留颜色/格式), 回退纯文本
                    motd_data = data.get("motd", {})
                    if isinstance(motd_data, dict):
                        description = motd_data.get("raw") or motd_data.get("clean") or "无描述"
                    else:
                        description = motd_data or "无描述"

                    return {
                        "version": {"name": version_name_raw, "protocol": protocol_raw if protocol_raw is not None else 0},
                        "players": {"online": players_data.get("online", 0), "max": players_data.get("max", 0), "sample": sample},
                        "description": description,
                        "icon": data.get("icon"),
                        "latency_ms": round((time.perf_counter() - _t0) * 1000),
                        "source": "api",
                    }
                else:
                    # 措辞注意: 这是 mcstatus.io 探测节点的视角——目标服务器可能其实在线(例如探测节点被
                    # Hypixel 这类带防护的大型服务器屏蔽, 或 API 自身故障), 回退场景下此错误仅入日志, 最终仍返回直连错误
                    return {"error": "API 探测报告服务器离线"}
            else:
                return {"error": f"API 请求失败: {resp.status}"}
    except asyncio.TimeoutError:
        return {"error": "API 请求超时"}
    except Exception as e:
        return {"error": f"API 查询失败: {str(e)}"}


# ============================================================
# Minecraft SRV 记录解析: 直连查询支持 SRV 重定向
# 与原版客户端行为一致: 输入纯域名且未显式指定端口(默认 25565)时, 
# 先查询 _minecraft._tcp.<host> 的 SRV 记录, 命中则按 target:port 建立连接, 
# 握手包仍携带用户输入的原始地址; 查不到或查询失败则回退直连 A 记录. 
# 结果不做缓存: 每次直连查询都实时发起 SRV 解析, 避免 DNS 记录变更后的时效问题. 
# ============================================================
# 审计 F016: 直连状态响应 JSON 字节数上限(带 favicon 的真实响应通常 < 64KB)
STATUS_JSON_MAX_BYTES = 128 * 1024
SRV_LOOKUP_TIMEOUT = 1.5   # 单个 DNS 解析器的 UDP 超时(秒, 多解析器并发竞速取最快者)
_SRV_RESOLVERS_CACHE: List[str] = []                          # 解析器列表进程内缓存(懒加载, 避免新增导入期副作用)


def _is_ip_address(host: str) -> bool:
    """判断是否为 IP 字面量(IPv4 点分十进制, 或含冒号的 IPv6), IP 地址无需 SRV 解析"""
    if ":" in host:
        return True
    parts = host.split(".")
    return len(parts) == 4 and all(p.isdigit() and 0 <= int(p) <= 255 for p in parts)


def _split_address_params(address: str) -> Tuple[str, str]:
    """拆分地址主体与查询参数, 支持 'host?_id=ID' 和 'ID@host' 两种写法

    Minecraft 26.4 起服务器可用 allowed-connection-ids 限制连接, 客户端在地址后携带
    ?_id=ID(或简写 ID@host) 才能看到状态并加入. 返回 (主体, 参数串):
    'example.com:25565?_id=abc' -> ('example.com:25565', '_id=abc').
    """
    authority, _sep, params = address.strip().partition("?")
    if "@" in authority:
        conn_id, _, authority = authority.rpartition("@")
        conn_id = conn_id.strip()
        if conn_id:
            id_param = f"_id={quote(conn_id, safe='')}"
            params = f"{id_param}&{params}" if params else id_param
    return authority.strip(), params.strip()


def _get_srv_resolvers() -> List[str]:
    """组装 SRV 查询的解析器列表: 系统 DNS 优先(Linux/macOS 读 /etc/resolv.conf), 公共 DNS 兜底(国内优先)"""
    global _SRV_RESOLVERS_CACHE
    if _SRV_RESOLVERS_CACHE:
        return _SRV_RESOLVERS_CACHE
    resolvers: List[str] = []
    try:
        for line in Path("/etc/resolv.conf").read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] == "nameserver":
                resolvers.append(parts[1])
    except OSError:
        pass
    resolvers += [r for r in ("223.5.5.5", "119.29.29.29", "1.1.1.1", "8.8.8.8") if r not in resolvers]
    _SRV_RESOLVERS_CACHE = resolvers[:5]   # 最多 5 个, 控制并发 UDP 包数量
    return _SRV_RESOLVERS_CACHE


def _dns_read_name(data: bytes, offset: int) -> Tuple[str, int]:
    """解析 DNS 报文中的域名(支持 0xC0 压缩指针), 返回 (域名, 读取结束偏移)"""
    labels: List[str] = []
    end = offset            # 未跳转指针时, 读取结束位置就是名字自身的末尾
    jumped = False
    visited = set()
    while True:
        if offset >= len(data):
            raise ValueError("DNS 域名越界")
        length = data[offset]
        if length & 0xC0 == 0xC0:              # 压缩指针: 低 6 位 + 下一字节构成报文内偏移
            if offset + 1 >= len(data):
                raise ValueError("DNS 指针越界")
            if not jumped:
                end = offset + 2
            pointer = ((length & 0x3F) << 8) | data[offset + 1]
            if pointer in visited:             # 防压缩指针成环
                raise ValueError("DNS 压缩指针成环")
            visited.add(pointer)
            offset = pointer
            jumped = True
            continue
        offset += 1
        if length == 0:
            if not jumped:
                end = offset
            break
        if offset + length > len(data):
            raise ValueError("DNS 标签越界")
        labels.append(data[offset:offset + length].decode("ascii", "replace"))
        offset += length
    return ".".join(labels), end


def _srv_query_sync(host: str, resolver: str, timeout: float) -> Tuple[int, List[Tuple[int, int, int, str]]]:
    """向单个 DNS 解析器发起 SRV 查询(同步 UDP, 经 asyncio.to_thread 调用, 不阻塞事件循环)

    返回 (rcode, 记录列表), 记录元素为 (priority, weight, port, target). 
    rcode 3(NXDOMAIN) 与 0(NOERROR) 都是明确答案; 报文解析异常按空结果处理; 
    网络层异常(超时/不可达)原样抛出, 由调用方竞速等待其余解析器. 
    """
    qid = random.randint(0, 0xFFFF)
    full_name = f"_minecraft._tcp.{host}"   # Minecraft SRV 记录固定挂在这个前缀下
    qname = b"".join(bytes([len(p)]) + p.encode("ascii") for p in full_name.split(".")) + b"\x00"
    query = struct.pack(">HHHHHH", qid, 0x0100, 1, 0, 0, 0) + qname + struct.pack(">HH", 33, 1)  # QTYPE=33 SRV, IN
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(timeout)
        sock.sendto(query, (resolver, 53))
        deadline = time.monotonic() + timeout
        while True:                            # 丢弃 ID 不匹配的迟到响应
            remain = deadline - time.monotonic()
            if remain <= 0:
                raise socket.timeout("SRV 查询超时")
            sock.settimeout(remain)
            data, resp_addr = sock.recvfrom(4096)
            # 审计 F040: 只接受所查询解析器 :53 的应答, 丢弃任意来源的伪造应答
            if resp_addr[0] != resolver or resp_addr[1] != 53:
                continue
            if len(data) < 12:
                continue
            rid, flags, qdcount, ancount, _ns, _ar = struct.unpack(">HHHHHH", data[:12])
            if rid != qid or not flags & 0x8000:   # 非本次请求的响应, 或不是应答报文
                continue
            rcode = flags & 0x000F
            offset = 12
            records: List[Tuple[int, int, int, str]] = []
            try:
                for _ in range(qdcount):           # 跳过 Question 区
                    _name, offset = _dns_read_name(data, offset)
                    offset += 4
                for _ in range(ancount):
                    _name, offset = _dns_read_name(data, offset)
                    if offset + 10 > len(data):
                        break
                    rtype, _rclass, _ttl, rdlength = struct.unpack(">HHIH", data[offset:offset + 10])
                    offset += 10
                    if rtype == 33 and rdlength >= 6:  # 只关心 SRV 记录
                        priority, weight, port = struct.unpack(">HHH", data[offset:offset + 6])
                        target, _ = _dns_read_name(data, offset + 6)   # target 可能用压缩指针指向报文其他位置
                        records.append((priority, weight, port, target))
                    offset += rdlength
                return rcode, records
            except ValueError:
                return rcode, []
    finally:
        sock.close()


async def _resolve_minecraft_srv(host: str) -> Optional[Tuple[str, int]]:
    """查询 _minecraft._tcp.<host> SRV 记录, 返回 (target, port); 无记录或失败返回 None(调用方回退直连 A 记录)

    多解析器并发竞速, 谁先给出明确答案(NXDOMAIN/NOERROR)用谁; 
    不做任何缓存: 每次调用都实时发起 DNS 解析, 保证 SRV 记录变更即时生效. 
    """
    # 审计 F042: 多解析器并发经默认线程池执行, 峰值占用 5 线程 × 至多 1.5s;
    # 窗口短且受控, 不引入专用线程池(避免额外复杂度)
    task_resolver = {}
    for r in _get_srv_resolvers():
        t = asyncio.create_task(asyncio.to_thread(_srv_query_sync, host, r, SRV_LOOKUP_TIMEOUT))
        task_resolver[t] = r
    pending = set(task_resolver)
    srv: Optional[Tuple[str, int]] = None
    definitive = False
    # 审计 F015: 外层协程被取消时, finally 保证全部解析器任务被回收, 不留孤儿任务
    try:
        while pending and not definitive:
            done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                try:
                    rcode, records = task.result()
                except Exception as e:                 # 单个解析器超时/不可达, 竞速等待其余解析器
                    logger.debug(f"[MOTD] SRV 查询解析器 {task_resolver[task]} 失败: {e}")
                    continue
                if rcode not in (0, 3):                # SERVFAIL 等不算明确答案, 竞速等待其余解析器
                    continue
                definitive = True
                if rcode == 0 and records:
                    priority, weight, port, target = sorted(records, key=lambda rec: (rec[0], -rec[1]))[0]
                    target = target.rstrip(".").lower()
                    if target and port > 0:
                        srv = (target, port)
                break
    finally:
        for task in pending:
            task.cancel()

    if not definitive:
        return None
    if srv:
        logger.debug(f"[MOTD] SRV 解析成功: {host} -> {srv[0]}:{srv[1]}")
    else:
        logger.debug(f"[MOTD] 无 SRV 记录, 直连 A 记录: {host}")
    return srv


async def query_java_server_direct(host: str, port: int = JAVA_DEFAULT_PORT, timeout: int = 5) -> Dict[str, Any]:
    """直接查询 Java 版服务器状态(asyncio 异步 TCP, 不阻塞事件循环)"""

    # 26.4 起地址可带查询参数(如 ?_id=ID): 连接与 DNS 只用主机名, 握手包原样携带参数
    connect_host, _sep, params = host.partition('?')
    handshake_host = host.strip()

    def _pack_varint(value: int) -> bytes:
        result = b""
        while True:
            byte = value & 0x7F
            value >>= 7
            if value:
                result += struct.pack("B", byte | 0x80)
            else:
                result += struct.pack("B", byte)
                break
        return result

    async def _unpack_varint(reader: asyncio.StreamReader) -> int:
        result = 0
        for i in range(5):
            data = await reader.readexactly(1)
            byte = data[0]
            result |= (byte & 0x7F) << (7 * i)
            if not (byte & 0x80):
                return result
        raise ValueError("变长整数过大")

    def _pack_data(data: bytes) -> bytes:
        return _pack_varint(len(data)) + data

    async def _do_query() -> Dict[str, Any]:
        # SRV 解析: 输入纯域名且未显式指定端口(默认 25565)时, 先查 _minecraft._tcp.<host> 的
        # SRV 记录(与原版客户端一致), 命中则连接 SRV 目标; 握手包仍携带用户输入的原始地址
        target_host, target_port = connect_host, port
        if port == JAVA_DEFAULT_PORT and not _is_ip_address(target_host):
            srv = await _resolve_minecraft_srv(target_host)
            if srv:
                target_host, target_port = srv
        reader, writer = await asyncio.open_connection(target_host, target_port)
        try:
            # 发送握手包
            handshake_data = (
                _pack_varint(_HANDSHAKE_PROTOCOL) +  # 协议版本: 映射表最新真实协议号(真实客户端发自身真实协议; -1 是探测惯例值, 会被 Via 屏蔽下界标记且可能被部分严格实现断连)
                _pack_data(handshake_host.encode('utf-8')) +
                struct.pack('>H', port) +
                _pack_varint(1)  # 状态请求
            )
            packet = _pack_varint(0) + handshake_data
            writer.write(_pack_data(packet))

            # 发送状态请求
            writer.write(_pack_data(_pack_varint(0)))
            await writer.drain()

            # 读取响应长度
            await _unpack_varint(reader)
            await _unpack_varint(reader)

            # 读取 JSON 长度
            json_length = await _unpack_varint(reader)

            # 审计 F016: 上限校验, 防恶意服务器在超时窗口内用超大声明撑爆内存
            if json_length > STATUS_JSON_MAX_BYTES:
                raise ValueError(f"状态响应过大({json_length} 字节), 已拒绝")

            # 读取 JSON 数据
            json_data = await reader.readexactly(json_length)

            return json.loads(json_data.decode('utf-8'))
        finally:
            writer.close()
            # 审计 F043: 确保 TLS/传输缓冲释放完整(半关闭异常无害)
            try:
                await writer.wait_closed()
            except Exception:
                pass

    try:
        _t0 = time.perf_counter()
        data = await asyncio.wait_for(_do_query(), timeout=timeout)
        if isinstance(data, dict):
            # 服务器图标: 直连 JSON 的 favicon 字段(base64 data URI)
            data["icon"] = data.get("icon") or data.get("favicon")
            data["latency_ms"] = round((time.perf_counter() - _t0) * 1000)
            data["source"] = "direct"
            # 审计 F018: version/players 必须是 dict, 畸形形状归一为空 dict,
            # 避免下游 _format_response/_parse_version 在 try 外崩溃
            if not isinstance(data.get("version"), dict):
                data["version"] = {}
            if not isinstance(data.get("players"), dict):
                data["players"] = {}
            return data
        # 服务器返回了合法 JSON 但不是对象(如数组/字符串), 无法作为状态解析
        return {"error": "状态响应格式异常(非 JSON 对象)"}
    except asyncio.TimeoutError:
        return {"error": "连接超时, 请检查服务器地址和端口是否正确"}
    except socket.gaierror:
        return {"error": "无法解析服务器地址, 请检查主机名是否正确"}
    except ConnectionRefusedError:
        return {"error": "连接被拒绝, 服务器可能未运行或端口不正确"}
    except (asyncio.IncompleteReadError, ConnectionResetError) as e:
        # 服务器在状态响应前断开: 启用 allowed-connection-ids 时, 缺少或错误 _id 就是这个表现
        if params:
            return {"error": "连接被服务器关闭, 请检查连接 ID(?_id= 或 ID@地址)是否正确"}
        return {"error": f"查询失败: {str(e)}"}
    except Exception as e:
        return {"error": f"查询失败: {str(e)}"}


async def query_java_server(host: str, port: int = JAVA_DEFAULT_PORT, timeout: int = 5, use_api: bool = True) -> Dict[str, Any]:
    """查询 Java 版服务器状态: TCP 直连优先, 失败后用剩余死线回退 API(统一死线语义)

    - timeout 即本函数的总耗时上限: 直连内部自限 timeout; 直连失败后 API 仅获得
      死线剩余部分(timeout - 已耗时), 全程无外层总闸、无固定超时值、无 ±N 加减; 
    - use_api=False 时仅直连查询, 不触发 API 回退; 
    - API 仅作为直连失败后的兜底保险: 直连可达时(绝大多数场景)零 API 请求, 
      不浪费 mcstatus.io 配额(其限流为每 IP 5 请求/秒); 
    - 版本名原样展示, 协议号不参与任何判断(显示层只消费 version.name 与 supportedVersions); 
    - 直连失败且 API 也失败(或死线耗尽无回退窗口)时, 返回直连的错误信息(对用户更有指向性); 
    - 返回结果的 latency_ms 统一修正为**端到端总耗时**(含直连尝试与 API 回退等待), 
      与用户实际等待时长一致. 
    """
    _t0 = time.perf_counter()

    def _stamp(result: Dict[str, Any]) -> Dict[str, Any]:
        # 端到端耗时修正: 覆盖采用支自带的 latency_ms(直连=其 RTT 段耗时, API=其 HTTP 耗时),
        # 使显示值包含失败回退的等待, 更符合实际等待时长
        if isinstance(result, dict) and "error" not in result:
            result["latency_ms"] = round((time.perf_counter() - _t0) * 1000)
        return result

    # 第一优先: 直连查询(内部自限 timeout, 网络层异常均归一为 {"error": ...})
    direct_result = await query_java_server_direct(host, port, timeout)
    if "error" not in direct_result:
        # 直连成功: 立即返回, 不发起任何 API 请求
        logger.debug(f"[MOTD] 直连查询成功: name='{direct_result.get('version', {}).get('name', '')}'")
        return _stamp(direct_result)

    if not use_api:
        return direct_result

    # 带连接 ID 等参数时 API 无法携带, 回退必然失败, 不再消耗剩余死线与配额
    if "?" in host:
        logger.debug("[MOTD] 地址带查询参数, 跳过 API 回退")
        return direct_result

    # 直连失败: 用死线剩余部分回退 API(总死线仍为 timeout, 无固定值)
    # 顺序 await 而非 create_task: 外层取消自然传播进当前协程, 无需手动回收子任务(替代旧竞速版的 F017 手动回收)
    remaining = timeout - (time.perf_counter() - _t0)
    if remaining <= 0:
        # 直连耗满整个死线(典型为被墙/防火墙静默丢包导致的挂起), API 无时间窗, 直接返回直连错误
        logger.info(f"[MOTD] 直连失败({direct_result.get('error')})且死线已耗尽, 无 API 回退窗口")
        return direct_result

    logger.info(f"[MOTD] 直连失败({direct_result.get('error')}), 回退 API 查询(剩余死线 {remaining:.1f}s)")
    api_result = await query_java_server_api(host, port, timeout=remaining)
    if "error" not in api_result:
        logger.info(f"[MOTD] API 回退成功({api_result.get('latency_ms')}ms)")
        return _stamp(api_result)
    logger.info(f"[MOTD] API 回退也失败({api_result.get('error')}), 采用直连错误")

    # 两支都失败: 返回直连的错误信息(对用户更有指向性)
    return direct_result


# NetherNet 信令状态响应体上限: 官方字段固定且很小, 64KB 足够, 超出部分不读(防御异常大包)
_BEDROCK_NETHERNET_JSON_MAX_BYTES = 64 * 1024

# SO_LINGER 结构体: Windows 为两个 u_short, 其他平台为两个 int; (1, 0) 表示关闭时发 RST
_SO_LINGER_ABORT = struct.pack('HH' if os.name == 'nt' else 'ii', 1, 0)

# NetherNet TLS 上下文(懒创建): 只读公开的服务器状态、不含凭据, 故跳过证书校验
_NETHERNET_TLS_CTX: Optional[ssl.SSLContext] = None


def _nethernet_tls_context() -> ssl.SSLContext:
    """返回跳过证书校验的 TLS 上下文(懒创建, 不给模块导入增加副作用)"""
    global _NETHERNET_TLS_CTX
    if _NETHERNET_TLS_CTX is None:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False   # 自建信令多为自签证书, 且这里不是安全通道用途
        ctx.verify_mode = ssl.CERT_NONE
        _NETHERNET_TLS_CTX = ctx
    return _NETHERNET_TLS_CTX


def _bedrock_to_int(value, default: int = 0) -> int:
    """把状态字段归一为 int: RakNet 串与部分 NetherNet 实现都可能给字符串(审计 F008)"""
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _bedrock_nethernet_get(host: str, port: int, timeout: float,
                           use_tls: bool) -> Optional[Dict[str, Any]]:
    """请求 NetherNet 信令端点 GET /v1/join, 成功返回响应 JSON, 失败返回 None

    同步实现(http.client, 标准库), 由 query_bedrock_server 在工作线程中调用.
    """
    conn = None
    sock = None
    deadline = time.monotonic() + timeout

    def _arm_timeout() -> None:
        # http.client 的 timeout 是"每次 socket 操作"的预算, 不是整支的总预算:
        # 慢速逐字节返回的服务端能让读取反复续命 → 每次阻塞前按绝对死线重设,
        # 保证这一支自身在 query_timeout 内结束(统一死线语义, 不留长寿 daemon 线程)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise socket.timeout("NetherNet 信令请求超出死线")
        sock.settimeout(remaining)

    try:
        if use_tls:
            # 自建信令端点常用自签证书(游戏客户端本身就是首次信任 TOFU 模式),
            # 这里只读取公开的服务器状态、不含任何凭据, 故跳过证书校验
            conn = http.client.HTTPSConnection(
                host, port, timeout=timeout, context=_nethernet_tls_context())
        else:
            conn = http.client.HTTPConnection(host, port, timeout=timeout)
        conn.connect()
        # 保留 socket 引用: 响应带 Connection: close 时 http.client 会在 getresponse()
        # 里把自己那份引用置空, 但 socket 对象仍可调整超时(文件对象持有底层 fd)
        sock = conn.sock
        # 服务端可能先关连接: 正常关闭会在**服务端端口**留下 TIME_WAIT, 而 BDS 绑定
        # 该端口时不用 SO_REUSEADDR, Linux 上 60 秒内重启会静默起不来 → 主动 RST
        # 关闭连接, 不在服务器端口上留下 TIME_WAIT(Crafty 曾踩到同一坑). 代价是
        # 反向代理/WAF 可能把这次 RST 记为一次连接异常(状态查询本身不涉及凭据)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, _SO_LINGER_ABORT)
        _arm_timeout()
        conn.request("GET", "/v1/join", headers={
            "Accept": "application/json",
            "Accept-Encoding": "identity",   # 不解压: 少数 WAF 会无视协商强行 gzip
            "User-Agent": f"astrbot-minecraft-motd/{PLUGIN_VERSION}",
            "Connection": "close",
        })
        _arm_timeout()
        response = conn.getresponse()
        status = response.status
        # read1 每次只做一轮底层 recv, 不会在单次调用里循环续命; 配合逐块重设超时,
        # 滴灌型响应(每 N 秒吐一字节)也无法把这一支拖过死线
        chunks: List[bytes] = []
        read_bytes = 0
        while read_bytes < _BEDROCK_NETHERNET_JSON_MAX_BYTES and not response.isclosed():
            try:
                _arm_timeout()
            except TimeoutError:
                raise
            except OSError:
                # 已读完全部正文时 http.client 会释放底层 socket, 此时无需再读
                break
            chunk = response.read1(min(4096, _BEDROCK_NETHERNET_JSON_MAX_BYTES - read_bytes))
            if not chunk:
                break
            chunks.append(chunk)
            read_bytes += len(chunk)
        body = b"".join(chunks)
        if not 200 <= status < 300:
            logger.debug(f"[MOTD] NetherNet 信令({host}:{port}, tls={use_tls})返回 HTTP {status}")
            return None
        data = json.loads(body.decode('utf-8', errors='ignore'))
        if not isinstance(data, dict):
            logger.debug("[MOTD] NetherNet 信令响应不是 JSON 对象, 已忽略")
            return None
        return data
    except Exception as e:
        logger.debug(f"[MOTD] NetherNet 信令查询失败({host}:{port}, tls={use_tls}): {e}")
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _query_bedrock_nethernet(host: str, port: int, timeout: float,
                            use_tls: bool) -> Optional[Dict[str, Any]]:
    """查询 NetherNet(基岩版新传输层)服务器状态, 失败返回 None

    BDS 26.50 起默认 transport=nethernet, 26.60 起只支持 nethernet: 这类服务器不再
    回应 RakNet UDP ping, 而是在同一个 TCP 端口上用 HTTP 提供服务器信息:
    GET /v1/join → {"name","protocol","version","level","players","maxPlayers","gameType"}
    (Mojang 官方 NetherNet 信令文档, 也正是游戏客户端服务器列表显示的内容)

    明文 HTTP 与 HTTPS 由调用方各起一支并行探测: BDS 内置信令默认明文, 而 Geyser/
    反向代理与多数公共服务器只接受 HTTPS(明文请求直接 400/426), 串行会白白多等一轮.
    耗时(latency_ms)由调用方按端到端统一盖章, 这里不填.
    """
    data = _bedrock_nethernet_get(host, port, timeout, use_tls=use_tls)
    if data is None:
        return None

    name = str(data.get("name") or "").strip()
    version = str(data.get("version") or "").strip()
    protocol = _bedrock_to_int(data.get("protocol"))
    if not name and protocol <= 0:
        # 既没有名称也没有协议号: 不像 NetherNet 信令(可能只是同端口上的别的 HTTP 服务)
        logger.debug(f"[MOTD] NetherNet 信令响应缺少 name/protocol, 已忽略: {data}")
        return None

    logger.debug(f"[MOTD] NetherNet 信令原始数据(tls={use_tls}): {data}")
    return {
        "edition": "MCPE",
        "motd": name or "无描述",
        "protocol": protocol,
        # 版本名原样展示, 但长度封顶: 该字段服务器完全可控, 超长会把卡片渲染放大到几万像素
        "version": (version or "未知")[:40],
        "online_players": _bedrock_to_int(data.get("players")),
        "max_players": _bedrock_to_int(data.get("maxPlayers")),
        # NetherNet 信令不下发 serverId(仅 RakNet 应答含), 保持字段形态一致
        "server_id": "未知",
        "source": "bedrock_nethernet",
    }


def _query_bedrock_raknet(host: str, port: int, timeout: float) -> Dict[str, Any]:
    """RakNet Unconnected Ping 查询(基岩版 26.50 之前的传统 UDP 传输)

    同步 socket 实现, 由 query_bedrock_server 在工作线程中调用.
    """
    sock = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(timeout)
        _t0 = time.perf_counter()

        # 发送 Unconnected Ping(RakNet 规范: ID(1B) + 时间(8B) + MAGIC(16B) + 客户端 GUID(8B))
        # MAGIC 为规范常量, 缺失会被校验 MAGIC 的主流 BDS 系服务器静默丢弃(审计 F004)
        _RAKNET_MAGIC = b'\x00\xff\xff\x00\xfe\xfe\xfe\xfe\xfd\xfd\xfd\xfd\x12\x34\x56\x78'
        ping_data = (
            b'\x01'
            + struct.pack('>Q', int(time.time() * 1000))
            + _RAKNET_MAGIC
            + struct.pack('>Q', 0)  # 客户端 GUID, 无状态查询用固定占位值
        )
        sock.sendto(ping_data, (host, port))

        # 接收响应
        data, addr = sock.recvfrom(2048)
        # 审计 F040: 只接受目标主机的应答, 丢弃局域网内其它主机的伪造应答
        if addr[0] != socket.gethostbyname(host):
            raise OSError("收到非目标主机的 UDP 应答, 已丢弃")
        _latency_ms = round((time.perf_counter() - _t0) * 1000)

        # 解析响应
        if len(data) < 35:
            return {"error": "响应数据无效"}

        # 跳过头部
        server_info = data[35:].decode('utf-8', errors='ignore').split(';')

        if len(server_info) >= 6:
            return {
                "edition": server_info[0],
                "motd": server_info[1],
                "protocol": _bedrock_to_int(server_info[2]),
                "version": server_info[3],
                "online_players": _bedrock_to_int(server_info[4]),
                "max_players": _bedrock_to_int(server_info[5]),
                "server_id": server_info[6] if len(server_info) > 6 else "未知",
                "latency_ms": _latency_ms,
                "source": "bedrock_udp",
            }
        else:
            return {"error": "无法解析服务器响应"}

    except socket.timeout:
        return {"error": "连接超时, 请检查服务器地址和端口是否正确"}
    except Exception as e:
        return {"error": f"查询失败: {str(e)}"}
    finally:
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass


def query_bedrock_server(host: str, port: int = BEDROCK_DEFAULT_PORT, timeout: int = 5) -> Dict[str, Any]:
    """同步查询基岩版服务器状态: 并行探测 RakNet / NetherNet(HTTP+TLS), 采用先给结果的一支

    基岩版存在两种互不兼容的传输形态: 旧服务器只回应 RakNet UDP ping(不监听 TCP),
    26.50+ 默认、26.60+ 只支持 NetherNet(只在 TCP 上提供 HTTP 信令, 不回应 UDP).
    串行探测会让第一支耗满死线、第二支永远没有窗口(被防火墙丢包时尤其明显), 因此三支
    并行启动、各自按 timeout 自限(注意: DNS 解析与多地址 connect 重试不受 socket 超时约束,
    极端双栈环境下单支最坏可达约 2×timeout; 外层只等第一支成功, 用户侧耗时仍受 timeout 约束),
    外层只等"第一支成功", 整体墙钟不超过一个 query_timeout (统一死线). 明文 HTTP 与 HTTPS 各一支: BDS 内置信令默认明文, 公共服务器多是只收 HTTPS.

    全部失败时返回 RakNet 的错误(原有提示更贴近"没开服/端口不对"的常见情形).

    注意: 本函数为同步实现, 调用方必须经 asyncio.to_thread 移入线程执行, 直接在事件
    循环中调用会阻塞事件循环(v2.3.0 曾误标 async def, 导致 to_thread 只创建协程
    不执行, 基岩查询 100% 失败 —— 审计 F009).
    """
    _t0 = time.perf_counter()
    _results: "queue.Queue[Tuple[str, Dict[str, Any]]]" = queue.Queue()

    def _probe(_name: str, _probe_fn):
        try:
            _result = _probe_fn()
        except Exception as e:
            _result = {"error": f"查询失败: {str(e)}"}
        if not isinstance(_result, dict):
            # NetherNet 分支不可用时会返回 None, 归一为错误, 避免下游按 dict 判断
            _result = {"error": f"{_name} 无有效响应"}
        _results.put((_name, _result))

    # 三支都是 daemon 线程: 先成功的一支返回后, 其余会在自己的死线/socket 超时后自然结束
    _probes = (
        ("raknet", lambda: _query_bedrock_raknet(host, port, timeout)),
        ("nethernet", lambda: _query_bedrock_nethernet(host, port, timeout, use_tls=False)),
        ("nethernet-tls", lambda: _query_bedrock_nethernet(host, port, timeout, use_tls=True)),
    )
    started = 0
    for _probe_name, _probe_fn in _probes:
        try:
            threading.Thread(target=_probe, args=(_probe_name, _probe_fn),
                             name=f"motd-bedrock-{_probe_name}", daemon=True).start()
            started += 1
        except RuntimeError as e:
            # 线程耗尽等极端情况: 少启动一支就少一份结果, 其余支照常裁决
            logger.warning(f"[MOTD] 基岩版传输探测线程启动失败({_probe_name}): {e}")

    fallback_error: Optional[Dict[str, Any]] = None
    finished = 0
    while finished < started:
        remaining = timeout - (time.perf_counter() - _t0)
        if remaining <= 0:
            break
        try:
            _name, _result = _results.get(timeout=remaining)
        except queue.Empty:
            break
        finished += 1
        if "error" not in _result:
            # 端到端耗时: 含其它支并行探测的时间, 与用户实际等待一致
            _result["latency_ms"] = round((time.perf_counter() - _t0) * 1000)
            logger.debug(f"[MOTD] 基岩版传输探测命中: {_name}")
            return _result
        logger.debug(f"[MOTD] 基岩版传输探测失败: {_name} → {_result.get('error')}")
        if _name == "raknet":
            fallback_error = _result

    return fallback_error or {"error": "连接超时, 请检查服务器地址和端口是否正确"}


def parse_sub_servers_config(config_str: str) -> list:
    """
    解析子服配置字符串
    格式: 服务器名:host:port,服务器名:host:port
    返回: [{"name": "lobby", "host": "127.0.0.1", "port": 25566}, ...]
    """
    if not config_str or not config_str.strip():
        return []

    servers = []
    for index, item in enumerate(config_str.split(","), start=1):
        item = item.strip()
        if not item:
            continue
        # 端口后可跟查询参数(26.4 连接 ID): 名称:host:port?_id=ID
        target, _sep, params = item.partition("?")
        target = target.strip()
        params = params.strip()

        parts = target.split(":")
        if len(parts) == 3:
            name, host, port_str = parts
            try:
                port = int(port_str)
                # 审计 F047: 端口范围与非空字段校验
                if not (1 <= port <= 65535) or not name.strip() or not host.strip():
                    raise ValueError("端口越界或名称/地址为空")
                host = host.strip()
                if params:
                    host = f"{host}?{params}"
                servers.append({"name": name.strip(), "host": host, "port": port})
            except ValueError:
                logger.warning(f"[MOTD] 子服配置第 {index} 项({name.strip() or '未命名'})解析失败: 名称或地址为空, 或端口无效")
        elif len(parts) == 2:
            # 没有服务器名, 用 host:port 作为名称
            host, port_str = parts
            try:
                port = int(port_str)
                if not (1 <= port <= 65535) or not host.strip():
                    raise ValueError("端口越界或地址为空")
                host = host.strip()
                if params:
                    host = f"{host}?{params}"
                servers.append({"name": f"{host.partition('?')[0]}:{port}", "host": host, "port": port})
            except ValueError:
                logger.warning(f"[MOTD] 子服配置第 {index} 项解析失败: 地址为空或端口无效")
        else:
            logger.warning(f"[MOTD] 子服配置第 {index} 项格式错误, 应为 名称:host:port 或 host:port")

    return servers


async def query_velostat_servers(api_url: str, *, timeout: float) -> Dict[str, Any]:
    """
    通过 velostat HTTP API 查询所有子服状态
    api_url: http://代理IP:port
    返回: {"servers": {"lobby": {...}, "survival": {...}}, "error": None}
    """
    try:
        # 确保 URL 末尾有 /status
        url = api_url.rstrip("/") + "/status"

        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    # 审计 F019: 响应必须是 {子服名: {状态...}} 形状, 非 dict 顶层
                    # 或非 dict 子项一律剔除, 防畸形响应在下游格式化崩溃
                    if not isinstance(data, dict):
                        return {"servers": {}, "error": "velostat 响应格式异常(非 JSON 对象)"}
                    servers = {k: v for k, v in data.items() if isinstance(v, dict)}
                    return {"servers": servers, "error": None}
                else:
                    return {"servers": {}, "error": f"velostat API 请求失败: HTTP {resp.status}"}
    except asyncio.TimeoutError:
        return {"servers": {}, "error": "velostat API 请求超时"}
    except aiohttp.ClientError as e:
        return {"servers": {}, "error": f"velostat API 连接失败: {str(e)}"}
    except Exception as e:
        return {"servers": {}, "error": f"velostat 查询异常: {str(e)}"}


async def query_sub_servers_direct(sub_servers: list, timeout: int = 5, use_api: bool = True) -> Dict[str, Any]:
    """
    直连查询多个子服状态
    sub_servers: [{"name": "lobby", "host": "127.0.0.1", "port": 25566}, ...]
    返回: {"servers": {"lobby": {...}, ...}, "errors": ["...", ...]}
    """
    results = {}
    errors = []

    async def query_one(server_info: Dict[str, Any]) -> tuple:
        name = server_info["name"]
        host = server_info["host"]
        port = server_info["port"]
        try:
            # 统一死线: query_java_server 内部自限, 无需每服外层总闸
            result = await query_java_server(host, port, timeout, use_api)
            if "error" in result:
                return name, None, result['error']
            else:
                return name, result, None
        except asyncio.TimeoutError:
            return name, None, "查询超时"
        except Exception as e:
            return name, None, str(e)

    # 并发查询所有子服
    tasks = [query_one(server) for server in sub_servers]
    task_results = await asyncio.gather(*tasks, return_exceptions=True)

    for result in task_results:
        if isinstance(result, Exception):
            errors.append(str(result))
        else:
            name, data, error = result
            if data:
                results[name] = data
            elif error:
                # 查询失败的子服也保留, 显示连接错误而非静默忽略
                results[name] = {"error": error}
            if error:
                errors.append(f"{name}: {error}")

    return {"servers": results, "errors": errors}


# ============================================================
# HTML 模板: MOTD 服务器状态卡片
# 视觉方向: 像素风
# ============================================================


def _build_dirt_tile_data_uri() -> str:
    """生成 8x8 像素泥土纹理的 SVG data URI(固定种子伪随机, 结果确定)
    用于卡片背景, 模拟 Minecraft 主菜单的泥土方块背景
    """
    rng = random.Random(20260829)
    palette = ['#6B4A2B', '#5F4126', '#7A5432', '#553A21', '#6F4C2E', '#5A3E24', '#825A36', '#4E3620']
    weights = [4, 6, 2, 3, 3, 5, 1, 2]
    rects = []
    for y in range(8):
        for x in range(8):
            c = rng.choices(palette, weights)[0]
            rects.append(f'<rect x="{x}" y="{y}" width="1" height="1" fill="{c}"/>')
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8" '
           'shape-rendering="crispEdges">' + ''.join(rects) + '</svg>')
    return "data:image/svg+xml," + quote(svg, safe="")


_DIRT_TILE = _build_dirt_tile_data_uri()


_MOTD_TEMPLATE_SRC = '''
<!-- astrbot-t2i-shiki-runtime: 本卡片无代码块, 携带此标记 ID 使 AstrBot 跳过注入 1.2MB Shiki 代码高亮运行时,
     上传到云端渲染服务(t2i_endpoint)的体积从 ~1.3MB 降到 ~50KB, 弱机/小水管显著减负 -->
<meta name="viewport" content="width=1280; height=1">
<style>
@import url('https://cdn.jsdelivr.net/npm/@fontsource/press-start-2p@5/index.min.css');
html, body {
    margin: 0; padding: 0;
}
body {
    /* ── 设计 token: MC 调色板 ── */
    --green: #55FF55; --green-xp: #7EFC20; --gold: #FFAA00;
    --red: #FF5555; --aqua: #55FFFF;
    --panel: #3F3F3F; --panel-hi: #757575; --panel-lo: #191919;
    --slot: #2B2B2B; --slot-hi: #141414; --slot-lo: #4E4E4E;
    --ink: #EDEDED; --muted: #A6A6A6;
    --pixel: 'Press Start 2P', 'Microsoft YaHei', monospace;
    --sans: 'Microsoft YaHei', 'PingFang SC', 'Noto Sans SC', sans-serif;
    font-family: var(--sans);
    color: var(--ink);
    width: 1280px;
    box-sizing: border-box;
    padding: 30px;
    background-color: #5A3E24;
    background-image: url("__DIRT_TILE__");
    background-size: 96px 96px;
    image-rendering: pixelated;
    /* 卡片高度: card_height_mode=auto → 100vh(视口高1px, 高度贴内容自适应);
       fixed → 显式固定高度, 观感与 v2.2.0 及以前的固定尺寸一致(矮内容补白, 超出自然撑开) */
    min-height: {{ body_min_height }};
    display: flex;
    flex-direction: column;
}

/* 卡片容器: 拉伸填满 body, 面板再填满卡片 */
.card {
    display: flex;
    flex-direction: column;
    flex: 1 0 auto;
}

/* ── MC GUI 浮雕面板: 上左亮 / 下右暗 ── */
.panel {
    background: var(--panel);
    border-style: solid;
    border-width: 4px;
    border-color: var(--panel-hi) var(--panel-lo) var(--panel-lo) var(--panel-hi);
    padding: 30px 34px 34px;
    box-sizing: border-box;
    flex: 1 0 auto;
    display: flex;
    flex-direction: column;
    min-width: 0;
}
/* ── 物品栏格子槽: 凹陷浮雕(与面板反向) ── */
.slot {
    background: var(--slot);
    border-style: solid;
    border-width: 4px;
    border-color: var(--slot-hi) var(--slot-lo) var(--slot-lo) var(--slot-hi);
    box-sizing: border-box;
    display: flex;
    align-items: center;
    justify-content: center;
}

.head {
    display: flex;
    align-items: center;
    gap: 24px;
    margin-bottom: 24px;
    min-width: 0;
}
.icon-slot {
    width: 112px;
    height: 112px;
    flex: 0 0 auto;
}
.icon-slot img {
    width: 92px;
    height: 92px;
    image-rendering: pixelated;
}
.icon-letter {
    font-family: var(--pixel);
    font-size: 36px;
    color: var(--muted);
    text-shadow: 3px 3px 0 #000;
}
.head-main {
    flex: 1;
    min-width: 0;
}
.addr-row {
    display: flex;
    align-items: center;
    gap: 16px;
    min-width: 0;
}
.addr {
    font-size: 44px;
    line-height: 1.25;
    font-weight: 700;
    color: #fff;
    text-shadow: 3px 3px 0 #000;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    min-width: 0;
}
.badge {
    font-family: var(--pixel);
    font-size: 17px;
    line-height: 1.4;
    padding: 7px 12px;
    background: #191919;
    border: 2px solid var(--accent, var(--muted));
    color: var(--accent, var(--muted));
    letter-spacing: 2px;
    flex: 0 0 auto;
}
.accent-java { --accent: var(--green); }
.accent-bedrock { --accent: var(--gold); }
.accent-proxy { --accent: var(--aqua); }
.meta-row {
    margin-top: 10px;
    font-size: 25px;
    line-height: 1.5;
    color: var(--muted);
    display: flex;
    align-items: center;
    gap: 14px;
    min-width: 0;
    flex-wrap: wrap;
}
.meta-row > span {
    min-width: 0;
    max-width: 100%;
    overflow-wrap: anywhere;
}
.version-text {
    font-size: 28px;
    font-weight: 600;
    color: #EDEDED;
    text-shadow: 1px 1px 0 #191919;
}
.via-tag {
    font-size: 22px;
    color: var(--gold);
    background: rgba(255,170,0,0.12);
    border: 1px solid rgba(255,170,0,0.4);
    padding: 3px 10px;
    flex: 0 0 auto;
}
.head-right {
    flex: 0 0 auto;
    text-align: right;
}
.latency-num {
    font-family: var(--pixel);
    font-size: 36px;
    line-height: 1.4;
    letter-spacing: 0;
    color: var(--green);
    text-shadow: 2px 2px 0 #000;
}
.latency-num.lat-mid { color: var(--gold); }
.latency-num.lat-bad { color: var(--red); }
.latency-label {
    font-size: 24px;
    color: var(--muted);
    letter-spacing: 2px;
    margin-top: 6px;
}

/* ── 聊天框样式 MOTD: 半透明黑底 ── */
.motd-chat {
    background: rgba(0, 0, 0, 0.55);
    border: 2px solid #151515;
    box-shadow: inset 0 0 0 1px #000;
    padding: 20px 26px;
    font-size: 32px;
    line-height: 1.6;
}
.motd-content {
    overflow: hidden;
    display: -webkit-box;
    -webkit-line-clamp: 4;
    -webkit-box-orient: vertical;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
}

/* ── XP 条样式玩家进度条 ── */
.players-block {
    margin-top: 24px;
}
.xp-row {
    display: flex;
    align-items: center;
    gap: 18px;
}
.xp-nums {
    font-family: var(--pixel);
    font-size: 40px;
    line-height: 1.4;
    letter-spacing: 0;
    color: var(--green-xp);
    text-shadow: 2px 2px 0 #000;
    flex: 0 0 auto;
}
.xp-nums .fraction {
    font-size: 26px;
    color: var(--muted);
}
.xp-track {
    flex: 1;
    height: 26px;
    background: #131313;
    border: 2px solid #050505;
    box-shadow: inset 0 2px 0 rgba(255,255,255,0.08);
    box-sizing: border-box;
    min-width: 0;
    overflow: hidden;
}
.xp-fill {
    height: 100%;
    background: repeating-linear-gradient(90deg, #55FF55 0 18px, #43CC43 18px 22px);
    box-shadow: inset 0 3px 0 rgba(255,255,255,0.45), inset 0 -2px 0 rgba(0,0,0,0.3);
}
.xp-pct {
    font-family: var(--pixel);
    font-size: 28px;
    color: var(--green-xp);
    text-shadow: 2px 2px 0 #000;
    flex: 0 0 auto;
    min-width: 90px;
    text-align: right;
}

/* ── 在线玩家头像行(MC Tab 列表风格) ── */
.avatars {
    margin-top: 20px;
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
}
.p-chip {
    display: flex;
    align-items: center;
    gap: 10px;
    background: rgba(0,0,0,0.42);
    border: 2px solid #262626;
    padding: 6px 16px 6px 6px;
    min-width: 0;
    box-sizing: border-box;
    max-width: 100%;
    min-height: 64px;
}
.p-head {
    width: 48px;
    height: 48px;
    image-rendering: pixelated;
    flex: 0 0 auto;
}
.p-fallback {
    width: 48px;
    height: 48px;
    box-sizing: border-box;
    display: flex;
    align-items: center;
    justify-content: center;
    font-family: var(--pixel);
    font-size: 20px;
    flex: 0 0 auto;
}
.p-name {
    font-size: 28px;
    color: #DDD;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    max-width: 200px;
}
.p-more {
    font-family: var(--pixel);
    font-size: 22px;
    color: var(--muted);
    padding: 6px 10px;
    line-height: 1.5;
}

/* ── 错误卡: MC 断开连接界面风格 ── */
.err-body {
    padding: 46px 30px 40px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    flex: 1;
    gap: 26px;
    text-align: center;
}
.err-icon {
    font-size: 66px;
    line-height: 1;
    color: var(--red);
    text-shadow: 3px 3px 0 #000;
}
.err-title {
    font-size: 54px;
    font-weight: 700;
    color: #fff;
    text-shadow: 3px 3px 0 #000;
    max-width: 100%;
    overflow-wrap: anywhere;
}
.err-msg {
    background: rgba(255,85,85,0.08);
    border: 2px solid rgba(255,85,85,0.35);
    padding: 18px 30px;
    font-size: 32px;
    color: #FF9A9A;
    max-width: 760px;
    box-sizing: border-box;
    width: 100%;
    line-height: 1.6;
    overflow-wrap: anywhere;
}
.err-addr {
    font-size: 27px;
    color: var(--muted);
    max-width: 100%;
    overflow-wrap: anywhere;
}

/* ── 页脚: 一行等宽小字 ── */
.foot {
    margin-top: 20px;
    text-align: center;
    font-family: var(--pixel);
    font-size: 15px;
    letter-spacing: 1px;
    color: rgba(255,255,255,0.42);
}
</style>

<div class="card">
{% set card_accent = 'accent-proxy' if badge == 'PROXY' else ('accent-bedrock' if badge == 'BEDROCK' else 'accent-java') %}
<div class="panel {{ card_accent }}">

  {% if is_error %}
  <div class="err-body">
    <div class="err-icon">✖</div>
    <div class="err-title">无法连接到服务器</div>
    <div class="err-msg">{{ error_msg|e }}</div>
    <div class="err-addr">{{ server_address|e }} · {{ edition_label }}</div>
  </div>

  {% else %}
  <div class="head">
    {% if show_server_icon %}
    <div class="slot icon-slot">
      {% if icon %}
      <img src="{{ icon }}" alt="" onerror="this.style.display='none';this.nextElementSibling.style.display='block'">
      <div class="icon-letter" style="display:none">{{ server_address[0]|e|upper }}</div>
      {% else %}
      <div class="icon-letter">{{ server_address[0]|e|upper }}</div>
      {% endif %}
    </div>
    {% endif %}
    <div class="head-main">
      <div class="addr-row">
        <span class="addr">{{ server_address|e }}</span>
        <span class="badge">{{ badge }}</span>
      </div>
      <div class="meta-row">
        <span class="version-text">{{ server_version|e }}</span>
        {% if client_version and client_version != server_version %}<span>支持 {{ client_version|e }}</span>{% endif %}
        {% if via_hint %}<span class="via-tag">{{ via_hint|e }}</span>{% endif %}
      </div>
    </div>
    {% if show_latency and latency_ms is not none %}
    <div class="head-right">
      <div class="latency-num {{ latency_class }}">{{ latency_ms }}ms</div>
      <div class="latency-label">查询延迟</div>
    </div>
    {% endif %}
  </div>

  <div class="motd-chat"><div class="motd-content">{{ motd_html }}</div></div>

  <div class="players-block">
    <div class="xp-row">
      <div class="xp-nums">{{ online_str }}<span class="fraction"> / {{ max_str }}</span></div>
      <div class="xp-track"><div class="xp-fill" style="width: {{ percent }}%"></div></div>
      <div class="xp-pct">{{ percent }}%</div>
    </div>
    {% if show_player_list and (player_list or extra_count > 0) %}
    <div class="avatars">
      {% for p in player_list %}
      <div class="p-chip">
        {% if p.avatar %}
        <img class="p-head" src="{{ p.avatar }}" alt="">
        {% elif p.uuid %}
        <img class="p-head" src="https://mc-heads.net/avatar/{{ p.uuid }}/32" alt=""
             onerror="this.style.display='none';this.nextElementSibling.style.display='flex'">
        <div class="p-fallback" style="display:none; background: rgba(0,0,0,0.5); border: 2px solid {{ p.color }}; color: {{ p.color }}">{{ (p.name or '?')[0]|e|upper }}</div>
        {% else %}
        <div class="p-fallback" style="background: rgba(0,0,0,0.5); border: 2px solid {{ p.color }}; color: {{ p.color }}">{{ (p.name or '?')[0]|e|upper }}</div>
        {% endif %}
        <span class="p-name">{{ p.name|e }}</span>
      </div>
      {% endfor %}
      {% if extra_count > 0 %}<div class="p-chip p-more">+{{ extra_count }}</div>{% endif %}
    </div>
    {% endif %}
  </div>
  {% endif %}

</div>
<div class="foot">{{ footer_text|e }}</div>
</div>
'''

MOTD_HTML_TEMPLATE = _MOTD_TEMPLATE_SRC.replace("__DIRT_TILE__", _DIRT_TILE)


# ============================================================
# HTML 模板: 代理服务器状态卡片(母服 + 子服列表)
# 与主卡片共用同一套设计 token / 泥土背景 / 浮雕面板
# ============================================================

_PROXY_TEMPLATE_SRC = '''
<!-- astrbot-t2i-shiki-runtime: 同主卡片, 携带标记 ID 跳过 1.2MB Shiki 运行时注入, 减小上传体积 -->
<meta name="viewport" content="width=1280; height=1">
<style>
@import url('https://cdn.jsdelivr.net/npm/@fontsource/press-start-2p@5/index.min.css');
html, body {
    margin: 0; padding: 0;
}
body {
    /* ── 设计 token: 与主卡片保持一致 ── */
    --green: #55FF55; --green-xp: #7EFC20; --gold: #FFAA00;
    --red: #FF5555; --aqua: #55FFFF;
    --panel: #3F3F3F; --panel-hi: #757575; --panel-lo: #191919;
    --slot: #2B2B2B; --slot-hi: #141414; --slot-lo: #4E4E4E;
    --ink: #EDEDED; --muted: #A6A6A6;
    --pixel: 'Press Start 2P', 'Microsoft YaHei', monospace;
    --sans: 'Microsoft YaHei', 'PingFang SC', 'Noto Sans SC', sans-serif;
    font-family: var(--sans);
    color: var(--ink);
    width: 1280px;
    box-sizing: border-box;
    padding: 30px;
    background-color: #5A3E24;
    background-image: url("__DIRT_TILE__");
    background-size: 96px 96px;
    image-rendering: pixelated;
    /* 卡片高度: 同主模板, 由 body_min_height 控制(auto=100vh 自适应 / fixed=固定高度) */
    min-height: {{ body_min_height }};
    display: flex;
    flex-direction: column;
}

/* 卡片容器: 拉伸填满 body, 面板再填满卡片 */
.card {
    display: flex;
    flex-direction: column;
    flex: 1 0 auto;
}
.panel {
    background: var(--panel);
    border-style: solid;
    border-width: 4px;
    border-color: var(--panel-hi) var(--panel-lo) var(--panel-lo) var(--panel-hi);
    padding: 30px 34px 34px;
    box-sizing: border-box;
    flex: 1 0 auto;
    display: flex;
    flex-direction: column;
    min-width: 0;
}
.slot {
    background: var(--slot);
    border-style: solid;
    border-width: 4px;
    border-color: var(--slot-hi) var(--slot-lo) var(--slot-lo) var(--slot-hi);
    box-sizing: border-box;
    display: flex;
    align-items: center;
    justify-content: center;
}
.accent-proxy { --accent: var(--aqua); }
.accent-java { --accent: var(--green); }
.accent-bedrock { --accent: var(--gold); }

.head {
    display: flex;
    align-items: center;
    gap: 22px;
    margin-bottom: 22px;
    min-width: 0;
}
.icon-slot {
    width: 104px;
    height: 104px;
    flex: 0 0 auto;
}
.icon-slot img {
    width: 84px;
    height: 84px;
    image-rendering: pixelated;
}
.icon-letter {
    font-family: var(--pixel);
    font-size: 34px;
    color: var(--muted);
    text-shadow: 3px 3px 0 #000;
}
.head-main {
    flex: 1;
    min-width: 0;
}
.addr-row {
    display: flex;
    align-items: center;
    gap: 14px;
    min-width: 0;
}
.addr {
    font-size: 42px;
    line-height: 1.25;
    font-weight: 700;
    color: #fff;
    text-shadow: 3px 3px 0 #000;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    min-width: 0;
}
.badge {
    font-family: var(--pixel);
    font-size: 16px;
    line-height: 1.4;
    padding: 7px 11px;
    background: #191919;
    border: 2px solid var(--accent, var(--muted));
    color: var(--accent, var(--muted));
    letter-spacing: 2px;
    flex: 0 0 auto;
}
.meta-row {
    margin-top: 8px;
    font-size: 25px;
    line-height: 1.5;
    color: var(--muted);
    display: flex;
    align-items: center;
    gap: 14px;
    min-width: 0;
    flex-wrap: wrap;
}
.meta-row > span {
    min-width: 0;
    max-width: 100%;
    overflow-wrap: anywhere;
}
.version-text {
    font-size: 28px;
    font-weight: 600;
    color: #EDEDED;
    text-shadow: 1px 1px 0 #191919;
}
.via-tag {
    font-size: 22px;
    color: var(--gold);
    background: rgba(255,170,0,0.12);
    border: 1px solid rgba(255,170,0,0.4);
    padding: 3px 10px;
    flex: 0 0 auto;
}
.head-right {
    flex: 0 0 auto;
    text-align: right;
}
.latency-num {
    font-family: var(--pixel);
    font-size: 36px;
    line-height: 1.4;
    letter-spacing: 0;
    color: var(--green);
    text-shadow: 2px 2px 0 #000;
}
.latency-num.lat-mid { color: var(--gold); }
.latency-num.lat-bad { color: var(--red); }
.latency-label {
    font-size: 24px;
    color: var(--muted);
    letter-spacing: 2px;
    margin-top: 6px;
}

/* 母服 MOTD: 聊天框样式, 限 2 行 */
.motd-chat {
    background: rgba(0, 0, 0, 0.55);
    border: 2px solid #151515;
    box-shadow: inset 0 0 0 1px #000;
    padding: 16px 24px;
    font-size: 32px;
    line-height: 1.55;
}
.motd-content {
    overflow: hidden;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
}

.xp-row {
    display: flex;
    align-items: center;
    gap: 18px;
    margin-top: 22px;
}
.xp-nums {
    font-family: var(--pixel);
    font-size: 40px;
    line-height: 1.4;
    letter-spacing: 0;
    color: var(--green-xp);
    text-shadow: 2px 2px 0 #000;
    flex: 0 0 auto;
}
.xp-nums .fraction {
    font-size: 26px;
    color: var(--muted);
}
.xp-track {
    flex: 1;
    height: 24px;
    background: #131313;
    border: 2px solid #050505;
    box-shadow: inset 0 2px 0 rgba(255,255,255,0.08);
    box-sizing: border-box;
    min-width: 0;
    overflow: hidden;
}
.xp-fill {
    height: 100%;
    background: repeating-linear-gradient(90deg, #55FF55 0 18px, #43CC43 18px 22px);
    box-shadow: inset 0 3px 0 rgba(255,255,255,0.45), inset 0 -2px 0 rgba(0,0,0,0.3);
}
.xp-pct {
    font-family: var(--pixel);
    font-size: 28px;
    color: var(--green-xp);
    text-shadow: 2px 2px 0 #000;
    flex: 0 0 auto;
    min-width: 90px;
    text-align: right;
}

/* 子服列表 */
.sub-section {
    margin-top: 26px;
}
.sub-title {
    font-size: 28px;
    color: var(--muted);
    letter-spacing: 3px;
    padding-bottom: 10px;
    border-bottom: 2px solid #2A2A2A;
    margin-bottom: 14px;
}
.sub-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 12px;
}
.sub-cell {
    background: rgba(0,0,0,0.38);
    border: 2px solid #262626;
    padding: 14px 16px 15px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    min-width: 0;
    box-sizing: border-box;
    min-height: 142px;
}
.sub-cell.offline {
    opacity: 0.78;
    border-color: #4A3A1A;
}
.sub-cell.error {
    opacity: 0.82;
    border-color: #4A2020;
}
.sub-head {
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
}
.dot {
    width: 12px;
    height: 12px;
    flex: 0 0 auto;
    box-shadow: 2px 2px 0 rgba(0,0,0,0.6);
}
.dot-online { background: var(--green); box-shadow: 0 0 6px rgba(85,255,85,0.7), 2px 2px 0 rgba(0,0,0,0.6); }
.dot-offline { background: var(--gold); }
.dot-error { background: var(--red); box-shadow: 0 0 6px rgba(255,85,85,0.7), 2px 2px 0 rgba(0,0,0,0.6); }
.sub-name {
    font-size: 29px;
    font-weight: 700;
    color: #fff;
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    min-width: 0;
}
.sub-players {
    font-family: var(--pixel);
    font-size: 20px;
    line-height: 1.4;
    letter-spacing: 0;
    color: var(--green-xp);
    flex: 0 0 auto;
}
.sub-players .fraction {
    font-size: 14px;
    color: var(--muted);
}
.mini-track {
    height: 12px;
    background: #131313;
    border: 2px solid #050505;
    box-sizing: border-box;
    overflow: hidden;
    flex: 1;
    min-width: 0;
}
.sub-meter {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-top: auto;
}
.mini-fill {
    height: 100%;
    background: repeating-linear-gradient(90deg, #55FF55 0 9px, #43CC43 9px 12px);
}
.sub-motd {
    font-size: 21px;
    color: #999;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    min-width: 0;
}
.sub-offline-text {
    font-size: 23px;
    color: var(--gold);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}
.sub-error-text {
    font-size: 23px;
    color: #FF6B6B;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    min-width: 0;
}
.sub-more {
    margin-top: 14px;
    text-align: center;
    font-family: var(--sans);
    font-size: 28px;
    color: var(--muted);
}

/* 母服查询失败时的错误块 */
.err-body {
    padding: 26px 10px 10px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    flex: 1;
    gap: 18px;
    text-align: center;
}
.err-title {
    font-size: 46px;
    font-weight: 700;
    color: #fff;
    text-shadow: 3px 3px 0 #000;
    max-width: 100%;
    overflow-wrap: anywhere;
}
.err-msg {
    background: rgba(255,85,85,0.08);
    border: 2px solid rgba(255,85,85,0.35);
    padding: 14px 24px;
    font-size: 28px;
    color: #FF9A9A;
    max-width: 720px;
    box-sizing: border-box;
    width: 100%;
    line-height: 1.6;
    overflow-wrap: anywhere;
}
.err-addr {
    font-size: 25px;
    color: var(--muted);
    max-width: 100%;
    overflow-wrap: anywhere;
}

.foot {
    margin-top: 20px;
    text-align: center;
    font-family: var(--pixel);
    font-size: 15px;
    letter-spacing: 1px;
    color: rgba(255,255,255,0.42);
}
</style>

<div class="card">
<div class="panel accent-proxy">

  {% if proxy.is_error %}
  <div class="head">
    <div class="head-main">
      <div class="addr-row">
        <span class="addr">{{ proxy.address|e }}</span>
        <span class="badge">PROXY</span>
      </div>
    </div>
  </div>
  <div class="err-body">
    <div class="err-title">无法连接到代理服务器</div>
    <div class="err-msg">{{ proxy.error_msg|e }}</div>
    <div class="err-addr">{{ proxy.address|e }}</div>
  </div>

  {% else %}
  <div class="head">
    {% if show_server_icon %}
    <div class="slot icon-slot">
      {% if proxy.icon %}
      <img src="{{ proxy.icon }}" alt="" onerror="this.style.display='none';this.nextElementSibling.style.display='block'">
      <div class="icon-letter" style="display:none">P</div>
      {% else %}
      <div class="icon-letter">P</div>
      {% endif %}
    </div>
    {% endif %}
    <div class="head-main">
      <div class="addr-row">
        <span class="addr">{{ proxy.address|e }}</span>
        <span class="badge">PROXY</span>
      </div>
      <div class="meta-row">
        <span class="version-text">{{ proxy.server_version|e }}</span>
        {% if proxy.via_hint %}<span class="via-tag">{{ proxy.via_hint|e }}</span>{% endif %}
      </div>
    </div>
    {% if show_latency and proxy.latency_ms is not none %}
    <div class="head-right">
      <div class="latency-num {{ proxy.latency_class }}">{{ proxy.latency_ms }}ms</div>
      <div class="latency-label">查询延迟</div>
    </div>
    {% endif %}
  </div>

  <div class="motd-chat"><div class="motd-content">{{ proxy.motd_html }}</div></div>

  <div class="xp-row">
    <div class="xp-nums">{{ proxy.online_str }}<span class="fraction"> / {{ proxy.max_str }}</span></div>
    <div class="xp-track"><div class="xp-fill" style="width: {{ proxy.percent }}%"></div></div>
    <div class="xp-pct">{{ proxy.percent }}%</div>
  </div>
  {% endif %}

  {% if has_sub_servers %}
  <div class="sub-section">
    <div class="sub-title">子服列表 · {{ sub_servers|length }}</div>
    <div class="sub-grid">
    {% for sub in sub_servers %}
    {% if loop.index <= 9 %}
    <div class="sub-cell {% if sub.is_error %}error{% elif sub.is_offline %}offline{% endif %}">
      <div class="sub-head">
        <span class="dot {% if sub.is_error %}dot-error{% elif sub.is_offline %}dot-offline{% else %}dot-online{% endif %}"></span>
        <span class="sub-name">{{ sub.name|e }}</span>
      </div>
      {% if sub.is_error %}
      <div class="sub-error-text">{{ sub.error_msg|e }}</div>
      {% elif sub.is_offline %}
      <div class="sub-offline-text">未启动</div>
      {% else %}
      <div class="sub-motd">{{ sub.motd_html }}</div>
      <div class="sub-meter">
        <div class="mini-track"><div class="mini-fill" style="width: {{ sub.percent }}%"></div></div>
        <span class="sub-players">{{ sub.online_str }}<span class="fraction">/{{ sub.max_str }}</span></span>
      </div>
      {% endif %}
    </div>
    {% endif %}
    {% endfor %}
    </div>
    {% if sub_servers|length > 9 %}
    <div class="sub-more">+{{ sub_servers|length - 9 }} 个子服未显示</div>
    {% endif %}
  </div>
  {% endif %}

</div>
<div class="foot">{{ footer_text|e }}</div>
</div>
'''

PROXY_HTML_TEMPLATE = _PROXY_TEMPLATE_SRC.replace("__DIRT_TILE__", _DIRT_TILE)


@register("astrbot_plugin_minecraft_motd", "MOTD查询", "查询 Minecraft 服务器状态的 AstrBot 插件, 支持 ViaVersion/Velocity/BungeeCord 多版本兼容", PLUGIN_VERSION)
class MOTDPlugin(Star):
    """MOTD 查询插件主类"""

    # 配置缺省兜底: 防止任何时序下 _base_card_context/_send_card_with_fallback 先于 _load_config 访问
    output_mode = "image"
    card_height_mode = "auto"
    
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config
        # 发送闸门: 串行化「渲染+发送」段, 群聊多人同时查询时不再叠加渲染/上传开销(渲染失败有文本回退, 不会永久占用)
        self._send_semaphore = asyncio.Semaphore(1)
        self._avatar_preheat_task: Optional[asyncio.Task] = None  # 启动预热任务(on_astrbot_loaded 调度, terminate 取消)
        self._known_groups: dict[str, str] = {}
        self._group_catalog_ready = False
        self._group_save_task: asyncio.Task | None = None
        self._load_config()
        logger.info(f"[MOTD] 插件初始化完成, 版本 {PLUGIN_VERSION}")

    async def initialize(self):
        try:
            saved_groups = await self.get_kv_data("known_groups", {})
            if isinstance(saved_groups, dict):
                self._known_groups.update({
                    group: name for group, name in saved_groups.items()
                    if self._parse_group_selection(group) and isinstance(name, str)
                })
            await self._load_astrbot_group_names()
        except Exception as e:
            logger.warning(f"[MOTD] 读取已知群聊失败: {e}")
        self._refresh_group_options()
        self._group_catalog_ready = True
        if astrbot_web is not None and (Path(__file__).parent / "views" / "group-config" / "index.html").is_file():
            schema = self.config.schema
            schema["group_default_servers"]["invisible"] = True
            schema["group_query_keywords"]["invisible"] = True
            schema["enable_group_defaults"]["hint"] = "启用后, 请前往插件页面进行后续配置"
            path = "/astrbot_plugin_minecraft_motd/group-settings"
            self.context.register_web_api(path, self._get_group_settings, ["GET"], "读取群配置")
            self.context.register_web_api(path, self._save_group_settings, ["POST"], "保存群配置")

    async def _load_astrbot_group_names(self):
        db = self.context.get_db()
        get_aliases = getattr(db, "get_umo_aliases", None)
        if get_aliases is None:
            return
        platforms = {
            platform.get("id"): platform.get("type")
            for platform in self.context.get_config().get("platform", [])
        }
        for alias in await get_aliases():
            group_key = self._parse_group_selection(alias.umo)
            if group_key is None:
                continue
            bot, session_id = group_key
            platform = platforms.get(bot)
            if platform in ("aiocqhttp", "qq_official", "qq_official_webhook"):
                # QQ 隔离会话使用 发送者ID_群ID. 只移除能核实的发送者前缀.
                sender = alias.creator_sender_id
                prefix = f"{sender}_" if sender else ""
                if prefix and session_id.startswith(prefix) and len(session_id) > len(prefix):
                    group_id = session_id[len(prefix):]
                elif "_" in session_id:
                    continue
                else:
                    group_id = session_id
            elif platform in ("telegram", "discord"):
                group_id = session_id
            else:
                # 其他适配器靠真实消息发现群, 避免把隔离会话 ID 当作群 ID.
                continue
            group = self._group_selection(bot, group_id)
            name = (alias.user_alias or alias.auto_name or "").strip()
            if name:
                self._known_groups[group] = name
            else:
                self._known_groups.setdefault(group, "")

    @staticmethod
    def _group_selection(platform_id: str, group_id: str) -> str:
        return f"{platform_id}:{MessageType.GROUP_MESSAGE.value}:{group_id}"

    @staticmethod
    def _parse_group_selection(value: Any) -> tuple[str, str] | None:
        if isinstance(value, str):
            fields = value.split(":", 2)
            if len(fields) == 3 and fields[0] and fields[2] and fields[1] == MessageType.GROUP_MESSAGE.value:
                return fields[0], fields[2]
        return None

    def _group_choices(self) -> list[tuple[str, str]]:
        groups = self._known_groups.copy()
        for field in ("group_default_servers", "group_query_keywords"):
            entries = self.config.get(field, [])
            if isinstance(entries, list):
                for entry in entries:
                    if isinstance(entry, dict) and self._parse_group_selection(entry.get("group")):
                        groups.setdefault(entry["group"], "")
        choices = []
        for group, name in groups.items():
            bot, _, group_id = group.split(":", 2)
            label = f"{name} ({bot}, {group_id})" if name else f"群 {group_id} ({bot})"
            choices.append((group, label))
        choices.sort(key=lambda item: (item[1].casefold(), item[0]))
        return choices

    def _refresh_group_options(self):
        schema = getattr(self.config, "schema", None)
        if not isinstance(schema, dict):
            return
        choices = self._group_choices()
        for field, template in (("group_default_servers", "group"), ("group_query_keywords", "keyword")):
            picker = schema.get(field, {}).get("templates", {}).get(template, {}).get("items", {}).get("group")
            if picker is not None:
                picker["options"] = [value for value, _ in choices]
                picker["labels"] = [label for _, label in choices]

    def _group_settings_revision(self) -> str:
        settings = [self.config.get(key) for key in ("enable_group_defaults", "group_default_servers", "group_query_keywords")]
        return hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()

    def _group_settings_data(self) -> dict:
        groups = {}
        for field in ("group_default_servers", "group_query_keywords"):
            for group_key, entry, _ in self._iter_group_entries(field):
                group = self._group_selection(*group_key)
                settings = groups.setdefault(group, {
                    "group": group, "java_server": "", "bedrock_server": "",
                    "keyword_routes": [],
                })
                if field == "group_default_servers":
                    for key in ("java_server", "bedrock_server"):
                        if entry.get(key):
                            settings[key] = entry[key]
                    rules = entry.get("keyword_routes", [])
                else:
                    rules = [entry]
                if not isinstance(rules, list):
                    continue
                for rule in rules:
                    if not isinstance(rule, dict):
                        continue
                    address = rule.get("server", "")
                    settings["keyword_routes"].append({
                        "keywords": rule.get("keywords", []),
                        "edition": rule.get("edition", "java"),
                        "server": address,
                        "use_custom_server": rule.get("use_custom_server", field == "group_query_keywords" and bool(address)) is True,
                    })
        return {
            "enabled": self.config.get("enable_group_defaults", False) is True,
            "choices": [{"value": value, "label": label} for value, label in self._group_choices()],
            "groups": list(groups.values()),
            "revision": self._group_settings_revision(),
        }

    async def _get_group_settings(self):
        return astrbot_web.json_response(self._group_settings_data())

    def _validate_group_settings(self, groups: Any) -> list[dict]:
        if not isinstance(groups, list):
            raise ValueError("群配置应为列表.")
        choices = dict(self._group_choices())
        seen_groups = set()
        result = []
        for index, entry in enumerate(groups, start=1):
            label = f"第 {index} 个群配置"
            if not isinstance(entry, dict) or not isinstance(entry.get("group"), str) or entry["group"] not in choices:
                raise ValueError(f"{label}: 请选择群聊.")
            group = entry["group"]
            if group in seen_groups:
                raise ValueError(f"{label}: 同一个群只能添加一次.")
            seen_groups.add(group)
            settings = {"__template_key": "group", "group": group, "keyword_routes": []}
            for field, name, is_java in (("java_server", "Java", True), ("bedrock_server", "基岩", False)):
                address = entry.get(field, "")
                if not isinstance(address, str) or (address.strip() and self._parse_configured_server(address, is_java, label) is None):
                    raise ValueError(f"{label}: {name} 默认地址无效.")
                settings[field] = address.strip()
            rules = entry.get("keyword_routes", [])
            if not isinstance(rules, list):
                raise ValueError(f"{label}: 关键词配置应为列表.")
            for number, rule in enumerate(rules, start=1):
                rule_label = f"{label}的第 {number} 条关键词"
                if not isinstance(rule, dict) or rule.get("edition") not in ("java", "bedrock"):
                    raise ValueError(f"{rule_label}: 请选择服务器类型.")
                is_java = rule["edition"] == "java"
                keywords = rule.get("keywords")
                if not isinstance(keywords, list) or not keywords or any(
                    self._normalize_query_trigger(word, is_java, rule_label) is None for word in keywords
                ):
                    raise ValueError(f"{rule_label}: 请输入有效关键词, 不含空格或斜杠, 并检查内置词的服务器类型.")
                address = rule.get("server", "")
                custom = rule.get("use_custom_server") is True
                if not isinstance(address, str) or (custom and self._parse_configured_server(address, is_java, rule_label) is None):
                    raise ValueError(f"{rule_label}: 请填写有效的查询地址.")
                settings["keyword_routes"].append({
                    "keywords": [word.strip() for word in keywords],
                    "edition": rule["edition"],
                    "use_custom_server": custom,
                    "server": address.strip(),
                })
            result.append(settings)
        return result

    async def _save_group_settings(self):
        payload = await astrbot_web.request.json(default=None)
        if not isinstance(payload, dict) or type(payload.get("enabled")) is not bool:
            return astrbot_web.error_response("群配置格式无效.")
        if payload.get("revision") != self._group_settings_revision():
            return astrbot_web.error_response("群配置已在别处修改, 请重新打开页面后再编辑.", status_code=409)
        updates = {"enable_group_defaults": payload["enabled"]}
        if payload["enabled"]:
            try:
                updates["group_default_servers"] = self._validate_group_settings(payload.get("groups"))
            except ValueError as e:
                return astrbot_web.error_response(str(e))
            updates["group_query_keywords"] = []
        try:
            self._save_config_updates(updates)
        except Exception:
            logger.exception("[MOTD] 保存群配置失败")
            return astrbot_web.error_response("群配置写入失败.", status_code=500)
        self._load_config()
        return astrbot_web.json_response(self._group_settings_data())

    def _remember_group(self, event: AstrMessageEvent):
        if not self._group_catalog_ready or event.get_message_type() != MessageType.GROUP_MESSAGE:
            return
        group_id = event.get_group_id()
        platform_id = event.get_platform_id()
        if not group_id or not platform_id:
            return
        group = self._group_selection(platform_id, str(group_id))
        info = getattr(event.message_obj, "group", None)
        name = str(getattr(info, "group_name", None) or "").strip()
        old_name = self._known_groups.get(group)
        if old_name is not None and (old_name == name or not name):
            return
        self._known_groups[group] = name
        self._refresh_group_options()
        if self._group_save_task is None or self._group_save_task.done():
            self._group_save_task = asyncio.create_task(self._save_known_groups())

    async def _save_known_groups(self):
        try:
            while True:
                snapshot = self._known_groups.copy()
                await self.put_kv_data("known_groups", snapshot)
                if self._known_groups == snapshot:
                    return
        except Exception as e:
            logger.warning(f"[MOTD] 保存已知群聊失败: {e}")
    
    def _load_config(self):
        """加载插件配置"""
        self.enable_group_config = self.config.get("enable_group_defaults", False) is True
        global_defaults, global_keywords = self._migrate_v351_query_config()
        self.global_default_servers: dict[bool, tuple[str, int]] = {}
        self.group_default_servers: dict[tuple[str, str, bool], tuple[str, int]] = {}
        self.keyword_routes: dict[tuple[str, str] | None, dict[str, tuple[bool, tuple[str, int] | None]]] = {}
        if self.enable_group_config:
            self._load_group_config()
            group_keywords = self.config.get("group_query_keywords", [])
            if isinstance(group_keywords, list):
                self._load_keyword_routes(group_keywords, group=True)
        else:
            for is_java, field in _GLOBAL_DEFAULT_SERVER_FIELDS.items():
                address = global_defaults[field]
                if isinstance(address, str) and not address.strip():
                    continue
                target = self._parse_configured_server(address, is_java, field)
                if target is not None:
                    self.global_default_servers[is_java] = target
            self._load_keyword_routes(global_keywords)
        self.enabled_sessions = self.config.get("enabled_sessions", [])
        self.enable_all_sessions = self.config.get("enable_all_sessions", True)
        self.query_timeout = self.config.get("query_timeout", 5)
        self.use_api = self.config.get("use_api", True)

        # 头像/图标预取与磁盘缓存
        self.prefetch_avatars = self.config.get("prefetch_avatars", True)
        self.avatar_cache_ttl = self.config.get("avatar_cache_ttl", AVATAR_TTL_HOURS_DEFAULT)
        # 头像下载失败负缓存(分钟): 钳位 0~1440, 0=关闭负缓存(每次查询都重试)
        raw_neg = self.config.get("avatar_neg_cache_ttl")
        if raw_neg is None:
            raw_neg = NEG_CACHE_TTL_MINUTES_DEFAULT
        try:
            self.avatar_neg_cache_ttl = max(0, min(int(raw_neg), 24 * 60))
        except (TypeError, ValueError):
            self.avatar_neg_cache_ttl = NEG_CACHE_TTL_MINUTES_DEFAULT

        # 卡片显示配置
        self.show_player_list = self.config.get("show_player_list", True)
        self.show_server_icon = self.config.get("show_server_icon", True)
        self.show_latency = self.config.get("show_latency", True)

        # 输出模式: image=渲染像素风图片卡片; text=纯文本(跳过渲染与头像预取, 几乎零开销, 适合 1核1G 低配设备)
        self.output_mode = self.config.get("output_mode", "image")

        # 卡片高度模式: auto=高度贴内容自适应(v2.3.0 起云端视口 height=1 真正生效后的行为);
        # fixed=固定高度(矮内容补白, 观感与 v2.2.0 及以前一致, 不依赖云端视口默认值, 显式 CSS 兜底)
        self.card_height_mode = self.config.get("card_height_mode", "auto")

        # 代理服务器查询配置
        self.query_type = self.config.get("query_type", "normal")
        self.proxy_query_method = self.config.get("proxy_query_method", "velostat")
        self.velostat_api_url = self.config.get("velostat_api_url", "")
        self.sub_servers_config = self.config.get("sub_servers", "")

        # 完整配置摘要由 on_astrbot_loaded 统一输出一行 INFO, 此处仅 DEBUG 留档(避免启动横幅重复刷屏)
        logger.debug(f"[MOTD] 配置加载: 按群配置={'开' if self.enable_group_config else '关'}, "
                     f"查询类型={self.query_type}, 代理方式={self.proxy_query_method}, API回退={'开' if self.use_api else '关'}")
    
    def _iter_group_entries(self, field: str) -> Iterator[tuple[tuple[str, str], dict, str]]:
        entries = self.config.get(field, [])
        if not isinstance(entries, list):
            logger.warning(f"[MOTD] {field} 配置应为列表, 已忽略")
            return

        for index, entry in enumerate(entries, start=1):
            label = f"{field} 第 {index} 项"
            if not isinstance(entry, dict):
                logger.warning(f"[MOTD] {label} 配置无效, 已忽略")
                continue
            group_key = self._read_group_key(entry, label)
            if group_key is not None:
                yield group_key, entry, label

    def _read_group_key(self, entry: dict, label: str) -> tuple[str, str] | None:
        group_key = self._parse_group_selection(entry.get("group"))
        if group_key is None:
            logger.warning(f"[MOTD] {label} 未选择有效的群聊, 已忽略")
        return group_key

    def _parse_configured_server(self, address: Any, is_java: bool, label: str) -> tuple[str, int] | None:
        if isinstance(address, str):
            address = address.strip()
            if address.startswith("[") and address.endswith("]"):
                address = address[1:-1]
            if address and not re.search(r"[\s/]", address):
                try:
                    host, port = self._parse_server_address(address, is_java=is_java, strict_port=True)
                except ValueError:
                    pass
                else:
                    if host and 1 <= port <= 65535:
                        return host, port
        logger.warning(f"[MOTD] {label} 的服务器地址无效, 已忽略")
        return None

    def _load_group_config(self) -> None:
        for group_key, entry, label in self._iter_group_entries("group_default_servers"):
            for field, is_java in (("java_server", True), ("bedrock_server", False)):
                address = entry.get(field, "")
                if isinstance(address, str) and not address.strip():
                    continue
                target = self._parse_configured_server(address, is_java, f"{label} 的 {field}")
                if target is not None:
                    self.group_default_servers[(*group_key, is_java)] = target
            rules = entry.get("keyword_routes", [])
            if isinstance(rules, list):
                self._load_keyword_routes(rules, group_key=group_key)

    def _migrate_v351_query_config(self) -> tuple[dict[str, Any], list]:
        defaults = {field: self.config.get(field, "") for field in _GLOBAL_DEFAULT_SERVER_FIELDS.values()}
        configured = self.config.get("keyword_routes", [])
        routes = configured if isinstance(configured, list) else []
        if self.config.get("config_v351_migrated") is True:
            return defaults, routes

        if not any(defaults.values()):
            host = self.config.get("default_server", "")
            port = self.config.get("default_port", JAVA_DEFAULT_PORT)
            if isinstance(host, str) and host.strip() and type(port) is int and 1 <= port <= 65535:
                defaults = dict.fromkeys(defaults, self._format_address(host.strip(), port))
        if not routes:
            routes = self._v351_keyword_entries()

        try:
            self._save_config_updates({
                **defaults,
                "keyword_routes": routes,
                "config_v351_migrated": True,
            })
        except Exception as e:
            logger.error(f"[MOTD] 保存 v3.5.1 查询配置迁移失败: {e}", exc_info=True)
        return defaults, routes

    def _save_config_updates(self, updates: dict):
        previous = {key: self.config[key] for key in updates if key in self.config}
        self.config.update(updates)
        try:
            self.config.save_config()
        except Exception:
            for key in updates.keys() - previous.keys():
                self.config.pop(key)
            self.config.update(previous)
            raise

    def _load_keyword_routes(
        self, entries: list, *, group: bool = False, group_key: tuple[str, str] | None = None,
    ) -> None:
        field = "群配置的关键词" if group_key is not None else "group_query_keywords" if group else "keyword_routes"
        for index, entry in enumerate(entries, start=1):
            label = f"{field} 第 {index} 项"
            if not isinstance(entry, dict):
                logger.warning(f"[MOTD] {label} 配置无效, 已忽略")
                continue
            key = group_key
            if group:
                key = self._read_group_key(entry, label)
                if key is None:
                    continue
            edition = entry.get("edition", "java")
            if edition not in ("java", "bedrock"):
                logger.warning(f"[MOTD] {label} 的服务器类型无效, 已忽略")
                continue
            words = entry.get("keywords")
            if not isinstance(words, list) or not words:
                logger.warning(f"[MOTD] {label} 未填写关键词, 已忽略")
                continue
            is_java = edition == "java"
            address = entry.get("server", "")
            target = None
            # 原生群关键词表单以地址是否留空来选择查询目标.
            custom = group and (not isinstance(address, str) or bool(address.strip()))
            if entry.get("use_custom_server", custom) is True:
                target = self._parse_configured_server(address, is_java, label)
                if target is None:
                    continue

            routes = self.keyword_routes.setdefault(key, {})
            route = (is_java, target)
            for word in words:
                trigger = self._normalize_query_trigger(word, is_java, label)
                if trigger is None:
                    continue
                if routes.setdefault(trigger, route) != route:
                    logger.warning(f"[MOTD] {label} 的关键词 {trigger!r} 重复, 保留第一条有效配置")

    def _get_group_key(self, event: AstrMessageEvent) -> tuple[str, str] | None:
        if not self.enable_group_config or event.get_message_type() != MessageType.GROUP_MESSAGE:
            return None
        # 隔离对话可能改写 session_id, 原始群 ID 不受影响.
        group_id = event.get_group_id()
        if group_id:
            return event.get_platform_id(), str(group_id)
        return None

    def _get_default_target(self, event: AstrMessageEvent, is_java: bool) -> tuple[str, int] | None:
        if self.enable_group_config:
            group_key = self._get_group_key(event)
            return self.group_default_servers.get((*group_key, is_java)) if group_key is not None else None
        return self.global_default_servers.get(is_java)

    @staticmethod
    def _format_address(host: str, port: int) -> str:
        base, sep, params = host.partition("?")
        address = f"[{base.strip('[]')}]:{port}" if ":" in base else f"{base}:{port}"
        return f"{address}?{params}" if sep else address

    def _format_display_address(self, host: str, port: int) -> str:
        """展示用地址: 去掉查询参数(如 26.4 连接 ID), 只显示主机与端口

        保存配置仍用 _format_address(保留参数, 否则重启后 _id 丢失).
        """
        return self._format_address(host.partition("?")[0], port)

    def _redact_address_text(self, text: str, host: str, port: int) -> str:
        """把异常文本中可能出现的完整地址替换为脱敏地址, 避免连接 ID 泄露到回复或日志"""
        display = self._format_display_address(host, port)
        for raw in (self._format_address(host, port), host):
            if raw and raw != display:
                text = text.replace(raw, display)
        return text

    @staticmethod
    def _normalize_query_trigger(word: Any, is_java: bool, label: str) -> str | None:
        trigger = word.strip().lower() if isinstance(word, str) else ""
        if not re.fullmatch(r"[^\s/]+", trigger) or trigger in _ADMIN_TRIGGERS:
            logger.warning(f"[MOTD] {label} 中有无效触发词, 已忽略: {word!r}")
            return None
        if _DEFAULT_QUERY_TRIGGERS.get(trigger, is_java) != is_java:
            logger.warning(f"[MOTD] {label} 中的内置触发词服务器类型不符, 已忽略: {word!r}")
            return None
        return trigger

    def _v351_keyword_entries(self) -> list[dict]:
        entries = []
        seen = set()
        for key, defaults, edition in (
            ("java_triggers", _DEFAULT_JAVA_TRIGGERS, "java"),
            ("bedrock_triggers", _DEFAULT_BEDROCK_TRIGGERS, "bedrock"),
        ):
            configured = self.config.get(key)
            words = configured if isinstance(configured, list) else defaults
            keywords = []
            for word in words:
                trigger = self._normalize_query_trigger(word, edition == "java", key)
                if trigger is not None and trigger not in seen:
                    seen.add(trigger)
                    keywords.append(word.strip())
            if keywords:
                entries.append({
                    "__template_key": "keyword",
                    "edition": edition,
                    "keywords": keywords,
                    "use_custom_server": False,
                    "server": "",
                })
        return entries

    async def _query_by_trigger(self, event: AstrMessageEvent, trigger: str, server: str) -> bool:
        group_key = self._get_group_key(event)
        if self.enable_group_config and group_key is None:
            return False
        route = self.keyword_routes.get(group_key, {}).get(trigger)
        if route is None:
            return False
        is_java, keyword_target = route
        await self._do_motd_query(event, server, is_java=is_java, keyword_target=keyword_target)
        return True

    def _is_admin(self, event: AstrMessageEvent) -> bool:
        """检查用户是否为管理员"""
        try:
            astrbot_config = self.context.get_config()
            if astrbot_config:
                admins = astrbot_config.get("admins_id", [])
                sender_id = event.get_sender_id()
                return sender_id in admins
        except Exception as e:
            logger.error(f"[MOTD] 管理员检查失败: {e}", exc_info=True)
        return False
    
    def _check_session_allowed(self, event: AstrMessageEvent) -> bool:
        """检查会话是否允许使用插件

        按群配置的可用范围已经由群关键词决定, 此时白名单停用.
        配置页会同时隐藏白名单选项, 值保留在配置里, 关闭按群配置后恢复生效.
        """
        if self.enable_group_config or self.enable_all_sessions:
            return True
        session_id = event.unified_msg_origin
        return session_id in self.enabled_sessions
    
    def _is_slash_message(self, event: AstrMessageEvent) -> bool:
        """判断消息是否为斜杠指令消息(以 / 开头)

        背景(审计 F011): AstrBot WakingCheckStage 会在唤醒时把 wake_prefix(默认 '/')从
        event.message_str 中剥离, 因此斜杠处理器内用 message_str.startswith('/') 判断
        永远为 False, 四个斜杠指令曾因此全部不可达。这里改为检查消息链首段原始文本
        (首段不会被框架修改), 与 on_message 的跳过逻辑共用同一事实来源。
        """
        try:
            message_chain = event.message_obj.message
            if message_chain and len(message_chain) > 0:
                first_seg = message_chain[0]
                if hasattr(first_seg, 'text') and first_seg.text and first_seg.text.startswith('/'):
                    return True
        except Exception:
            pass
        return False

    def _parse_server_address(self, address: str, is_java: bool = True, *, strict_port: bool = False) -> tuple[str, int]:
        """
        解析服务器地址和端口
        如果用户指定了地址但不带端口, 使用标准端口(Java 25565 / 基岩 19132)
        地址可带查询参数(26.4 连接 ID: host?_id=ID 或 ID@host), 参数仅保留在 Java 地址中
        """
        authority, params = _split_address_params(address)
        # 裸 IPv6(多个 ':' 且无方括号)不含端口信息, 整体视作 host(审计 F049/F058)
        if ':' in authority and authority.count(':') > 1 and not authority.lstrip().startswith('['):
            host, port = authority.strip('[]'), (JAVA_DEFAULT_PORT if is_java else BEDROCK_DEFAULT_PORT)
        elif ':' in authority:
            host, port_str = authority.rsplit(':', 1)
            try:
                port = int(port_str)
            except ValueError:
                if strict_port:
                    raise
                port = JAVA_DEFAULT_PORT if is_java else BEDROCK_DEFAULT_PORT
            host = host.strip('[]')
        else:
            host = authority
            port = JAVA_DEFAULT_PORT if is_java else BEDROCK_DEFAULT_PORT
        if params:
            if is_java:
                host = f"{host}?{params}"
            else:
                logger.debug(f"[MOTD] 基岩版地址忽略查询参数: ?{params}")
        return host, port
    
    def _format_motd(self, motd_data: Any, _depth: int = 0) -> str:
        """格式化 MOTD 文本(审计 F050: 递归展开嵌套 extra, 支持 translate 组件)"""
        if _depth > 20:
            return ""
        if isinstance(motd_data, str):
            return motd_data
        elif isinstance(motd_data, dict):
            text = motd_data.get("text", "") or motd_data.get("fallback", "")
            if not text and motd_data.get("translate"):
                # translate 组件: 取 translate 键占位(无本地化环境下的合理降级)
                text = str(motd_data.get("translate"))
            for item in motd_data.get("extra", []) or []:
                text += self._format_motd(item, _depth + 1)
            return text
        elif isinstance(motd_data, list):
            text = ""
            for item in motd_data:
                text += self._format_motd(item, _depth + 1)
            return text
        return str(motd_data)
    
    def _parse_version(self, version_info: Dict[str, Any]) -> Tuple[str, str, str]:
        """
        解析版本信息: 版本名原样展示(服务端发来啥用啥), 不使用协议号
        返回: (服务器版本, 支持的客户端版本, 代理/多版本提示)
        支持范围来源: 版本名中的版本 token / supportedVersions 数组(经映射表翻译)
        版本名仅剥离 § 格式码与多余空白(格式码是控制字符非内容, 版本行不渲染颜色), 其余一字不改
        """
        # 审计 F022: mcstatus.io 可能返回 version=null, 防御非 dict 输入
        if not isinstance(version_info, dict):
            version_info = {}
        raw_name = (version_info.get("name") or "").strip()
        version_name = re.sub(r"\s+", " ", re.sub(r"§.", "", raw_name)).strip()
        name_lower = version_name.lower()
        # ── 1. 代理/多版本检测(启发式, 仅影响"支持"段与标签, 不影响版本名展示) ──
        proxy_name = ""
        is_multi_version = False
        detect_reason = ""

        # 1a. 版本名包含已知代理软件名
        for kw, display_name in _PROXY_KEYWORDS.items():
            if kw in name_lower:
                proxy_name = display_name
                is_multi_version = True
                detect_reason = f"关键词匹配: '{kw}'"
                logger.debug(f"[MOTD] 代理检测命中: '{kw}' -> {display_name}")
                break

        # 1b. 版本名包含范围格式(如 "1.7.2-1.21.11"、"1.8 - 26.1"、"1.8 / 1.21")
        if not is_multi_version and version_name:
            range_match = re.search(r'(' + _VERSION_TOKEN_SRC + r')[\w.]*\s*[-~–/]\s*(' + _VERSION_TOKEN_SRC + r')', version_name)
            if range_match:
                is_multi_version = True
                detect_reason = f"范围格式: '{range_match.group(0)}'"
                logger.debug(f"[MOTD] 多版本检测命中范围格式: '{range_match.group(0)}'")

        # 1c. 版本名列出多个版本(如 "1.7.x, 1.8.x, ..., 1.21.x")
        if not is_multi_version and version_name:
            version_matches = _VERSION_RE.findall(version_name)
            if len(version_matches) >= 4:
                is_multi_version = True
                detect_reason = f"多版本列举: {len(version_matches)}个版本"
                logger.debug(f"[MOTD] 多版本检测命中列举: {version_matches}")

        # ── 2. 解析支持范围(来源一: 版本名; 来源二: ViaVersion supportedVersions 数组) ──
        min_supported_version = ""
        max_supported_version = ""
        sv_hint_used = False
        supported_raw = version_info.get("supportedVersions") if isinstance(version_info, dict) else None
        has_supported = isinstance(supported_raw, list) and len(supported_raw) > 0
        if is_multi_version or has_supported:
            # 来源一: 版本名中的版本 token(审计 F003: '.x' 尾段规范化, '26' 单段大版本接受)
            all_versions = [_norm_ver_token(v) for v in _VERSION_RE.findall(version_name)]
            mc_versions = [v for v in all_versions if _is_mc_version_token(v)]
            # 来源二: ViaVersion send-supported-versions=true 时上报的协议号数组
            # (审计 F051: 官方字段, 值为协议号 int 列表, 经映射表翻译为可读版本)
            sv_versions = []
            if has_supported:
                for proto_id in supported_raw:
                    try:
                        display, major = PROTOCOL_VERSION_MAP.get(int(proto_id), ("", ""))
                    except (TypeError, ValueError):
                        continue
                    if display:
                        sv_versions.append(major or display)
                if sv_versions and len(set(sv_versions)) >= 2 and not is_multi_version:
                    is_multi_version = True
                    detect_reason = f"ViaVersion supportedVersions 数组({len(sv_versions)} 个协议)"
                    sv_hint_used = True
                    logger.debug(f"[MOTD] 多版本检测命中 supportedVersions: {sv_versions}")
            mc_versions.extend(sv_versions)
            logger.debug(f"[MOTD] 版本范围解析: all_versions={all_versions}, sv={sv_versions}, mc_versions={mc_versions}")
            if mc_versions:
                max_supported_version = max(mc_versions, key=_ver_sort_key)
                min_supported_version = min(mc_versions, key=_ver_sort_key)

        # ── 3. 构建显示结果: 版本名原样, 协议号不参与 ──
        server_version = version_name if version_name else "未知"
        if is_multi_version:
            if min_supported_version and max_supported_version and min_supported_version != max_supported_version:
                client_version = f"{min_supported_version} ~ {max_supported_version}"
            elif max_supported_version:
                client_version = f"≤ {max_supported_version}"
            else:
                client_version = server_version
        else:
            # 普通服务器: 与 server_version 相同, 模板据此隐藏"支持"段
            client_version = server_version

        # ── 4. 代理/多版本提示 ──
        if is_multi_version:
            if sv_hint_used:
                via_hint = "ViaVersion"
            elif proxy_name:
                via_hint = f"{proxy_name}"
            else:
                via_hint = "多版本客户端"
        else:
            via_hint = ""

        logger.debug(f"[MOTD] 版本解析输出: server='{server_version}', client='{client_version}', "
                     f"via_hint='{via_hint}', is_multi_version={is_multi_version}, detect_reason='{detect_reason}'")

        return server_version, client_version, via_hint

    def _motd_to_html(self, motd_data: Any, max_length: int = 0) -> str:
        """将 MOTD 数据转换为带颜色/格式的 HTML(段式解析)
        支持: §0-§f 颜色码、§l/§o/§n/§m 格式码、§r 重置、JSON 组件树(含 extra 递归)
        max_length > 0 时, 超过该字符数的纯文本会被截断(丢弃样式信息)
        """
        # 长度预检: 提取纯文本, 超长则降级为截断后的纯字符串
        if max_length > 0:
            if isinstance(motd_data, (dict, list)):
                plain = self._format_motd(motd_data)
            else:
                plain = str(motd_data)
            # 视觉长度按剔除 § 码后的文本计算, 截断后丢弃样式
            plain_visible = _MOTD_SECTION_RE.sub('', plain)
            if len(plain_visible) > max_length:
                motd_data = plain_visible[:max_length] + '…'

        segments = []
        try:
            _parse_motd_segments(motd_data, _default_motd_state(), segments)
            html = _render_motd_segments(segments)
        except Exception as e:  # 含 RecursionError(解析深度已封顶, 此处为兜底)
            # 审计 F013: 畸形组件树不再让异常逃逸到查询主流程(调用点在 try 之外)
            logger.warning(f"[MOTD] MOTD 组件树解析失败, 降级纯文本: {e}")
            segments = []
            html = ""
        if html:
            return html
        # 空结果兜底: 输出转义后的纯文本
        fallback = self._format_motd(motd_data) if isinstance(motd_data, (dict, list)) else str(motd_data)
        return _html_escape(fallback or "")

    def _base_card_context(self) -> Dict[str, Any]:
        """构建卡片模板公共上下文(三个分支共用: 主卡 / 错误卡 / 代理卡)"""
        return {
            "icon": None,
            "latency_ms": None, "latency_class": "",
            "source_label": "",
            "query_time": time.strftime("%Y-%m-%d %H:%M"),
            "show_player_list": self.show_player_list,
            "show_server_icon": self.show_server_icon,
            "show_latency": self.show_latency,
            # 卡片高度: auto→100vh(云端视口 height=1 生效, 高度贴内容); fixed→720px 显式固定
            # (固定值不依赖云端视口默认值; 矮内容补白, 超出自然撑开, 与 v2.2.0 及以前观感一致)
            "body_min_height": "720px" if self.card_height_mode == "fixed" else "100vh",
        }

    @staticmethod
    def _players_percent(online: int, max_players: int) -> int:
        """计算玩家占用百分比(0-100, 上限 100, 无人数上限时为 0)"""
        try:
            online, max_players = int(online), int(max_players)
        except (ValueError, TypeError):
            return 0
        if max_players <= 0:
            return 0
        return max(0, min(100, round(online / max_players * 100)))

    @staticmethod
    def _latency_class(latency_ms: Optional[int]) -> str:
        """延迟分级样式: <1000ms 绿 / <3000ms 金 / 其余红"""
        if latency_ms is None:
            return ""
        if latency_ms < 1000:
            return "lat-good"
        if latency_ms < 3000:
            return "lat-mid"
        return "lat-bad"

    def _build_footer_text(self, result: Dict[str, Any], ctx: Dict[str, Any]) -> str:
        """构建页脚文本: 查询延迟 · 数据源 · 时间(按配置开关与数据可用性裁剪)"""
        # 结果中的延迟尚未写入上下文时补写(错误分支等场景)
        if ctx.get("latency_ms") is None and result.get("latency_ms") is not None:
            ctx["latency_ms"] = result.get("latency_ms")
        ctx["latency_class"] = self._latency_class(ctx.get("latency_ms"))
        parts = []
        if self.show_latency and ctx.get("latency_ms") is not None:
            parts.append(f"{ctx['latency_ms']}ms")
        source = result.get("source", "")
        if source:
            ctx["source_label"] = _SOURCE_LABELS.get(source, source)
            parts.append(ctx["source_label"])
        parts.append(ctx["query_time"])
        return " · ".join(parts)

    @staticmethod
    def _emoji(event: AstrMessageEvent, key: str) -> str:
        """按场景返回文本前缀 emoji. 

        全平台统一使用 Unicode emoji(含 QQ 官方平台): 实测 QQ 官方各消息通道
        (markdown/content)均不渲染 <emoji:id> 内嵌格式(前者剥离、后者透传字面量), 
        统一 Unicode 方案保证所有平台显示稳定. event 参数保留以备未来按平台定制. 
        """
        return EMOJI_MAP.get(key, "")

    @staticmethod
    def _plain_chain(event: AstrMessageEvent, text: str):
        """构建强制纯文本通道的消息链. 

        AstrBot 默认把文本走 markdown(msg_type=2) 通道发送: 无 markdown 权限的
        机器人会发送失败, 有权限的也会丢失纯文本排版 → 这里强制 use_markdown(False)
        走 content 纯文本通道, Unicode emoji 在该通道显示最稳定. 
        其他平台: plain_result 本就是纯文本, use_markdown(False) 无副作用;
        旧版 AstrBot 若无该 API 则原样返回(行为与之前一致). 
        """
        chain = event.plain_result(text)
        use_md = getattr(chain, "use_markdown", None)
        if callable(use_md):
            try:
                chain = use_md(False)
            except Exception:
                pass
        return chain

    async def _send_card_with_fallback(self, event: AstrMessageEvent, template: str,
                                       context: Dict[str, Any], build_text) -> bool:
        """统一降级发送层: 
        0. output_mode == "text"(低配设备)→ 跳过渲染, 直接发文本; 
        1. 渲染模板并发送图片(发送闸门串行 + 60 秒渲染超时, 云端渲染不可达时不再无限等待); 
        2. 失败 → 发送文本回退(Unicode emoji, 强制 content 纯文本通道); 
        3. 仍失败 → 仅记日志, 不抛出(绝不阻塞主流程). 
        build_text: callable(context) -> str, 构建回退文本
        """
        if self.output_mode == "text":
            try:
                # 审计 F023: 发送通道 30s 兜底(与渲染 60s 同族例外), 防挂起
                await asyncio.wait_for(
                    event.send(self._plain_chain(event, build_text(context))), timeout=30)
                return True
            except Exception as e:
                logger.error(f"[MOTD] 文本发送失败(放弃): {e}", exc_info=True)
            return False
        try:
            async with self._send_semaphore:
                # type=png: 官方 t2i 服务默认 jpeg q40 会涂抹像素风细节; PNG 无损(服务端会忽略 png 的 quality)
                # 60s 超时: AstrBot 云端渲染的 POST 无超时, 云端拥堵/不可达时最长可挂数分钟, 这里兜底回退文本, 也避免长时间占住发送闸门
                url = await asyncio.wait_for(
                    self.html_render(template, context, options={"full_page": True, "type": "png"}),
                    timeout=60,
                )
                # 审计 F023: 图片发送 30s 兜底 —— 发送位于 _send_semaphore 闸门内,
                # 通道挂起时会永久占住闸门导致全插件卡片发送瘫痪
                await asyncio.wait_for(event.send(event.image_result(url)), timeout=30)
            return True
        except Exception as e:
            logger.error(f"[MOTD] 图片渲染/发送失败, 回退到文本: {e}", exc_info=True)
        try:
            text = build_text(context)
        except Exception as e:
            # 审计 F054: 回退文本构建失败不应让异常逃出统一发送层
            logger.error(f"[MOTD] 回退文本构建失败: {e}", exc_info=True)
            text = "查询结果构建失败(详见服务端日志)"
        try:
            await asyncio.wait_for(
                event.send(self._plain_chain(event, text)), timeout=30)
            return True
        except Exception as e:
            logger.error(f"[MOTD] 文本回退发送失败(放弃): {e}", exc_info=True)
        return False

    def _resolve_icon(self, result: Dict[str, Any], server_address: str) -> Optional[str]:
        """服务器图标缓存策略: 
        本次查询带图标 → 写入/刷新磁盘缓存并返回; 
        未带图标 → 回退显示上一次成功获取的缓存图标(图标缓存无 TTL 门限, 永久保留最后成功值; 无则 None, 渲染为首字母占位块)
        地址带查询参数(如连接 ID)时以 host:port 作缓存键, 参数不进入缓存文件名
        """
        cache_key = server_address.partition("?")[0]
        icon = result.get("icon")
        if icon:
            if not _is_valid_icon_data_uri(icon):
                # 审计 F001: 恶意服务器可在 icon 字段注入任意字符串, 校验不过直接丢弃
                logger.warning(f"[MOTD] 服务器上报图标未通过校验, 已丢弃: {cache_key}")
            else:
                cache_server_icon(cache_key, icon)
                return icon
        cached = get_cached_server_icon(cache_key)
        if cached:
            logger.debug(f"[MOTD] 本次查询未返回图标, 使用磁盘缓存图标: {cache_key}")
        return cached

    def _format_response(self, result: Dict[str, Any], server_address: str, is_java: bool = True,
                         avatars: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        """格式化查询结果为 HTML 模板上下文字典

        avatars: 预取的玩家头像映射(缓存键 -> data URI), 由 _do_motd_query 在查询后预取; 
                为空时玩家列表仅携带 UUID, 由渲染端在线拉取(旧行为)
        """
        if "error" in result:
            logger.debug(f"[MOTD] 格式化错误结果: server='{server_address}', error='{result['error']}'")
            ctx = self._base_card_context()
            ctx.update({
                "is_error": True, "is_java": is_java,
                "server_address": server_address,
                "error_msg": result["error"],
                "edition_label": "Java" if is_java else "Bedrock",
                "badge": "JAVA" if is_java else "BEDROCK",
                "footer_text": ctx["query_time"],
            })
            return ctx

        if is_java:
            version_info = result.get("version", {})
            players_info = result.get("players", {})
            description = result.get("description", "无描述")

            # 弱机友好: 人数多的服务器样例可能极长, 只记前 8 个, 避免格式化超大字符串白白消耗 CPU/日志体积
            _sample_preview = (players_info.get("sample") or [])[:8]
            logger.debug(f"[MOTD] Java 版原始数据: version={version_info}, "
                        f"players={players_info.get('online', 0)}/{players_info.get('max', 0)}, 样例(前8)={_sample_preview}")

            server_version, client_version, via_hint = self._parse_version(version_info)
            motd_html = self._motd_to_html(description, max_length=100)
            online = players_info.get("online", 0)
            max_players = players_info.get("max", 0)
            sample = players_info.get("sample", []) or []
            # 玩家样例列表: 最多显示 8 个, 其余计入 +N
            player_list = []
            for p in sample[:8]:
                if isinstance(p, dict):
                    name = p.get("name") or "未知"
                    uuid = _safe_uuid(p.get("uuid") or p.get("id") or "")
                else:
                    name, uuid = str(p), ""
                entry = {"name": name, "uuid": uuid, "color": _player_color(name)}
                if avatars:
                    avatar_uri = avatars.get(_avatar_cache_key(uuid, name))
                    if avatar_uri:
                        entry["avatar"] = avatar_uri
                player_list.append(entry)
            extra_count = len(sample) - 8 if len(sample) > 8 else 0

            logger.debug(f"[MOTD] 格式化结果: server_version='{server_version}', client_version='{client_version}', "
                        f"players={online}/{max_players}, via_hint='{via_hint}'")

            ctx = self._base_card_context()
            ctx.update({
                "is_error": False, "is_java": True,
                "server_address": server_address,
                "edition_label": "Java", "badge": "JAVA", "icon": self._resolve_icon(result, server_address),
                "server_version": server_version,
                "client_version": client_version,
                "via_hint": via_hint,
                "online": online, "max_players": max_players,
                "online_str": f"{online:,}", "max_str": f"{max_players:,}",
                "percent": self._players_percent(online, max_players),
                "player_list": player_list, "extra_count": extra_count,
                "motd_html": motd_html,
            })
            ctx["footer_text"] = self._build_footer_text(result, ctx)
            return ctx
        else:
            motd_html = self._motd_to_html(result.get("motd", "无描述"), max_length=100)
            # 版本名服务器完全可控: 过长会把卡片渲染放大到几万像素(占满发送闸门), 统一封顶
            server_version = str(result.get("version", "未知"))[:40]
            # 防御: 上游理论上有 str 人数的可能(审计 F008, 现已在 query 层归一, 此处兜底)
            try:
                online = int(result.get("online_players", 0))
            except (TypeError, ValueError):
                online = 0
            try:
                max_players = int(result.get("max_players", 0))
            except (TypeError, ValueError):
                max_players = 0

            logger.debug(f"[MOTD] 基岩版原始数据: {result}")
            logger.debug(f"[MOTD] 基岩版格式化结果: version='{server_version}', players={online}/{max_players}")

            ctx = self._base_card_context()
            ctx.update({
                "is_error": False, "is_java": False,
                "server_address": server_address,
                "edition_label": "Bedrock", "badge": "BEDROCK", "icon": result.get("icon"),
                "server_version": server_version,
                "client_version": server_version,
                "online": online, "max_players": max_players,
                "online_str": f"{online:,}", "max_str": f"{max_players:,}",
                "percent": self._players_percent(online, max_players),
                "player_list": [], "extra_count": 0,
                "motd_html": motd_html,
            })
            ctx["footer_text"] = self._build_footer_text(result, ctx)
            return ctx

    async def _do_motd_query(
        self, event: AstrMessageEvent, server: str = "", is_java: bool = True,
        *, keyword_target: tuple[str, int] | None = None,
    ):
        """执行 MOTD 查询的核心逻辑"""
        server_display = _split_address_params(server)[0]
        logger.info(f"[MOTD] 开始查询: server='{server_display}', is_java={is_java}, 超时={self.query_timeout}s, 会话={event.unified_msg_origin}")

        # 检查会话权限
        if not self._check_session_allowed(event):
            logger.info("[MOTD] 会话不在白名单中")
            return

        is_proxy = self.query_type == "proxy" and is_java
        if server and server.strip():
            target = self._parse_server_address(server.strip(), is_java=is_java)
        else:
            target = keyword_target or self._get_default_target(event, is_java)
        if target is None:
            server_label = "代理服务器" if is_proxy else "服务器"
            edition = "Java" if is_java else "基岩"
            config_help = (
                f"或联系管理员在插件页面设置本群{edition}默认地址"
                if self.enable_group_config else
                f"或联系管理员在插件配置中设置{edition}默认查询地址"
            )
            await event.send(self._plain_chain(event,
                f"{self._emoji(event, 'fail')} 未设置默认服务器\n"
                f"请在查询触发词后加空格和{server_label}地址(可带端口)\n"
                f"{config_help}"
            ))
            return
        server, port = target
        logger.debug(f"[MOTD] 查询目标: {self._format_display_address(server, port)}")
        if is_proxy:
            await self._do_proxy_query(event, server, port)
            return

        server_address = self._format_display_address(server, port)

        # 发送查询中提示(best-effort: 失败不阻塞主查询流程)
        try:
            await event.send(self._plain_chain(event,
                f"{self._emoji(event, 'searching')} 正在查询..."))
        except Exception as e:
            logger.debug(f"[MOTD] 查询中提示发送失败(已忽略): {e}")

        try:
            # 统一死线: 不设外层总闸, 各查询函数内部按 query_timeout 自限并返回错误 dict,
            # 具体错误信息(如「连接超时, 请检查地址端口」)得以透出, 也不会误杀临界成功结果
            if is_java:
                result = await query_java_server(server, port, self.query_timeout, self.use_api)
            else:
                # 基岩版为同步实现(socket + http.client), 移入线程执行: 超时等待期间不再阻塞事件循环(单核弱机上尤为明显)
                # 各传输支内部按 query_timeout 自限; 线程调度带来的毫秒级越界可接受
                result = await asyncio.to_thread(query_bedrock_server, server, port, self.query_timeout)
            # 弱机友好: 只记关键字段, 不再格式化完整查询结果(样例可极长且含 base64 图标)
            if "error" in result:
                logger.info(f"[MOTD] 查询完成(失败): {result.get('error')}")
            else:
                _ver = result.get("version")
                _ver_name = _ver.get("name", "?") if isinstance(_ver, dict) else (_ver or "?")
                _players = result.get("players") if isinstance(result.get("players"), dict) else {}
                _online = _players.get("online", result.get("online_players", "?"))
                _max_p = _players.get("max", result.get("max_players", "?"))
                logger.info(f"[MOTD] 查询完成: source={result.get('source')}, 版本={_ver_name}, "
                            f"玩家={_online}/{_max_p}, 图标={'有' if result.get('icon') else '无'}, 耗时={result.get('latency_ms')}ms")
        except asyncio.TimeoutError:
            logger.error(f"[MOTD] 查询超时(>{self.query_timeout}s): {server_address}")
            result = {"error": "查询超时, 服务器响应时间过长"}
        except Exception as e:
            redacted_error = self._redact_address_text(str(e), server, port)
            # 带连接 ID 的地址不附原始异常: 回溯里的异常文本未经脱敏
            logger.error(f"[MOTD] 查询异常: {server_address} {redacted_error}", exc_info="?" not in server)
            result = {"error": "查询异常, 请检查服务器地址和端口"}

        # 头像磁盘缓存命中即用(查询路径零网络开销), 过期/缺失项入队后台静默刷新(新图下次查询生效),
        # 避免渲染服务器的浏览器临时拉取 mc-heads 失败/限流导致头像缺失
        avatar_map: Dict[str, str] = {}
        if (self.prefetch_avatars and self.show_player_list and is_java
                and self.output_mode == "image" and "error" not in result):
            try:
                _sample = result.get("players", {}).get("sample", []) or []
                avatar_map = await get_player_avatars(_sample[:8], self.avatar_cache_ttl, self.avatar_neg_cache_ttl)
                logger.debug(f"[MOTD] 头像缓存命中: {len(avatar_map)}/{min(len(_sample), 8)} 个")
            except Exception as e:
                logger.warning(f"[MOTD] 玩家头像预取失败(不影响查询结果): {e}")

        # 格式化并通过统一降级发送层发送
        context = self._format_response(result, server_address, is_java=is_java, avatars=avatar_map)

        def build_text(ctx: Dict[str, Any]) -> str:
            if ctx.get("is_error"):
                return (
                    f"{self._emoji(event, 'fail')} 查询失败\n"
                    f"服务器: {ctx.get('server_address')}\n"
                    f"错误: {ctx.get('error_msg', '未知')}"
                )
            motd_plain = self._format_motd(result.get("description", result.get("motd", "")))
            # 纯文本通道不渲染样式: 必须剥掉 § 颜色/格式码, 否则消息里会原样出现 "§f§f" 这类控制码
            motd_plain = _MOTD_SECTION_RE.sub('', motd_plain)
            motd_line = (motd_plain or "无描述").strip()[:80]
            lines = [
                f"{self._emoji(event, 'success')} {ctx.get('server_address')}",
                f"{self._emoji(event, 'online')} 玩家: {ctx.get('online', 0)}/{ctx.get('max_players', 0)}",
                f"版本: {ctx.get('server_version', '?')}",
                f"MOTD: {motd_line}",
            ]
            if self.show_latency and ctx.get("latency_ms") is not None:
                lines.append(f"延迟: {ctx['latency_ms']}ms")
            return "\n".join(lines)

        await self._send_card_with_fallback(event, MOTD_HTML_TEMPLATE, context, build_text)
        logger.debug("[MOTD] 查询流程完成")

    async def _do_proxy_query(self, event: AstrMessageEvent, proxy_host: str, proxy_port: int):
        """执行代理服务器查询"""
        proxy_address = self._format_display_address(proxy_host, proxy_port)
        logger.info(f"[MOTD] 开始代理查询: method={self.proxy_query_method}, server='{proxy_address}', 超时={self.query_timeout}s")

        # 发送查询中提示(best-effort: 失败不阻塞主查询流程)
        try:
            await event.send(self._plain_chain(event,
                f"{self._emoji(event, 'proxy')} 正在查询..."))
        except Exception as e:
            logger.debug(f"[MOTD] 查询中提示发送失败(已忽略): {e}")

        # 先查询代理服务器本身
        try:
            # 统一死线: query_java_server 内部自限, 无需外层总闸
            proxy_result = await query_java_server(proxy_host, proxy_port, self.query_timeout, self.use_api)
        except (asyncio.TimeoutError, Exception) as e:
            logger.debug(f"[MOTD] 代理服务器查询异常: {proxy_address} {self._redact_address_text(str(e), proxy_host, proxy_port)}")
            proxy_result = {"error": "代理服务器查询失败, 请检查地址和端口"}

        # 查询子服
        sub_servers_data = {}
        errors = []

        if self.proxy_query_method == "velostat":
            if not self.velostat_api_url:
                errors.append("未配置 velostat API 地址, 请在插件配置中设置")
            else:
                result = await query_velostat_servers(self.velostat_api_url, timeout=self.query_timeout)
                if result["error"]:
                    errors.append(result["error"])
                else:
                    sub_servers_data = result["servers"]
        else:  # direct
            sub_servers = parse_sub_servers_config(self.sub_servers_config)
            if not sub_servers:
                errors.append("未配置子服地址, 请在插件配置中设置子服列表")
            else:
                result = await query_sub_servers_direct(sub_servers, self.query_timeout, self.use_api)
                sub_servers_data = result["servers"]
                errors.extend(result["errors"])

        # 子服查询结果汇总: errors 既含子服查询失败, 也含配置缺失提示(velostat 地址/子服列表未配置)
        logger.info(f"[MOTD] 子服查询汇总: 成功 {len(sub_servers_data)} 个, 失败/异常 {len(errors)} 条")
        for _err in errors:
            logger.debug(f"[MOTD] 子服查询失败明细: {_err}")

        # 构建模板上下文并通过统一降级发送层发送
        context = self._build_proxy_context(proxy_result, proxy_address, sub_servers_data, errors)
        await self._send_card_with_fallback(
            event, PROXY_HTML_TEMPLATE, context,
            lambda ctx: self._build_proxy_text_response(ctx, proxy_address, event)
        )
        logger.debug("[MOTD] 代理查询流程完成")

    def _build_proxy_context(self, proxy_result: Dict, proxy_address: str,
                             sub_servers: Dict, errors: list) -> Dict[str, Any]:
        """构建代理查询模板上下文"""
        ctx = self._base_card_context()
        # 处理代理服务器信息
        if "error" in proxy_result:
            proxy_info = {
                "is_error": True,
                "address": proxy_address,
                "error_msg": proxy_result["error"]
            }
            footer_text = ctx["query_time"]
        else:
            version_info = proxy_result.get("version", {})
            players_info = proxy_result.get("players", {})
            description = proxy_result.get("description", "无描述")
            server_version, client_version, via_hint = self._parse_version(version_info)
            online = players_info.get("online", 0)
            max_players = players_info.get("max", 0)
            motd_plain = self._format_motd(description) or "无描述"
            resolved_icon = self._resolve_icon(proxy_result, proxy_address)

            proxy_info = {
                "is_error": False,
                "address": proxy_address,
                "server_version": server_version,
                "client_version": client_version,
                "via_hint": via_hint,
                "online": online,
                "max_players": max_players,
                "online_str": f"{online:,}", "max_str": f"{max_players:,}",
                "percent": self._players_percent(online, max_players),
                "motd_html": self._motd_to_html(description, max_length=80),
                "motd_plain": motd_plain[:100],
                "icon": resolved_icon,
                "latency_ms": proxy_result.get("latency_ms"),
                "latency_class": self._latency_class(proxy_result.get("latency_ms")),
            }
            ctx["latency_ms"] = proxy_result.get("latency_ms")
            ctx["latency_class"] = self._latency_class(ctx["latency_ms"])
            ctx["icon"] = resolved_icon
            footer_parts = []
            if self.show_latency and ctx["latency_ms"] is not None:
                footer_parts.append(f"{ctx['latency_ms']}ms")
            source = proxy_result.get("source", "")
            if source:
                footer_parts.append(_SOURCE_LABELS.get(source, source))
            footer_parts.append(ctx["query_time"])
            footer_text = " · ".join(footer_parts)

        # 处理子服信息
        sub_servers_list = []
        for name, data in sub_servers.items():
            if "error" in data:
                sub_servers_list.append({
                    "name": name,
                    "is_error": True,
                    "is_offline": False,
                    "error_msg": str(data["error"])[:40]
                })
            elif data.get("online") is False:
                # velostat 返回 online=false, 表示子服未启动/已关服
                sub_servers_list.append({
                    "name": name,
                    "is_error": False,
                    "is_offline": True,
                    "online": 0,
                    "max_players": 0,
                    "online_str": "0", "max_str": "0",
                    "percent": 0,
                    "server_version": "未知",
                    "motd_html": ""
                })
            else:
                version_info = data.get("version", {})
                players_info = data.get("players", {})
                description = data.get("motd") or data.get("description") or "无描述"
                server_version, client_version, via_hint = self._parse_version(version_info)
                online = players_info.get("online", 0)
                max_players = players_info.get("max", 0)

                sub_servers_list.append({
                    "name": name,
                    "is_error": False,
                    "is_offline": False,
                    "server_version": server_version,
                    "online": online,
                    "max_players": max_players,
                    "online_str": f"{online:,}", "max_str": f"{max_players:,}",
                    "percent": self._players_percent(online, max_players),
                    "motd_html": self._motd_to_html(description, max_length=60)
                })

        ctx.update({
            "proxy": proxy_info,
            "sub_servers": sub_servers_list,
            "errors": errors,
            "has_sub_servers": len(sub_servers_list) > 0,
            "footer_text": footer_text,
        })
        return ctx

    def _build_proxy_text_response(self, context: Dict, proxy_address: str, event: AstrMessageEvent) -> str:
        """构建代理查询纯文本响应(回退用)"""
        lines = [f"{self._emoji(event, 'proxy')} 代理服务器: {proxy_address}"]

        proxy = context.get("proxy", {})
        if proxy.get("is_error"):
            lines.append(f"{self._emoji(event, 'fail')} 代理查询失败: {proxy.get('error_msg', '未知')}")
        else:
            lines.append(f"{self._emoji(event, 'online')} 玩家: {proxy.get('online', 0)}/{proxy.get('max_players', 0)}")
            lines.append(f"版本: {proxy.get('server_version', '?')}")
            if proxy.get("motd_plain"):
                lines.append(f"MOTD: {proxy['motd_plain']}")
            if self.show_latency and proxy.get("latency_ms") is not None:
                lines.append(f"延迟: {proxy['latency_ms']}ms")

        sub_servers = context.get("sub_servers", [])
        if sub_servers:
            lines.append("")
            lines.append(f"{self._emoji(event, 'proxy')} 子服列表:")
            for sub in sub_servers:
                if sub.get("is_error"):
                    lines.append(f"  {self._emoji(event, 'fail')} {sub['name']}: {sub.get('error_msg', '查询失败')}")
                elif sub.get("is_offline"):
                    lines.append(f"  {self._emoji(event, 'offline')} {sub['name']}: 未启动")
                else:
                    lines.append(f"  {self._emoji(event, 'online')} {sub['name']}: {sub.get('online', 0)}/{sub.get('max_players', 0)} ({sub.get('server_version', '?')})")

        errors = context.get("errors", [])
        if errors:
            lines.append("")
            lines.append("⚠️ 错误:")
            for error in errors:
                lines.append(f"  - {error}")

        return "\n".join(lines)

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def on_message(self, event: AstrMessageEvent):
        """处理纯文本触发词与自定义斜杠指令。"""
        self._remember_group(event)
        message = event.message_str.strip()
        original = (getattr(event.message_obj, "message_str", "") or "").strip()
        candidates = (message,)
        if original and original != message and not original.startswith("/"):
            # AstrBot 可能已从 event.message_str 剥掉触发词开头的唤醒前缀。
            candidates = (original, message)

        is_slash_message = self._is_slash_message(event)
        for candidate in candidates:
            match = re.fullmatch(r"(\S+)(?:\s+(.+))?", candidate.removeprefix("/"))
            if not match:
                continue
            trigger = match[1].lower()
            if trigger in _DEFAULT_QUERY_TRIGGERS and (is_slash_message or candidate.startswith("/")):
                # 内置斜杠命令由 AstrBot 的指令处理器负责，避免重复查询。
                return
            server = match[2].strip() if match[2] else ""
            if await self._query_by_trigger(event, trigger, server):
                return

    @filter.command("motd")
    async def motd_query_cmd(self, event: AstrMessageEvent, server: str = ""):
        """MOTD 查询指令(带斜杠前缀)"""
        if self._is_slash_message(event):
            await self._query_by_trigger(event, "motd", server)

    @filter.command("motd-bedrock")
    async def motd_bedrock_query_cmd(self, event: AstrMessageEvent, server: str = ""):
        """基岩版 MOTD 查询指令(带斜杠前缀)"""
        if self._is_slash_message(event):
            await self._query_by_trigger(event, "motd-bedrock", server)

    @filter.command("motdb")
    async def motdb_query_cmd(self, event: AstrMessageEvent, server: str = ""):
        """基岩版 MOTD 查询指令 motd-bedrock 的短别名(带斜杠前缀)"""
        if self._is_slash_message(event):
            await self._query_by_trigger(event, "motdb", server)

    @filter.command("motdr")
    async def motd_refresh_cmd(self, event: AstrMessageEvent):
        """清空头像/图标缓存指令(/motdconfig refresh 的简写)"""
        # 审计 F011: WakingCheckStage 会剥离唤醒前缀, 斜杠判定须检查消息链首段原始文本
        if not self._is_slash_message(event):
            logger.debug(f"[MOTD] /motdr 指令被跳过(消息不以 / 开头)")
            return
        
        logger.info(f"[MOTD] 收到 /motdr 指令")
        
        # 检查管理员权限
        if not self._is_admin(event):
            yield self._plain_chain(event, f"{self._emoji(event, 'fail')} 只有管理员才能使用此指令")
            return
        
        # 立即刷新: 清空头像/图标磁盘缓存, 下次查询重新下载
        avatar_count, icon_count = clear_disk_cache()
        logger.info(f"[MOTD] 手动清空缓存(/motdr): 玩家头像 {avatar_count} 个, 服务器图标 {icon_count} 个, 会话={event.unified_msg_origin}")
        yield self._plain_chain(event,
            f"{self._emoji(event, 'success')} 缓存已清空, 下次查询将重新下载\n"
            f"👤 玩家头像: {avatar_count} 个\n"
            f"🖼️ 服务器图标: {icon_count} 个"
        )

    @filter.command("motdconfig")
    async def motd_config_cmd(self, event: AstrMessageEvent, action: str = "", value: str = ""):
        """MOTD 插件配置指令"""
        # 审计 F011: WakingCheckStage 会剥离唤醒前缀, 斜杠判定须检查消息链首段原始文本
        if not self._is_slash_message(event):
            logger.debug(f"[MOTD] /motdconfig 指令被跳过(消息不以 / 开头)")
            return
        
        logger.info(f"[MOTD] 收到 /motdconfig 指令: action={action}, value={value}")
        
        # 检查管理员权限
        if not self._is_admin(event):
            yield self._plain_chain(event,f"{self._emoji(event, 'fail')} 只有管理员才能使用此指令")
            return
        
        action = action.lower().strip()
        
        if action == "default":
            if self.enable_group_config:
                yield self._plain_chain(event, "已启用按群配置, 请在插件页面设置群默认地址")
                return
            if not value:
                yield self._plain_chain(event,f"{self._emoji(event, 'fail')} 请提供 Java 服务器地址\n用法: /motdconfig default <服务器地址:端口>")
                return
            target = self._parse_configured_server(value, True, "/motdconfig default")
            if target is None:
                yield self._plain_chain(event, f"{self._emoji(event, 'fail')} Java 服务器地址无效")
                return
            server, port = target
            address = self._format_address(server, port)
            display_address = self._format_display_address(server, port)

            # 验证服务器是否可连接
            yield self._plain_chain(event, f"{self._emoji(event, 'searching')} 正在验证...")
            
            try:
                # 统一死线: query_java_server 内部自限, 无需外层总闸
                result = await query_java_server(server, port, self.query_timeout, self.use_api)
            except asyncio.TimeoutError:
                result = {"error": "验证超时"}
            except Exception as e:
                logger.debug(f"[MOTD] 验证异常: {display_address} {self._redact_address_text(str(e), server, port)}")
                result = {"error": "验证异常, 请检查服务器地址和端口"}
            
            if "error" in result:
                yield self._plain_chain(event,
                    f"{self._emoji(event, 'fail')} 无法连接到服务器\n"
                    f"地址: {display_address}\n"
                    f"错误: {result['error']}\n"
                    f"请检查地址是否正确, 或服务器是否在线"
                )
                return
            
            # 验证期间可能从 WebUI 切到按群配置.
            if self.enable_group_config:
                yield self._plain_chain(event, "已启用按群配置, 请在插件页面设置群默认地址")
                return

            try:
                self._save_config_updates({_GLOBAL_DEFAULT_SERVER_FIELDS[True]: address})
                logger.info(f"[MOTD] Java 默认地址已保存: {display_address}")
            except Exception as e:
                logger.error(f"[MOTD] 保存配置失败: {e}", exc_info=True)
                yield self._plain_chain(event,
                    f"{self._emoji(event, 'fail')} 服务器可连接, 但配置写入失败, 未生效\n"
                    f"错误: {e}"
                )
                return
            self.global_default_servers[True] = target

            yield self._plain_chain(event,
                f"{self._emoji(event, 'success')} Java 默认服务器设置成功\n"
                f"地址: {display_address}\n"
                f"MOTD: {self._format_motd(result.get('description', '无描述'))}"
            )
        
        elif action == "get":
            group_info = ""
            if self.enable_group_config:
                group_key = self._get_group_key(event)
                defaults = "🖥️ 默认服务器: 仅按群配置\n"
                if group_key is not None:
                    group_info = f"👥 当前群聊: 机器人 ID {group_key[0]}, 群 ID {group_key[1]}\n"
                    for label, edition in (("Java", True), ("基岩", False)):
                        target = self.group_default_servers.get((*group_key, edition))
                        address = self._format_display_address(*target) if target else "未设置"
                        defaults += f"  本群{label}默认地址: {address}\n"
            else:
                defaults = ""
                for label, edition in (("Java", True), ("基岩", False)):
                    target = self.global_default_servers.get(edition)
                    address = self._format_display_address(*target) if target else "未设置"
                    defaults += f"🖥️ {label}默认地址: {address}\n"
            if self.enable_group_config:
                sessions = "按群配置(白名单停用)"
            else:
                sessions = "不限(未启用白名单)" if self.enable_all_sessions else f"白名单内 {len(self.enabled_sessions)} 个会话"
            
            yield self._plain_chain(event,
                f"📋 MOTD 插件配置\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"{defaults}"
                f"{group_info}"
                f"💬 会话限制: {sessions}\n"
                f"🔒 配置指令仅限管理员\n"
                f"⏱️ 查询超时: {self.query_timeout}秒\n"
                f"📤 输出模式: {'图片卡片' if self.output_mode == 'image' else '纯文本(低配设备)'}\n"
                f"📐 卡片高度: {'随内容自适应' if self.card_height_mode == 'auto' else '固定(720px)'}\n"
                f"🌐 Java API 失败回退: {'是' if self.use_api else '否'}\n"
                f"👤 头像预取: {'开启' if self.prefetch_avatars else '关闭'}(刷新周期 {self.avatar_cache_ttl} 小时, 失败负缓存 {'关闭' if self.avatar_neg_cache_ttl <= 0 else f'{self.avatar_neg_cache_ttl} 分钟'})\n"
                f"🖼️ 图标缓存: 保留最后一次成功获取(/motdr 清空)"
            )
        
        else:
            default_help = "" if self.enable_group_config else "  default <地址:端口> - 设置 Java 默认服务器\n"
            yield self._plain_chain(event,
                "❓ 未知操作\n"
                "可用操作:\n"
                f"{default_help}"
                "  get - 查看当前配置\n"
                "  缓存刷新请使用 /motdr (清空头像/图标缓存, 立即刷新)"
            )

    @filter.on_astrbot_loaded()
    async def on_astrbot_loaded(self):
        """Bot 初始化完成时"""
        # 启动横幅仅 2 行 INFO(+ 代理模式 1 行): 详细配置在 _load_config 的 DEBUG 留档与 WebUI 配置页
        if self.enable_group_config:
            _default_disp = "按群配置"
        else:
            defaults = [(label, self.global_default_servers.get(edition)) for label, edition in (("Java", True), ("基岩", False))]
            _default_disp = ", ".join(f"{label}: {self._format_display_address(*target) if target else '未设置'}" for label, target in defaults)
        logger.info(f"[MOTD] 插件已加载 v{PLUGIN_VERSION}(Java/基岩 MOTD 查询, ViaVersion/Velocity/BungeeCord 多版本兼容)")
        logger.info(f"[MOTD] 配置摘要: 默认服务器={_default_disp}, 查询类型={self.query_type}, 超时={self.query_timeout}s, "
                    f"输出模式={'图片' if self.output_mode == 'image' else '文本'}, API回退={'开' if self.use_api else '关'}, "
                     f"头像预取={'开' if self.prefetch_avatars else '关'}, 会话白名单="
                     f"{'按群配置(停用)' if self.enable_group_config else '关' if self.enable_all_sessions else '开'}")
        if self.query_type == "proxy":
            _proxy_detail = (self.velostat_api_url or "未配置") if self.proxy_query_method == "velostat" \
                else f"{len(self.sub_servers_config.split(',')) if self.sub_servers_config else 0} 个子服配置"
            logger.info(f"[MOTD] 代理模式: 方式={self.proxy_query_method}, 详情={_proxy_detail}")
        # 启动预热(v3.4.0): 低优先级后台逐张刷新最近玩家头像, 重启/长期无查询后首查命中率拉满
        if self.prefetch_avatars and self.show_player_list and self.output_mode == "image":
            self._avatar_preheat_task = asyncio.create_task(self._preheat_avatars())

    async def _preheat_avatars(self) -> None:
        """启动预热: 按磁盘最近玩家名单逐张入队后台刷新(限速), 长期无查询/重启后首查命中率拉满

        仅检查过期/缺失项(读盘判定, 与查询路径同一标准); 新鲜项直接跳过不占节奏;
        负缓存/离线模式/在途的名单项由 _avatar_bg_enqueue 闸门自动过滤.
        """
        try:
            await asyncio.sleep(_AVATAR_PREHEAT_DELAY)
            recent = _load_recent_players()
            if not recent:
                logger.debug("[MOTD] 头像预热跳过: 暂无最近玩家名单")
                return
            ttl = max(1, int(self.avatar_cache_ttl * 3600))
            now = time.time()
            queued = 0
            for p in recent:
                name = (p.get("name") or "?").strip() or "?"
                uuid = p.get("uuid") or ""
                key = _avatar_cache_key(uuid, name)
                path = _avatar_cache_path(key)
                if _cache_read_any(path) is not None and _avatar_cache_fresh(path, ttl, now):
                    continue  # 缓存存在且新鲜: 跳过, 不占入队节奏
                if _avatar_bg_enqueue(key, uuid, name, self.avatar_neg_cache_ttl):
                    queued += 1
                    await asyncio.sleep(_AVATAR_PREHEAT_PACE)
            if queued:
                logger.info(f"[MOTD] 头像预热完成: 名单 {len(recent)} 人, 入队后台刷新 {queued} 个")
            else:
                logger.debug(f"[MOTD] 头像预热: 名单 {len(recent)} 人, 缓存全部新鲜, 无需刷新")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.debug(f"[MOTD] 头像预热异常(不影响使用): {e}")

    async def terminate(self):
        """插件被禁用/重载时释放资源: 取消头像后台任务后关闭共享 HTTP 会话"""
        if self._group_save_task is not None:
            await self._group_save_task
        tasks = list(_AVATAR_BG_TASKS)
        if self._avatar_preheat_task is not None:
            tasks.append(self._avatar_preheat_task)
            self._avatar_preheat_task = None
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        _AVATAR_BG_TASKS.clear()
        _AVATAR_INFLIGHT.clear()
        await _close_http_session()
        logger.info("[MOTD] 插件已卸载, 共享 HTTP 会话已关闭")
