"""中文标题与中文概述：自动翻译并缓存到本机 SQLite。

设计取舍：
- 不调用大模型、不要求 API Key；默认使用无需登录的公开网页翻译接口
  （火山翻译 crx 接口，失败时回退到 MyMemory 公共 API），结果写入本机数据库，同一条只译一次。
- 原文 `title` 与 `summary` 永远保留；译文单独存 `title_zh` / `summary_zh`，便于核对。
- 已经是中文的标题/摘要不重复请求翻译；GitHub 的 `owner/repo` 标题保留原名，只翻译简介。
- 翻译失败不会影响抓取和其他条目，自动重试；连续失败会中止本轮，避免刷请求。
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
from typing import Any, Callable

import httpx

from .db import Database
from .textutil import clean_inline, to_iso, utc_now

logger = logging.getLogger("peek.translate")

VOLCENGINE_URL = "https://translate.volcengine.com/crx/translate/v1/"
MYMEMORY_URL = "https://api.mymemory.translated.net/get"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# 翻译接口限制与本地概述长度
TITLE_SOURCE_LIMIT = 280
TITLE_ZH_LIMIT = 160
SUMMARY_SOURCE_LIMIT = 460
SUMMARY_ZH_LIMIT = 210
MYMEMORY_BYTE_LIMIT = 450
MAX_CONSECUTIVE_FAILURES = 4
TRANSLATION_CONCURRENCY = 2
INITIAL_RETRY_DELAY = 5.0
MAX_RETRY_DELAY = 300.0

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_REPO_TITLE_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_CJK_PUNCT_SPACE_RE = re.compile(r"\s*([，。！？；：、（）《》“”‘’])\s*")
_CJK_GAP_RE = re.compile(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])")

# 机器翻译常见的专有名词误译，做轻量纠正（只替换高置信度词组，不改写句意）
_GLOSSARY_FIXES = {
    "拥抱脸": "Hugging Face",
    "抱抱脸": "Hugging Face",
    "开放人工智能": "OpenAI",
    "开放 AI": "OpenAI",
    "安思罗匹克": "Anthropic",
    "人择": "Anthropic",
    "深度求索": "DeepSeek",
    "深度探索": "DeepSeek",
    "克劳德": "Claude",
    "ClaudeAPI": "Claude API",
    "双子座 Live": "Gemini Live",
    "双子座Live": "Gemini Live",
    "双子座模型": "Gemini 模型",
    "朗链": "LangChain",
    "朗图": "LangGraph",
    "米斯特拉尔": "Mistral",
    "代理工程": "智能体工程",
    "代理控制": "智能体控制",
    "代理编码": "智能体编码",
    "红队代理": "红队智能体",
    "语音代理": "语音智能体",
    "写作代理": "写作智能体",
    "自我升华": "自蒸馏",
    "花岗岩开关": "Granite Switch",
    "线束适配器": "Harness 适配器",
}

# 源站摘要只是“点击查看原文”之类的占位符时不作为概述，改用来源模板兜底
_BOILERPLATE_SUMMARIES = {
    "点击查看原文",
    "查看原文",
    "阅读原文",
    "阅读全文",
    "read more",
    "see also",
}


class TranslationError(RuntimeError):
    """主备翻译服务都不可用时抛出。"""


def is_chinese_text(text: str) -> bool:
    """粗略判断是否已经是中文：含假名视为非中文，汉字占字母+汉字比例达到阈值才算中文。"""
    value = clean_inline(text)
    if not value or _KANA_RE.search(value):
        return False
    cjk = len(_CJK_RE.findall(value))
    if cjk < 2:
        return False
    latin = len(_LATIN_RE.findall(value))
    return cjk / max(1, cjk + latin) >= 0.15


def is_repo_title(text: str) -> bool:
    return bool(_REPO_TITLE_RE.fullmatch(clean_inline(text)))


def _strip_html_and_urls(text: str) -> str:
    value = _HTML_TAG_RE.sub(" ", text or "")
    value = _MD_LINK_RE.sub(r"\1", value)
    value = _URL_RE.sub(" ", value)
    value = _CJK_PUNCT_SPACE_RE.sub(r"\1", value)
    value = _CJK_GAP_RE.sub("", value)
    return clean_inline(value).strip(" -–—:：,，;；")


def _clip_source(text: str, limit: int) -> str:
    """给翻译接口的输入做上限控制，优先在句末截断，避免把半句话送进翻译。"""
    value = clean_inline(text)
    if len(value) <= limit:
        return value
    cut = value[:limit]
    best = -1
    for mark in ("。", "！", "？", ". ", "! ", "? ", "；", "; "):
        idx = cut.rfind(mark)
        if idx > best:
            best = idx + len(mark)
    if best >= int(limit * 0.5):
        return cut[:best].strip()
    return cut[: limit - 1].rstrip(" ,.;:，。；：") + "…"


def postprocess_translation(text: str) -> str:
    """清理翻译结果中的多余空格、常见专有名词误译，并统一中英文混排间距。"""
    value = clean_inline(text)
    value = _CJK_PUNCT_SPACE_RE.sub(r"\1", value)
    value = _CJK_GAP_RE.sub("", value)
    for wrong, right in _GLOSSARY_FIXES.items():
        value = value.replace(wrong, right)
    # 中英文之间留一个空格，更接近中文科技媒体的排版习惯；不改动数字与中文之间
    value = re.sub(r"(?<=[\u4e00-\u9fff])(?=[A-Za-z])", " ", value)
    value = re.sub(r"(?<=[A-Za-z])(?=[\u4e00-\u9fff])", " ", value)
    return re.sub(r"[ \t]{2,}", " ", value).strip()


def shorten_title(text: str, limit: int = TITLE_ZH_LIMIT) -> str:
    value = postprocess_translation(text)
    if len(value) <= limit:
        return value
    return value[: limit - 1].rstrip("，。；：、,.;: ") + "…"


def shorten_overview(text: str, limit: int = SUMMARY_ZH_LIMIT) -> str:
    """把译文收成 1–3 句的中文概述：优先在句末截断，过长才加省略号。"""
    value = postprocess_translation(text)
    if len(value) <= limit:
        return value
    cut = value[:limit]
    best = -1
    for mark in ("。", "！", "？", "；"):
        idx = cut.rfind(mark)
        if idx > best:
            best = idx + 1
    if best >= int(limit * 0.45):
        return cut[:best].strip()
    return cut[: limit - 1].rstrip("，、；：,.;: ") + "…"


def prepare_title_source(title: str) -> str:
    return _clip_source(_strip_html_and_urls(title), TITLE_SOURCE_LIMIT)


def prepare_summary_source(summary: str) -> tuple[str, bool]:
    """返回 (送给翻译的文本或 None, 是否已是中文)。

    摘要只有 URL、太短或为空时返回 (None, False)，由调用方生成中文兜底概述。
    """
    value = _strip_html_and_urls(summary or "")
    if not value:
        return None, False
    normalized = re.sub(r"[\s>》»]+$", "", value).strip()
    if len(normalized) < 4 or normalized.lower() in _BOILERPLATE_SUMMARIES:
        return None, False
    if is_chinese_text(value):
        return _clip_source(value, SUMMARY_SOURCE_LIMIT), True
    if len(value) < 12:
        return None, False
    return _clip_source(value, SUMMARY_SOURCE_LIMIT), False


def fallback_overview(item: dict[str, Any], title_zh: str) -> str:
    """源站没有可用摘要时，用来源与已译标题拼一句可读的中文概述（不编造事实）。"""
    kind = str(item.get("source_kind") or "")
    source_name = clean_inline(item.get("source_name") or "公开信源")
    title = clean_inline(title_zh or item.get("title") or "该条目")
    if kind == "hackernews":
        return f"Hacker News 社区正在热议「{title}」，点开原文可查看讨论与完整内容。"
    if kind == "github":
        return f"GitHub 开源项目「{title}」，点开仓库可查看 README 与完整说明。"
    return f"来自 {source_name} 的报道「{title}」，点开原文可查看完整内容。"


def _truncate_utf8(text: str, max_bytes: int) -> str:
    data = text.encode("utf-8")
    if len(data) <= max_bytes:
        return text
    return data[:max_bytes].decode("utf-8", errors="ignore").rstrip()


def next_retry_delay(current: float) -> float:
    """翻译服务连续失败后的指数退避：5s 起，逐次翻倍，封顶 300s。"""
    return min(MAX_RETRY_DELAY, max(INITIAL_RETRY_DELAY, float(current) * 2))


class TranslationProvider:
    """公开翻译服务客户端：火山翻译 crx 主通道 + MyMemory 公共 API 兜底。

    只发送待翻译的标题/摘要文本，不发送任何本机路径、账号或归档数据。
    """

    def __init__(self, *, timeout: float = 14.0, transport: httpx.AsyncBaseTransport | None = None):
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=7.0),
            follow_redirects=True,
            transport=transport,
            headers={"User-Agent": BROWSER_UA},
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _volcengine(self, text: str) -> str:
        resp = await self._client.post(
            VOLCENGINE_URL,
            json={"target_language": "zh", "text": text[:1200]},
            headers={
                "Origin": "https://translate.volcengine.com",
                "Referer": "https://translate.volcengine.com/",
                "Accept": "application/json, text/plain, */*",
            },
        )
        if resp.status_code != 200:
            raise TranslationError(f"火山翻译 HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise TranslationError("火山翻译返回了非 JSON 内容") from exc
        base_resp = data.get("base_resp") if isinstance(data, dict) else None
        if isinstance(base_resp, dict) and base_resp.get("status_code") not in (0, None):
            raise TranslationError(f"火山翻译状态异常：{base_resp.get('status_code')}")
        translated = clean_inline(str(data.get("translation") or "")) if isinstance(data, dict) else ""
        if not translated:
            raise TranslationError("火山翻译返回空结果")
        return translated

    async def _mymemory(self, text: str) -> str:
        params: dict[str, str] = {
            "q": _truncate_utf8(text, MYMEMORY_BYTE_LIMIT),
            "langpair": "en|zh-CN",
        }
        email = (os.environ.get("PEEK_MYMEMORY_EMAIL") or "").strip()
        if email:
            params["de"] = email
        resp = await self._client.get(MYMEMORY_URL, params=params)
        if resp.status_code != 200:
            raise TranslationError(f"MyMemory HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise TranslationError("MyMemory 返回了非 JSON 内容") from exc
        if not isinstance(data, dict):
            raise TranslationError("MyMemory 返回结构异常")
        if data.get("quotaFinished"):
            raise TranslationError("MyMemory 今日免费额度已用完")
        try:
            status = int(data.get("responseStatus") or 0)
        except (TypeError, ValueError) as exc:
            raise TranslationError("MyMemory 返回状态异常") from exc
        response_data = data.get("responseData")
        if not isinstance(response_data, dict):
            response_data = {}
        translated = clean_inline(str(response_data.get("translatedText") or ""))
        if status != 200 or not translated or "MYMEMORY WARNING" in translated.upper():
            raise TranslationError(f"MyMemory 返回异常（{status or 'unknown'}）")
        return translated

    async def translate(self, text: str) -> tuple[str, str]:
        errors: list[str] = []
        # 主通道短暂重试一次：偶发限流/网络抖动时尽量仍然拿到质量更稳定的火山译文
        for attempt in range(2):
            try:
                return await self._volcengine(text), "volcengine"
            except (httpx.HTTPError, TranslationError, ValueError) as exc:
                errors.append(f"火山翻译：{exc}")
                if attempt == 0:
                    await asyncio.sleep(0.45)
        try:
            return await self._mymemory(text), "mymemory"
        except (httpx.HTTPError, TranslationError, ValueError) as exc:
            errors.append(f"MyMemory：{exc}")
        raise TranslationError("；".join(errors[:3]))


class TranslationManager:
    """后台翻译队列：启动、刷新完成后自动处理待译条目，失败不影响主流程。"""

    def __init__(
        self,
        db: Database,
        provider: TranslationProvider | None = None,
        *,
        concurrency: int = TRANSLATION_CONCURRENCY,
        should_wait: Callable[[], bool] | None = None,
    ):
        self.db = db
        self.provider = provider or TranslationProvider()
        self.concurrency = max(1, int(concurrency))
        self._should_wait = should_wait
        self._task: asyncio.Task | None = None
        self._wake_event = asyncio.Event()
        self._running = False
        self._last_error = ""
        self._started_at: str | None = None
        self._finished_at: str | None = None
        self._retry_delay = INITIAL_RETRY_DELAY

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def last_error(self) -> str:
        return self._last_error

    def state_snapshot(self) -> dict[str, Any]:
        return {
            "running": self._running,
            "started_at": self._started_at,
            "finished_at": self._finished_at,
            "last_error": self._last_error,
        }

    def start(self) -> None:
        """在当前事件循环里启动常驻翻译任务；重复调用不会创建第二个任务。"""
        if self._task is not None and not self._task.done():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._task = loop.create_task(self._loop(), name="peek-translator")

    def wake(self) -> None:
        """刷新完成或用户要求补译时唤醒翻译循环。"""
        self._wake_event.set()

    async def stop(self) -> None:
        task = self._task
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._task = None
        aclose = getattr(self.provider, "aclose", None)
        if callable(aclose):
            with contextlib.suppress(Exception):
                await aclose()

    async def _loop(self) -> None:
        # 启动后稍等片刻，让首次自动同步先跑完，避免翻译即将被替换的快照。
        await asyncio.sleep(1.2)
        while True:
            try:
                self._wake_event.clear()
                if self._should_wait and self._should_wait():
                    await asyncio.sleep(1.0)
                    continue
                pending = self.db.pending_translation_items(limit=600)
                if not pending:
                    try:
                        await asyncio.wait_for(self._wake_event.wait(), timeout=20.0)
                    except asyncio.TimeoutError:
                        pass
                    continue
                result = await self.process_items(pending)
                if result["failed"]:
                    # 服务不可用或限流时指数退避，避免立即重试把待译条目反复打向接口；
                    # 刷新完成或手动“补译”会 set 唤醒事件，可提前结束等待。
                    delay = self._retry_delay
                    self._retry_delay = next_retry_delay(delay)
                    try:
                        await asyncio.wait_for(self._wake_event.wait(), timeout=delay)
                    except asyncio.TimeoutError:
                        pass
                else:
                    self._retry_delay = INITIAL_RETRY_DELAY
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - 后台任务必须兜底
                logger.exception("翻译循环异常")
                self._last_error = f"翻译循环异常：{type(exc).__name__}"
                await asyncio.sleep(5.0)

    async def process_items(self, items: list[dict[str, Any]]) -> dict[str, int]:
        """并发翻译一批待译条目；返回本批成功/失败数量，供测试与命令行使用。"""
        if not items:
            return {"done": 0, "failed": 0}
        self._running = True
        self._last_error = ""
        self._started_at = to_iso(utc_now())
        done = 0
        failed = 0
        consecutive_failures = 0
        abort = asyncio.Event()
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        for item in items:
            queue.put_nowait(item)

        async def worker() -> None:
            nonlocal done, failed, consecutive_failures
            while not abort.is_set():
                try:
                    item = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                try:
                    title_zh, summary_zh, provider_name = await self._translate_item(item)
                    saved = self.db.save_translation(
                        int(item["id"]),
                        title_snapshot=str(item.get("title") or ""),
                        summary_snapshot=str(item.get("summary") or ""),
                        title_zh=title_zh,
                        summary_zh=summary_zh,
                        provider=provider_name,
                        now_iso=to_iso(utc_now()),
                    )
                    if saved:
                        done += 1
                        consecutive_failures = 0
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001 - 单条失败记录后继续
                    failed += 1
                    consecutive_failures += 1
                    message = str(exc) or type(exc).__name__
                    self._last_error = message[:240]
                    logger.warning("条目 %s 翻译失败：%s", item.get("id"), message[:160])
                    with contextlib.suppress(Exception):
                        self.db.fail_translation(int(item["id"]), message)
                    if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                        # 连续失败通常意味着网络/服务整体不可用，剩下条目保持 pending 下轮再试
                        abort.set()
                        return

        workers = [asyncio.create_task(worker()) for _ in range(min(self.concurrency, len(items)))]
        try:
            await asyncio.gather(*workers)
        finally:
            self._running = False
            self._finished_at = to_iso(utc_now())
        if done or failed:
            logger.info("本轮中文译制：成功=%s 失败=%s 仍待译=%s", done, failed, self.db.translation_stats()["pending"])
        return {"done": done, "failed": failed}

    async def _translate_item(self, item: dict[str, Any]) -> tuple[str, str, str]:
        """生成一条资讯的中文标题与中文概述，返回 (title_zh, summary_zh, provider)。"""
        title = clean_inline(item.get("title") or "")
        source_kind = str(item.get("source_kind") or "")
        providers: list[str] = []

        # 1) 中文标题：已经是中文、空标题、GitHub 仓库名都不请求翻译
        if not title:
            title_zh = ""
        elif is_chinese_text(title) or (source_kind == "github" and is_repo_title(title)) or is_repo_title(title):
            title_zh = title
        else:
            source = prepare_title_source(title)
            if not source:
                title_zh = title
            else:
                translated, provider_name = await self.provider.translate(source)
                title_zh = shorten_title(translated) or title
                providers.append(provider_name)

        # 2) 中文概述：中文摘要直接收短；英文摘要翻译；只有 URL/为空时用来源模板兜底
        prepared, already_chinese = prepare_summary_source(str(item.get("summary") or ""))
        if prepared is None:
            summary_zh = fallback_overview({**item, "title": title_zh or title}, title_zh or title)
            if not title_zh and title:
                title_zh = title
        elif already_chinese:
            summary_zh = shorten_overview(prepared)
        else:
            translated, provider_name = await self.provider.translate(prepared)
            providers.append(provider_name)
            summary_zh = shorten_overview(translated) or fallback_overview(
                {**item, "title": title_zh or title}, title_zh or title
            )
            if not title_zh and title:
                title_zh = title

        if not title_zh and title:
            title_zh = title
        if not summary_zh:
            summary_zh = fallback_overview({**item, "title": title_zh or title}, title_zh or title)
        unique_providers = list(dict.fromkeys(providers))
        return title_zh, summary_zh, "+".join(unique_providers) if unique_providers else "local"