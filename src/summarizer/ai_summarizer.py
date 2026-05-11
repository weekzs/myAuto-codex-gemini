"""
AI Summarizer module.
Handles subtitle text summarization using DeepSeek API.
Optimized for minimal token usage with caching and efficient chunking.
"""

import re
import time
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Optional, Dict, Any, List
from urllib.parse import quote
import openai
from openai import OpenAI

from src.utils.logger import get_logger
from src.config.settings import Settings
from src.summarizer.html_exporter import write_note_outputs
from src.summarizer.markdown_sanitizer import repair_markdown


NOTE_PROMPT_VERSION = "adaptive-structure-v2"


class SummaryStoppedError(Exception):
    """Raised when cooperative stop is requested during summarization."""


class AISummarizer:
    """AI-powered text summarizer with token optimization."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.client: Optional[OpenAI] = None
        self._client_api_key = None
        self._client_base_url = None
        self._cache_dir = settings.data_dir / "cache"
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self.logger = get_logger()

    def _init_client(self) -> bool:
        """Initialize OpenAI client."""
        if not self.settings.api_key:
            self.logger.error("API key not configured")
            return False

        if (
            self.client is not None
            and self._client_api_key == self.settings.api_key
            and self._client_base_url == self.settings.api_base_url
        ):
            return True

        try:
            self.client = OpenAI(
                api_key=self.settings.api_key,
                base_url=self.settings.api_base_url,
            )
            self._client_api_key = self.settings.api_key
            self._client_base_url = self.settings.api_base_url
            return True
        except Exception as e:
            self.logger.error(f"Failed to initialize API client: {e}")
            return False

    def _emit_log(self, message: str, log_callback=None, level: str = "info"):
        """Send a log line to both callback consumer and internal logger."""
        if log_callback:
            try:
                log_callback(message)
            except Exception:
                pass
        log_method = getattr(self.logger, level, self.logger.info)
        log_method(message)

    def _get_api_error_detail(self, error: Exception) -> str:
        """Extract a readable detail string from OpenAI API exceptions."""
        if hasattr(error, "body"):
            return getattr(error, "message", "") or str(error.body)
        return str(error)

    def _is_retryable_overload_error(self, error: Exception) -> bool:
        """Return True when the upstream API is overloaded and should be retried."""
        status_code = getattr(error, "status_code", None)
        detail = self._get_api_error_detail(error).lower()
        if status_code == 529:
            return True
        return any(
            marker in detail
            for marker in (
                "overloaded_error",
                "under high load",
                "server cluster is currently under high load",
                "'http_code': '529'",
                '"http_code": "529"',
            )
        )

    def _sleep_with_stop(self, seconds: float, stop_callback=None):
        """Sleep in short intervals so stop requests can interrupt backoff waits."""
        end_time = time.time() + max(0.0, seconds)
        while time.time() < end_time:
            if stop_callback and stop_callback():
                raise SummaryStoppedError()
            time.sleep(min(0.2, end_time - time.time()))

    def _chat_completion_with_retry(
        self,
        request_label: str,
        stop_callback=None,
        log_callback=None,
        **kwargs,
    ):
        """Call chat completions with automatic retry on transient 529 overload."""
        retries_config = self.settings.get("api_overload_retries", 2)
        delay_config = self.settings.get("api_overload_retry_delay", 2.0)
        max_retries = max(0, int(2 if retries_config is None else retries_config))
        base_delay = max(0.0, float(2.0 if delay_config is None else delay_config))
        max_attempts = max_retries + 1

        for attempt in range(1, max_attempts + 1):
            if stop_callback and stop_callback():
                raise SummaryStoppedError()
            try:
                response = self.client.chat.completions.create(**kwargs)
                if attempt > 1:
                    self._emit_log(
                        f"{request_label}：服务已恢复，第 {attempt}/{max_attempts} 次尝试成功。",
                        log_callback=log_callback,
                    )
                return response
            except openai.APIStatusError as e:
                if not self._is_retryable_overload_error(e):
                    raise

                if attempt >= max_attempts:
                    self._emit_log(
                        f"{request_label}：AI 服务繁忙(529)，已重试 {max_retries} 次仍失败。",
                        log_callback=log_callback,
                        level="warning",
                    )
                    raise

                delay = min(12.0, base_delay * (2 ** (attempt - 1)))
                self._emit_log(
                    (
                        f"{request_label}：AI 服务繁忙(529)，"
                        f"{delay:.1f} 秒后自动重试（第 {attempt + 1}/{max_attempts} 次尝试）..."
                    ),
                    log_callback=log_callback,
                    level="warning",
                )
                self._sleep_with_stop(delay, stop_callback=stop_callback)

    def _get_cache_key(self, text: str) -> str:
        """Generate cache key from text content and settings that affect output."""
        # 包含影响输出的设置，避免切换风格后命中旧缓存
        key_parts = [
            NOTE_PROMPT_VERSION,
            text,
            self.settings.note_detail_level,
            self.settings.model,
            self.settings.get("custom_prompt", ""),
            str(self.settings.get("use_custom_only", False)),
            str(self.settings.get("note_include_solutions", False)),
            self.settings.get("preset_prompt_key", ""),
            self.settings.get("extra_requirement", ""),
        ]
        combined = "||".join(key_parts)
        return hashlib.md5(combined.encode()).hexdigest()

    def _get_cached(self, cache_key: str) -> Optional[str]:
        """Get cached summary if exists."""
        cache_file = self._cache_dir / f"{cache_key}.json"
        if cache_file.exists():
            try:
                with open(cache_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.logger.info("Using cached summary")
                    return self._clean_model_output(data.get("summary", ""))
            except Exception:
                pass
        return None

    def _save_cache(self, cache_key: str, summary: str):
        """Save summary to cache."""
        cache_file = self._cache_dir / f"{cache_key}.json"
        try:
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "summary": self._clean_model_output(summary),
                        "timestamp": time.time(),
                    },
                    f,
                )
        except Exception:
            pass

    def _detect_content_profile(self, text: str) -> Dict[str, Any]:
        """Detect coarse content domain and useful structural signals from transcript text."""
        sample = (text or "")[:12000].lower()

        def _count(words: List[str]) -> int:
            return sum(sample.count(word) for word in words)

        programming_score = _count(
            [
                "python",
                "javascript",
                "java",
                "函数",
                "变量",
                "代码",
                "class ",
                "def ",
                "import ",
                "报错",
                "接口",
                "数据库",
            ]
        )
        math_score = _count(
            [
                "公式",
                "定理",
                "证明",
                "方程",
                "函数",
                "几何",
                "导数",
                "积分",
                "例题",
                "解题",
                "求",
                "设",
            ]
        )
        philosophy_score = _count(
            [
                "哲学",
                "存在",
                "本体",
                "认识论",
                "主体",
                "客体",
                "康德",
                "黑格尔",
                "尼采",
                "柏拉图",
                "意义",
                "自由",
            ]
        )
        history_score = _count(
            [
                "朝代",
                "战争",
                "改革",
                "历史",
                "皇帝",
                "王朝",
                "事件",
                "时期",
                "年代",
                "社会",
            ]
        )
        business_score = _count(
            [
                "产品",
                "商业",
                "增长",
                "用户",
                "策略",
                "运营",
                "品牌",
                "市场",
                "案例",
                "转化",
                "管理",
            ]
        )
        tutorial_score = _count(
            [
                "点击",
                "打开",
                "安装",
                "配置",
                "步骤",
                "演示",
                "实操",
                "操作",
                "然后",
                "接下来",
            ]
        )
        comparison_score = _count(
            [
                "对比",
                "评测",
                "测试",
                "vs",
                "大战",
                "表现",
                "模型",
                "开源",
                "闭源",
                "性价比",
                "优点",
                "缺点",
                "差距",
                "能力",
            ]
        )
        opinion_score = _count(
            [
                "观点",
                "认为",
                "判断",
                "争议",
                "本质",
                "逻辑",
                "结论",
                "原因",
                "影响",
                "为什么",
            ]
        )
        case_score = _count(
            [
                "案例",
                "复盘",
                "经历",
                "故事",
                "项目",
                "实测",
                "结果",
                "失败",
                "成功",
            ]
        )
        concept_score = _count(
            [
                "概念",
                "定义",
                "原理",
                "机制",
                "框架",
                "方法",
                "理解",
                "区别",
                "关系",
            ]
        )

        scores = {
            "programming": programming_score,
            "math": math_score,
            "philosophy": philosophy_score,
            "history": history_score,
            "business": business_score,
            "tutorial": tutorial_score,
        }
        domain = max(scores, key=scores.get)
        if scores[domain] < 2:
            domain = "general"

        contains_problem_solving = (
            math_score >= 3 or _count(["例题", "解题", "证明", "求解", "题目"]) >= 2
        )
        contains_timeline = (
            history_score >= 2
            or _count(["首先", "然后", "之后", "最后", "第一", "第二"]) >= 4
        )

        if contains_problem_solving:
            genre = "problem_solving"
        elif comparison_score >= 3:
            genre = "comparison_review"
        elif tutorial_score >= 3:
            genre = "procedural_guide"
        elif domain == "history" or contains_timeline:
            genre = "timeline_analysis"
        elif domain == "business" and case_score >= 2:
            genre = "case_analysis"
        elif opinion_score >= 3 or domain == "philosophy":
            genre = "argument_analysis"
        elif concept_score >= 3:
            genre = "concept_explainer"
        else:
            genre = "learning_note"

        return {
            "domain": domain,
            "genre": genre,
            "domain_label": self._domain_label(domain),
            "genre_label": self._genre_label(genre),
            "contains_code": bool(
                re.search(r"```|\bdef\b|\bclass\b|\bimport\b|\{.*\}|;", sample)
            )
            or programming_score >= 2,
            "contains_formula": bool(
                re.search(r"\$\$|=|∑|√|积分|导数|方程|定理", sample)
            )
            or math_score >= 2,
            "contains_problem_solving": contains_problem_solving,
            "contains_timeline": contains_timeline,
        }

    def _domain_label(self, domain: str) -> str:
        labels = {
            "programming": "编程/技术",
            "math": "数学/理科推导",
            "philosophy": "哲学/人文思辨",
            "history": "历史/社会科学",
            "business": "商业/产品/方法论",
            "tutorial": "实操教程",
            "general": "通用知识讲解",
        }
        return labels.get(domain, labels["general"])

    def _genre_label(self, genre: str) -> str:
        labels = {
            "problem_solving": "题目讲解/推导",
            "comparison_review": "对比评测/实测复盘",
            "procedural_guide": "操作教程/流程指南",
            "timeline_analysis": "时间线/事件分析",
            "case_analysis": "案例复盘/经验提炼",
            "argument_analysis": "观点论证/概念辨析",
            "concept_explainer": "概念讲解/原理说明",
            "learning_note": "综合学习笔记",
        }
        return labels.get(genre, labels["learning_note"])

    def _structure_examples_for_profile(self, profile: Dict[str, Any]) -> List[str]:
        frameworks = {
            "problem_solving": [
                "题目背景与已知条件",
                "关键公式或定理",
                "解题路线与每步依据",
                "易错点与变式迁移",
                "最终答案与复盘",
            ],
            "comparison_review": [
                "评测对象与核心结论",
                "测试维度与证据",
                "优势、短板与边界",
                "适合谁用",
                "选型建议",
            ],
            "procedural_guide": [
                "入口与前置条件",
                "关键操作流程",
                "参数、账号或环境设置",
                "结果验证",
                "失败排查与替代方案",
            ],
            "timeline_analysis": [
                "背景与起点",
                "关键阶段",
                "人物、组织与动机",
                "因果链条",
                "影响与启发",
            ],
            "case_analysis": [
                "案例背景",
                "关键决策",
                "执行过程",
                "结果与原因",
                "可复用经验",
            ],
            "argument_analysis": [
                "核心问题",
                "关键概念",
                "论证链条",
                "对立观点",
                "现实意义或判断边界",
            ],
            "concept_explainer": [
                "概念从哪里来",
                "它解决什么问题",
                "内部机制或结构",
                "例子与反例",
                "应用边界",
            ],
            "learning_note": [
                "主题主线",
                "关键内容",
                "例子或证据",
                "相互关系",
                "复习重点",
            ],
        }
        genre = profile.get("genre", "learning_note")
        sections = list(frameworks.get(genre, frameworks["learning_note"]))

        if profile.get("contains_code"):
            sections.append("关键代码、配置或执行流程")
        if profile.get("contains_formula"):
            sections.append("公式、变量含义或推导依据")
        if profile.get("contains_timeline") and "时间线与阶段变化" not in sections:
            sections.append("时间线与阶段变化")
        return sections[:7]

    def _build_dynamic_structure_brief(
        self,
        text: str,
        image_mode: bool = False,
        segment_mode: bool = False,
        merge_mode: bool = False,
    ) -> str:
        """Return guidance that asks the model to name sections from content."""
        profile = self._detect_content_profile(text)
        section_examples = self._structure_examples_for_profile(profile)
        mode_hint = "图文笔记" if image_mode else "学习笔记"
        if segment_mode:
            mode_hint = "长视频分段素材"
        elif merge_mode:
            mode_hint = "分段笔记合并"

        section_line = "、".join(section_examples)
        guardrails = []
        if not profile.get("contains_code"):
            guardrails.append(
                "- 未检测到代码/配置内容：不要生成代码块、接口说明、运行环境、报错排查等技术模块。"
            )
        if not (
            profile.get("contains_formula") or profile.get("contains_problem_solving")
        ):
            guardrails.append(
                "- 未检测到数学推导或例题：不要硬塞公式、推导步骤、例题解析、变量表等数学模块。"
            )
        if profile.get("domain") in ("philosophy", "history"):
            guardrails.append(
                "- 人文、历史或文学类内容优先写问题意识、论证链条、语境、人物/观点关系与影响，不要套用代码教程或产品测评结构。"
            )
        guardrail_text = "\n".join(guardrails)
        return (
            "\n\n【智能结构策略】\n"
            f"- 当前任务：{mode_hint}；检测到内容领域：{profile['domain_label']}；内容形态：{profile['genre_label']}。\n"
            f"- 可参考的模块池：{section_line}。这些只是方向，不要逐字照搬；请根据字幕真实内容取舍、改名、合并或拆分。\n"
            "- 标题要从本视频内容里长出来：H1 写具体主题，H2 写具体章节问题/结论/流程阶段，H3 写具体概念、操作、测试项或论证点。\n"
            "- 避免机械标题，例如“核心知识点”“知识点名称”“内容概述”“总结”；只有当它确实是最自然的标题时才使用。\n"
            "- 章节顺序跟随内容主线：先交代背景或对象，再写证据/步骤/推导，最后写判断、边界或行动建议。\n"
            "- 同一类标题在不同学科要换成学科语言：测评类写测试维度和选型建议，教程类写入口/设置/验证，数学类写公式/推导/易错点，人文类写问题意识和论证链条。\n"
            + (guardrail_text + "\n" if guardrail_text else "")
        )

    def _build_plain_segment_template(
        self, text: str, segment_index: int, segment_total: int
    ) -> str:
        """Build a chunk prompt that creates mergeable content packets."""
        profile = self._detect_content_profile(text)
        detail = self.settings.note_detail_level
        if detail == "simple":
            detail_instruction = "写成精炼素材卡，只保留主结论、关键事实和必要例子。"
        elif detail == "detailed":
            detail_instruction = "尽量保留判断依据、例子、代码/公式、推导和前后承接，方便最终合并时不丢信息。"
        else:
            detail_instruction = (
                "保留必要背景、关键解释、证据和复习线索，避免只写结论。"
            )

        return (
            f"字幕内容（第 {segment_index}/{segment_total} 段）：\n{text}\n\n---\n\n"
            f"你正在为一段长视频生成中间笔记素材，这是第 {segment_index}/{segment_total} 段。\n\n"
            "任务：把这一段字幕提炼成可合并的结构化素材，不要写完整文章。\n\n"
            "输出要求：\n"
            "1. 不要写全文 H1 标题、目录、开场白或最终总结。\n"
            "2. 用 `###` 生成本段具体小节标题，标题必须来自本段内容，不要写“知识点1/核心知识点”。\n"
            "3. 每个小节保留：结论、依据、例子、步骤、代码、公式或反例中真正出现的信息。\n"
            "4. 可以用 `**承接关系：**` 简短说明本段和前后内容可能怎样连接。\n"
            f"5. {detail_instruction}\n\n"
            + self._build_dynamic_structure_brief(text, segment_mode=True)
        )

    def _build_merge_note_template(
        self, text: str, title: str = "", intermediate: bool = False
    ) -> str:
        """Build a merge prompt that removes chunk scaffolding and creates final structure."""
        detail = self.settings.note_detail_level
        if detail == "simple":
            detail_instruction = (
                "整合后保持简洁，删掉重复例子，只保留最值得复习的主线。"
            )
        elif detail == "detailed":
            detail_instruction = "整合后要详细，保留背景、判断依据、关键例子、代码/公式和知识之间的关系。"
        else:
            detail_instruction = (
                "整合后完整但不过度铺开，保留必要背景、关键解释、证据和复习结构。"
            )

        target = "中间汇总" if intermediate else "最终学习笔记"
        return (
            f"分段笔记素材：\n{text}\n\n---\n\n"
            f"请把上面的分段笔记素材合并成一篇{target}。\n\n"
            "合并原则：\n"
            "1. 删除“分段摘要”“中间汇总”“第N段”“第N部分”等机械拼接痕迹。\n"
            "2. 重新组织成一条连贯主线，合并重复点，补足前后过渡。\n"
            "3. 章节标题必须贴合内容本身，用具体问题、结论、测试维度、操作阶段或概念名称命名。\n"
            "4. 不使用模板占位符，不输出空标题，不把无关模块硬塞进去。\n"
            "5. 保留所有有价值的代码块、公式、表格、图片引用和关键证据。\n"
            f"6. {detail_instruction}\n"
            + (f"\n参考标题：{title}\n" if title else "")
            + self._build_dynamic_structure_brief(text, merge_mode=True)
        )

    def _build_adaptive_guidance(
        self, replacements: Dict[str, str], image_mode: bool = False
    ) -> str:
        """Generate adaptive guidance from transcript content and selected style."""
        from src.config.prompts import (
            ADAPTIVE_DOMAIN_GUIDANCE,
            ADAPTIVE_NOTE_STYLE_GUIDANCE,
        )

        text = replacements.get("text", "")
        profile = self._detect_content_profile(text)
        preset_key = self.settings.get("preset_prompt_key", "详细笔记（推荐）")
        detail = self.settings.note_detail_level
        domain_meta = ADAPTIVE_DOMAIN_GUIDANCE.get(
            profile["domain"], ADAPTIVE_DOMAIN_GUIDANCE["general"]
        )
        style_hint = ADAPTIVE_NOTE_STYLE_GUIDANCE.get(
            preset_key, ADAPTIVE_NOTE_STYLE_GUIDANCE["详细笔记（推荐）"]
        )

        module_lines = []
        if profile["contains_code"]:
            module_lines.append(
                "- 本次内容含代码/配置，保留关键代码块、参数解释、执行流程和常见报错。"
            )
        else:
            module_lines.append(
                "- 本次内容不以代码为主，不要强行生成代码块或逐行代码讲解。"
            )

        if profile["contains_formula"] or profile["contains_problem_solving"]:
            module_lines.append(
                "- 本次内容含公式或推导，请保留公式、推导步骤、变量含义和判断依据。"
            )
        else:
            module_lines.append(
                "- 本次内容不以公式推导为主，不要强行加入数学公式模块。"
            )

        if profile["domain"] == "philosophy":
            module_lines.append(
                "- 重点写概念辨析、论证结构、不同观点之间的关系与差异。"
            )
        elif profile["domain"] == "history":
            module_lines.append(
                "- 重点写时代背景、事件顺序、因果关系、人物动机和历史影响。"
            )
        elif profile["domain"] == "business":
            module_lines.append("- 重点写方法框架、案例、适用条件、边界和实战建议。")
        elif profile["domain"] == "tutorial":
            module_lines.append("- 重点写操作步骤、目的、结果、关键设置和排错提示。")

        if image_mode:
            module_lines.append(
                "- 这是图文笔记，所有截图都要自然插入最相关的位置，并说明图片表达了什么。"
            )

        if detail == "detailed":
            module_lines.append(
                "- 当前为详细模式，要补充背景、前后逻辑、判断依据和帮助理解的解释。"
            )
        elif detail == "simple":
            module_lines.append("- 当前为简洁模式，保留主线和关键结论，减少无关展开。")
        else:
            module_lines.append(
                "- 当前为标准模式，保留必要背景、关键解释和复习结构，但避免过度铺开。"
            )

        return (
            "\n\n---\n【自适应写作指引】\n"
            f"- 检测到内容类型：{domain_meta['label']}\n"
            f"- 检测到内容形态：{profile.get('genre_label', '综合学习笔记')}\n"
            f"- 当前预设风格：{preset_key}\n"
            f"- 风格要求：{style_hint}\n"
            f"- 本次写作重点：{domain_meta['focus']}\n"
            f"- 本次避免事项：{domain_meta['avoid']}\n"
            "- 优先组织的模块："
            + "、".join(domain_meta["sections"])
            + "\n"
            + "\n".join(module_lines)
            + "\n- 所有结构都应服务于当前内容本身，不要为了模板完整而硬凑不相关模块。\n"
            + self._build_dynamic_structure_brief(text, image_mode=image_mode)
        )

    def _build_plain_note_template(self, text: str) -> str:
        """Build a dynamic plain-note prompt based on detected content."""
        profile = self._detect_content_profile(text)
        detail = self.settings.note_detail_level

        requirements = [
            "1. 忽略闲聊、广告和无关内容，只保留真正有学习价值的内容",
            "2. 使用 Markdown 输出，结构清晰，层次分明",
            "3. 不要照抄字幕口语，要整理成适合复习的书面笔记",
            "4. 章节标题要根据视频内容动态生成，不要机械套用固定模板",
            "5. 不要为了模板完整而硬凑与内容无关的模块",
        ]
        if detail == "detailed":
            requirements += [
                "6. 尽量补充背景、逻辑关系、判断依据、关键细节和帮助理解的解释",
                "7. 让读者即使不看原视频，也能理解主要内容和展开逻辑",
                "8. 知识点之间要写出承接、因果或对比关系，不要只堆孤立条目",
            ]
        elif detail == "simple":
            requirements += [
                "6. 以核心观点和关键结论为主，避免过度展开",
                "7. 每个知识点用精炼语言说明，突出最值得记住的内容",
            ]
        else:
            requirements += [
                "6. 保留必要背景、关键解释、典型例子和复习线索",
                "7. 每个重点写清楚是什么、为什么重要、如何理解或应用",
                "8. 用自然过渡说明前后内容如何关联，避免碎片化罗列",
            ]

        structure_brief = self._build_dynamic_structure_brief(text)
        section_count = "2-4" if detail == "simple" else "4-7"
        field_hint = (
            "可以使用 `**目标：**`、`**判断依据：**`、`**关键设置：**`、"
            "`**例子：**`、`**易错点：**` 等字段标签，但只在内容需要时使用。"
        )
        if profile.get("genre") == "comparison_review":
            field_hint = "评测/对比内容优先使用测试维度、证据、优缺点、适用场景、选型建议等字段。"
        elif profile.get("genre") == "procedural_guide":
            field_hint = (
                "教程内容优先使用目的、前置条件、操作、关键设置、结果验证、排错等字段。"
            )
        elif profile.get("genre") == "problem_solving":
            field_hint = (
                "解题内容优先使用已知条件、思路、步骤、公式、答案、易错点和迁移方法。"
            )

        return (
            "文本内容：\n{text}\n\n---\n\n"
            "请将以上视频字幕/转录文本整理成一篇结构化学习笔记。\n\n要求：\n"
            + "\n".join(requirements)
            + structure_brief
            + "\n\n输出结构：\n"
            + "- 第一行使用 `#` 写一个具体标题，标题要包含本视频真正讨论的对象或结论。\n"
            + f"- 正文选择 {section_count} 个 `##` 章节，章节名由内容决定，可以是问题、结论、流程阶段、测试维度或概念名。\n"
            + "- 需要继续拆分时使用 `###`，标题必须具体到某个概念、操作、证据、例题或观点。\n"
            + "- 结尾章节也要按内容命名，例如“选型建议”“复盘结论”“行动清单”“复习重点”“综合判断”，不要机械写固定标题。\n"
            + f"- {field_hint}\n"
            + "- 如有代码、命令、配置、公式、表格或图片引用，保留并放在最相关的位置。\n"
        )

    def _build_image_note_template(self, text: str) -> str:
        """Build a dynamic image-note prompt based on detected content."""
        detail = self.settings.note_detail_level
        timestamp_link = (
            "[▶️ 跳转到视频]({video_url}?t=秒数)"
            if self.settings.get("enable_video_timestamps", False)
            else ""
        )
        if detail == "simple":
            detail_instruction = "输出要简洁清楚，聚焦主线、关键截图和最重要结论。"
            section_count = "2-4"
        elif detail == "detailed":
            detail_instruction = "输出要详细完整，补充背景、前后逻辑、判断依据、常见误区和帮助理解的解释，并写清知识点之间的承接关系。"
            section_count = "4-8"
        else:
            detail_instruction = "输出要完整但不过度铺开，保留必要背景、关键解释、典型例子、复习线索和知识点之间的关联。"
            section_count = "3-6"

        timestamp_rule = (
            f"可以在相关章节标题后加入 `{timestamp_link}`，但只放在和截图时间点最接近的章节。"
            if timestamp_link
            else "不需要生成视频跳转链接。"
        )

        return (
            "文本内容：\n{text}\n\n"
            "可用的截图列表：\n{image_refs}\n\n"
            "视频路径/链接：\n{video_url}\n\n---\n\n"
            "请将以上视频字幕/转录文本总结成一篇结构清晰、可直接复习的图文学习笔记。\n\n"
            "上方“可用的截图列表”中的每一行都是现成的 Markdown 图片引用。你看不到真实图片，只能根据描述决定放在哪个知识点旁边。\n\n"
            "要求：\n"
            "1. 忽略闲聊、广告和无关内容\n"
            "2. 所有截图都必须插入正文，不能遗漏，也不要重复堆叠到无关位置\n"
            "3. 图片要放到最相关的知识点旁边，并解释它帮助理解了什么\n"
            "4. 结构要贴合内容本身，不要硬塞不相关模块\n"
            "5. 笔记要让读者即使不看原视频，也能理解主线和重点\n"
            "6. 标题要根据内容动态生成，不要机械使用“核心知识点/内容概述/总结”等固定标题\n"
            f"7. {detail_instruction}\n"
            f"8. {timestamp_rule}\n\n"
            + self._build_dynamic_structure_brief(text, image_mode=True)
            + "\n\n输出结构：\n"
            + "- 第一行使用 `#` 写具体标题。\n"
            + f"- 正文选择 {section_count} 个 `##` 章节，章节名由内容决定。\n"
            + "- 每个截图放在最相关的小节附近，图片下面用 `**关键画面信息：**` 解释它的作用。\n"
            + "- 需要拆分时使用 `###`，标题写具体概念、步骤、证据、测试项或观点。\n"
            + "- 结尾根据内容命名，如“选型建议”“排错清单”“复盘结论”“复习重点”。\n\n"
        )

    def _build_image_segment_template(self, text: str) -> str:
        """Build a dynamic chunk template for image notes."""
        detail = self.settings.note_detail_level
        if detail == "simple":
            detail_instruction = "输出要简洁，保留本段主线、关键截图和最重要结论"
        elif detail == "detailed":
            detail_instruction = "输出要详细，补充背景、逻辑关系、判断依据、例子、常见误区和知识点承接关系"
        else:
            detail_instruction = (
                "输出要完整但不过度铺开，保留必要解释、复习线索和知识点关联"
            )

        return (
            "字幕内容（第{segment_index}/{segment_total}段）：\n{text}\n\n"
            "可用截图列表（本段时间范围内）：\n{image_refs}\n\n"
            "视频路径/链接：\n{video_url}\n\n---\n\n"
            "你正在帮我为一段长视频生成分段图文学习笔记。这是其中【第{segment_index}/{segment_total}段】的字幕内容。\n\n"
            "要求：\n"
            "1. 只写这一段对应的知识点正文，不要写整篇文档级标题、总概述或最终总结\n"
            "2. 本段提供的截图都要插入到最相关的位置，不能遗漏\n"
            "3. 结构要贴合这段内容，不要硬写与内容无关的模块\n"
            "4. 标题要根据本段内容动态生成，不要机械使用“核心知识点/知识点名称”等固定标题\n"
            f"5. {detail_instruction}\n\n"
            + self._build_dynamic_structure_brief(
                text,
                image_mode=True,
                segment_mode=True,
            )
            + "\n\n输出结构：\n"
            + "- 使用 `###` 写本段具体知识点/操作/证据标题，不要输出全文 H1 或通用大章节。\n"
            + "- 每个截图放在最相关位置，并写 `**关键画面信息：**` 说明截图作用。\n"
            + "- 只保留本段真实出现的信息，方便后续合并成完整笔记。\n\n"
        )

    def _compose_prompt(self, base_prompt: str, replacements: Dict[str, str]) -> str:
        """Compose final prompt with adaptive guidance and optional custom prompt."""
        from src.config.prompts import SOLUTION_BLOCK

        prompt = base_prompt
        for key, value in replacements.items():
            prompt = prompt.replace(f"{{{key}}}", value)

        adaptive_guidance = self._build_adaptive_guidance(
            replacements,
            image_mode=("image_refs" in replacements),
        )
        prompt = prompt + adaptive_guidance
        prompt = (
            prompt
            + "\n\n【输出约束】\n"
            + "- 只输出最终可读的 Markdown 笔记正文。\n"
            + "- 不要输出 `<think>...</think>`、思考过程、分析说明、元注释或自我解释。\n"
            + "- 代码、命令、配置、书签脚本必须使用完整的 fenced code block：先写 ```语言，代码结束后必须单独一行写 ```，再继续正文。\n"
            + "- 列表必须逐行输出：不要把 `1.`、`2.`、`*`、`-` 等列表标记压在同一段文字里。\n"
            + "- `目标：`、`操作步骤：`、`关键设置：`、`结果检查：`、`常见问题：` 等标签应单独成行，便于 Markdown 和 HTML 正常渲染。\n"
            + "- 不要输出空标题、孤立的 `#`/`##`/`###`，也不要保留 `[知识点名称]`、`[主题标题]`、`[说明]` 这类模板占位符。\n"
            + "- 只有真实的小节才使用 `###`；如果没有具体小节标题，请合并到上一节正文或列表中。\n"
            + "- 笔记要有连续性：每个核心点说明它和前后内容的关系、用途或判断依据。\n"
            + "- 标题必须具体、自然、和本视频内容强相关；不要把固定模板标题当成必须输出的章节。\n"
        )

        custom = self.settings.get("custom_prompt", "").strip()
        extra_requirement = self.settings.get("extra_requirement", "").strip()
        use_custom_only = self.settings.get("use_custom_only", False)
        include_solutions = self.settings.get("note_include_solutions", False)

        if extra_requirement:
            prompt = prompt + "\n\n【用户补充要求】\n" + extra_requirement

        if not custom:
            if include_solutions:
                prompt = prompt + SOLUTION_BLOCK
            return prompt

        custom_prompt = custom
        for key, value in replacements.items():
            custom_prompt = custom_prompt.replace(f"{{{key}}}", value)

        custom_prompt = custom_prompt + adaptive_guidance
        if extra_requirement:
            custom_prompt = custom_prompt + "\n\n【用户补充要求】\n" + extra_requirement

        if use_custom_only:
            extra_sections = []
            if "text" in replacements and "{text}" not in custom:
                extra_sections.append(f"文本内容：\n{replacements['text']}")
            if "image_refs" in replacements and "{image_refs}" not in custom:
                extra_sections.append(f"可用截图列表：\n{replacements['image_refs']}")
            if extra_sections:
                custom_prompt = custom_prompt + "\n\n" + "\n\n".join(extra_sections)
            if include_solutions:
                custom_prompt = custom_prompt + SOLUTION_BLOCK
            return custom_prompt

        final = custom_prompt + "\n\n" + prompt
        if include_solutions:
            final = final + SOLUTION_BLOCK
        return final

    def _extract_json_string(self, content: str) -> str:
        """Extract JSON payload from model output."""
        json_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", content, re.DOTALL)
        if json_match:
            return json_match.group(1).strip()
        return content.strip()

    def _repair_screenshot_json(self, json_str: str) -> Dict[str, Any]:
        """Repair incomplete screenshot JSON when the model truncates output."""
        if not json_str or not json_str.strip():
            raise json.JSONDecodeError("Empty JSON string", json_str or "", 0)

        topic_match = re.search(r'"topic_name"\s*:\s*"([^"]*)"', json_str)
        topic_name = topic_match.group(1).strip() if topic_match else ""

        screenshots: List[Dict[str, str]] = []
        item_pattern = re.compile(
            r'\{\s*"timestamp"\s*:\s*"([0-9]{2}:[0-9]{2}:[0-9]{2})"\s*,\s*'
            r'"description"\s*:\s*"((?:\\.|[^"\\])*)"\s*\}',
            re.DOTALL,
        )
        for match in item_pattern.finditer(json_str):
            try:
                description = json.loads(f'"{match.group(2)}"')
            except json.JSONDecodeError:
                description = match.group(2)
            screenshots.append(
                {
                    "timestamp": match.group(1),
                    "description": description.strip(),
                }
            )

        if topic_name or screenshots:
            self.logger.info(
                f"JSON修复成功: 主题={topic_name}, 截图点={len(screenshots)}个"
            )
            return {
                "topic_name": topic_name,
                "screenshots": screenshots,
            }

        raise json.JSONDecodeError("No recoverable screenshot JSON found", json_str, 0)

    def _normalize_screenshots(self, screenshots: Any) -> List[Dict[str, str]]:
        """Normalize and filter screenshot plan items."""
        normalized: List[Dict[str, str]] = []
        if not isinstance(screenshots, list):
            return normalized

        seen = set()
        for item in screenshots:
            if not isinstance(item, dict):
                continue

            timestamp = str(item.get("timestamp", "")).strip()
            description = str(item.get("description", "")).strip()
            if not re.fullmatch(r"\d{2}:\d{2}:\d{2}", timestamp):
                continue
            if not description:
                continue

            key = (timestamp, description)
            if key in seen:
                continue
            seen.add(key)
            normalized.append(
                {
                    "timestamp": timestamp,
                    "description": description,
                }
            )

        return normalized

    def _split_text_into_chunks(self, text: str, max_chars: int) -> List[str]:
        """Split long text into readable chunks, preferring paragraph boundaries."""
        text = text.strip()
        if not text:
            return []
        if len(text) <= max_chars:
            return [text]

        paragraphs = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
        if not paragraphs:
            paragraphs = [line.strip() for line in text.splitlines() if line.strip()]

        chunks: List[str] = []
        current: List[str] = []
        current_len = 0

        for para in paragraphs:
            para_len = len(para)
            if para_len > max_chars:
                if current:
                    chunks.append("\n\n".join(current))
                    current = []
                    current_len = 0
                start = 0
                while start < para_len:
                    end = self._find_text_boundary(para, start, max_chars)
                    if end <= start:
                        end = min(start + max_chars, para_len)
                    chunks.append(para[start:end].strip())
                    start = end
                continue

            extra = para_len if not current else para_len + 2
            if current and current_len + extra > max_chars:
                chunks.append("\n\n".join(current))
                current = [para]
                current_len = para_len
            else:
                current.append(para)
                current_len += extra

        if current:
            chunks.append("\n\n".join(current))

        return [c for c in chunks if c.strip()]

    def _find_text_boundary(self, text: str, start: int, max_chars: int) -> int:
        """Find a safer split point near max_chars to avoid cutting sentences in half."""
        hard_end = min(start + max_chars, len(text))
        if hard_end >= len(text):
            return len(text)
        window_start = start + int(max_chars * 0.65)
        if window_start >= hard_end:
            return hard_end
        window = text[window_start:hard_end]
        matches = list(re.finditer(r"[。！？!?；;\.][\"'”’）)]?\s*", window))
        if matches:
            return window_start + matches[-1].end()
        for sep in ("\n", "，", ",", "、", " "):
            pos = window.rfind(sep)
            if pos > 0:
                return window_start + pos + len(sep)
        return hard_end

    def _get_safe_max_tokens(
        self,
        text: str,
        image_mode: bool = False,
        image_count: int = 0,
    ) -> int:
        """Clamp output tokens to a safe range based on model context limits.

        For detailed image notes we need generous output budgets.
        Context window = input tokens + output tokens, so we estimate input size
        and leave the rest for output.
        """
        configured = int(self.settings.get("max_tokens", 0) or 0)
        auto_budget = configured <= 0
        if auto_budget:
            configured = self._get_model_default_output_budget(image_mode=image_mode)
            if image_mode and image_count > 0:
                # Detailed image notes need extra room for screenshot explanations.
                configured += min(max(image_count, 0), 12) * 140
        configured = max(1000, configured)

        # Hard caps per mode — image notes need more room for structure
        if image_mode:
            model = (self.settings.model or "").lower()
            if "gpt-4.1" in model or "gpt-4o" in model or "claude" in model:
                configured = min(configured, 8000)
            elif "deepseek" in model:
                configured = min(configured, 7200)
            else:
                configured = min(configured, 6800)
        else:
            configured = min(configured, 6500)

        # Reduce for very long inputs to stay within context window
        text_len = len(text or "")
        if text_len > 60000:
            configured = min(configured, 4800)
        elif text_len > 40000:
            configured = min(configured, 5200)
        elif text_len > 24000:
            configured = min(configured, 5600)
        elif text_len > 16000:
            configured = min(configured, 6000)

        return max(1000, configured)

    def _get_model_default_output_budget(self, image_mode: bool = False) -> int:
        """Model-aware default output budget.

        These are calibrated to be generous enough for detailed notes
        while staying within typical context window limits.
        deepseek-chat context: 64k total; deepseek-reasoner: 64k total
        gpt-4o / gpt-4.1: 128k total
        """
        model = (self.settings.model or "").lower()
        if "deepseek-reasoner" in model:
            return 5800 if image_mode else 5000
        if "deepseek-chat" in model:
            return 6200 if image_mode else 5500
        if "gpt-4.1" in model or "gpt-4o" in model:
            return 7000 if image_mode else 6000
        if "claude" in model:
            return 7000 if image_mode else 6000
        if "qwen" in model or "glm" in model:
            return 5800 if image_mode else 5000
        # Conservative fallback
        return 5200 if image_mode else 4500

    def _get_auto_strategy(
        self,
        text: str,
        image_mode: bool = False,
        image_count: int = 0,
    ) -> Dict[str, Any]:
        """Choose long-content settings dynamically based on input size.

        Design principles:
        - Larger chunks = fewer API calls = faster overall
        - max_tokens must be generous enough for detailed notes but not exceed model context
        - continuation_rounds only needed if chunk is still likely to be cut short
        - For image notes: 1 big chunk per segment is better than many tiny ones
        """
        text_len = len(text or "")
        # Image notes always use detailed strategy regardless of user setting
        detail = "detailed" if image_mode else self.settings.note_detail_level

        chunk_size = int(self.settings.get("chunk_size", 14000) or 14000)
        auto_chunk = bool(self.settings.get("auto_chunk_summary", True))
        auto_continue = bool(self.settings.get("auto_continue_summary", True))
        continuation_rounds = int(self.settings.get("continuation_rounds", 1) or 1)
        max_tokens = self._get_safe_max_tokens(
            text,
            image_mode=image_mode,
            image_count=image_count,
        )

        if not self.settings.get("auto_optimize_long_content", True):
            return {
                "chunk_size": chunk_size,
                "auto_chunk": auto_chunk,
                "auto_continue": auto_continue,
                "continuation_rounds": continuation_rounds,
                "max_tokens": max_tokens,
            }

        if detail == "detailed":
            # Detailed mode: prioritize completeness over speed
            # Larger chunks = fewer API calls, higher max_tokens = less truncation
            if image_mode:
                # Image notes: prioritize completeness and cross-model stability.
                if text_len > 100000:
                    chunk_size = 18000
                    continuation_rounds = max(continuation_rounds, 2)
                    max_tokens = min(max_tokens, 4800)
                elif text_len > 60000:
                    chunk_size = 20000
                    continuation_rounds = max(continuation_rounds, 2)
                    max_tokens = min(max_tokens, 5200)
                elif text_len > 30000:
                    chunk_size = 22000
                    continuation_rounds = max(continuation_rounds, 1)
                    max_tokens = min(max_tokens, 5600)
                else:
                    chunk_size = 26000
                    continuation_rounds = max(continuation_rounds, 1)
                    max_tokens = min(max_tokens, 6200)
            else:
                if text_len > 80000:
                    chunk_size = 12000
                    continuation_rounds = max(continuation_rounds, 1)
                    max_tokens = min(max_tokens, 4000)
                elif text_len > 50000:
                    chunk_size = 14000
                    continuation_rounds = max(continuation_rounds, 1)
                    max_tokens = min(max_tokens, 4200)
                elif text_len > 25000:
                    chunk_size = 16000
                    continuation_rounds = max(continuation_rounds, 1)
                    max_tokens = min(max_tokens, 4500)
                elif text_len > 12000:
                    chunk_size = 18000
                    continuation_rounds = 0
                    max_tokens = min(max_tokens, 5000)
                else:
                    # Short content: single call, generous output
                    chunk_size = 20000
                    continuation_rounds = 0
                    max_tokens = min(max_tokens, 5500)
        else:
            # Standard mode: balance speed and quality
            if text_len > 80000:
                chunk_size = 14000
                continuation_rounds = max(continuation_rounds, 1)
                max_tokens = min(max_tokens, 2800)
            elif text_len > 50000:
                chunk_size = 16000
                continuation_rounds = max(continuation_rounds, 1)
                max_tokens = min(max_tokens, 3000)
            elif text_len > 25000:
                chunk_size = 18000
                max_tokens = min(max_tokens, 3200)
            elif text_len > 12000:
                chunk_size = 20000
                continuation_rounds = 0
                max_tokens = min(max_tokens, 3600)
            else:
                chunk_size = 22000
                continuation_rounds = 0
                max_tokens = min(max_tokens, 4000)

        return {
            "chunk_size": chunk_size,
            "auto_chunk": auto_chunk,
            "auto_continue": auto_continue,
            "continuation_rounds": continuation_rounds,
            "max_tokens": max_tokens,
        }

    def _looks_truncated(self, text: str) -> bool:
        """Heuristic detection for obviously truncated output.

        Be conservative: only flag clear structural breaks.
        False positives cause unnecessary extra API calls (slow + expensive).
        """
        s = (text or "").rstrip()
        if not s:
            return False
        tail = s[-200:]
        # Ends mid-sentence on a structural marker
        if re.search(r"(?:^|\n)#{1,6}\s*$", tail):
            return True  # heading with no content
        if tail.rstrip().endswith(("：", ":", "（", "(", "[", "#")):
            return True
        # Unclosed code block
        if re.search(r"```[\w]*\n(?:(?!```)[\s\S])*$", s):
            return True
        # Unbalanced brackets (only if significantly off — not just 1)
        if s.count("(") - s.count(")") > 2:
            return True
        if s.count("[") - s.count("]") > 2:
            return True
        # Unclosed LaTeX block
        if s.count("$$") % 2 == 1:
            return True
        # List item started but not finished (e.g. "- **Q:** " at the very end)
        last_line = s.splitlines()[-1].strip() if s.splitlines() else ""
        if re.match(r"^[-*]\s+\*\*[^*]+\*\*\s*$", last_line):
            return True
        # Numbered item started but cut off (e.g. "3. ")
        if re.match(r"^\d+\.\s*$", last_line):
            return True
        return False

    def _finish_reason_indicates_truncation(self, finish_reason: Optional[str]) -> bool:
        """Treat API-side length stops as definitive truncation signals."""
        return (finish_reason or "").strip().lower() in {"length", "max_tokens"}

    def _merge_continuation_text(self, existing: str, addition: str) -> str:
        """Append continuation text while removing simple overlap with the existing tail."""
        base = (existing or "").rstrip()
        extra = (addition or "").strip()
        if not base:
            return extra
        if not extra:
            return base
        max_overlap = min(len(base), len(extra), 1200)
        for size in range(max_overlap, 80, -1):
            if base[-size:] == extra[:size]:
                extra = extra[size:].lstrip()
                break
        if not extra:
            return base
        return base + "\n\n" + extra

    def _should_request_continuation(
        self,
        text: str,
        finish_reason: Optional[str] = None,
    ) -> bool:
        """Decide whether another continuation call is worth making."""
        return self._finish_reason_indicates_truncation(
            finish_reason
        ) or self._looks_truncated(text)

    def _get_ai_parallelism(self) -> int:
        """Return the configured AI concurrency with safe bounds."""
        try:
            configured = int(self.settings.get("max_concurrent_ai", 1) or 1)
        except Exception:
            configured = 1
        return max(1, min(configured, 5))

    def _continue_summary(
        self,
        existing_summary: str,
        title: str = "",
        stop_callback=None,
        log_callback=None,
    ) -> Dict[str, Any]:
        """Ask model to continue a truncated summary without repeating previous content."""
        result = {
            "success": False,
            "summary": "",
            "error": None,
            "tokens_used": 0,
            "cached": False,
            "processing_time": 0,
            "stopped": False,
            "finish_reason": None,
            "truncated": False,
        }
        start_time = time.time()
        if not self.client and not self._init_client():
            result["error"] = "Failed to initialize API client"
            return result

        try:
            if stop_callback and stop_callback():
                raise SummaryStoppedError()

            prompt = (
                "下面是一篇尚未写完的学习笔记。请从结尾继续写，不要重复前文，不要重新开头，"
                "优先补全未完成的小节、列表、代码块、公式说明和总结，使 Markdown 结构自然闭合。\n\n"
                f"标题：{title or '未命名'}\n\n"
                "已有内容：\n"
                f"{existing_summary}"
            )
            response = self._chat_completion_with_retry(
                "笔记续写",
                stop_callback=stop_callback,
                log_callback=log_callback,
                model=self.settings.model,
                messages=[
                    {
                        "role": "system",
                        "content": "你是一个专业的学习笔记补全助手。只继续补全后续内容，不要重复已有内容。",
                    },
                    {"role": "user", "content": prompt},
                ],
                max_tokens=min(4500, self._get_safe_max_tokens(existing_summary)),
                temperature=self.settings.temperature,
            )
            if stop_callback and stop_callback():
                raise SummaryStoppedError()
            if response.choices:
                finish_reason = getattr(response.choices[0], "finish_reason", None)
                result["success"] = True
                result["summary"] = self._clean_model_output(
                    response.choices[0].message.content
                )
                result["tokens_used"] = (
                    response.usage.total_tokens if response.usage else 0
                )
                result["finish_reason"] = finish_reason
                result["truncated"] = self._finish_reason_indicates_truncation(
                    finish_reason
                )
            else:
                result["error"] = "Empty response from API"
        except SummaryStoppedError:
            result["stopped"] = True
            result["error"] = "用户已停止"
        except Exception as e:
            result["error"] = f"续写失败: {e}"
            self.logger.error(f"续写失败: {e}")

        result["processing_time"] = time.time() - start_time
        return result

    def _normalize_markdown_headings(self, text: str, level_shift: int = 1) -> str:
        """Shift markdown heading levels down to avoid stitched documents having multiple H1s."""
        lines = []
        for line in (text or "").splitlines():
            m = re.match(r"^(#{1,6})(\s+.*)$", line)
            if m:
                hashes, rest = m.groups()
                new_level = min(6, len(hashes) + level_shift)
                lines.append("#" * new_level + rest)
            else:
                lines.append(line)
        return "\n".join(lines)

    def _slugify_heading(self, text: str) -> str:
        """Generate a simple markdown anchor slug."""
        s = re.sub(r"[`*~\[\](){}<>]", "", text.strip().lower())
        s = re.sub(r"\s+", "-", s)
        s = re.sub(r"[^\w\-\u4e00-\u9fff]", "", s)
        return s.strip("-") or "section"

    def _build_markdown_toc(self, markdown_text: str, max_items: int = 40) -> str:
        """Build a simple TOC from markdown headings."""
        items = []
        for line in (markdown_text or "").splitlines():
            m = re.match(r"^(#{2,4})\s+(.+?)\s*$", line)
            if not m:
                continue
            level = len(m.group(1))
            title = m.group(2).strip()
            indent = "  " * max(0, level - 2)
            items.append(f"{indent}- [{title}](#{self._slugify_heading(title)})")
            if len(items) >= max_items:
                break
        if not items:
            return ""
        return "## 目录\n\n" + "\n".join(items) + "\n"

    def _strip_reasoning_blocks(self, text: str) -> str:
        """Remove leaked reasoning blocks such as <think>...</think>."""
        cleaned = text or ""
        for tag in ("think", "thinking"):
            cleaned = re.sub(
                rf"<{tag}\b[^>]*>[\s\S]*?</{tag}>",
                "",
                cleaned,
                flags=re.IGNORECASE,
            )
            cleaned = re.sub(rf"</?{tag}\b[^>]*>", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"(?m)^[ \t]*```(?:xml|html)?[ \t]*$", "", cleaned)
        return cleaned

    def _strip_supplementary_images_section(self, text: str) -> str:
        """Remove the fallback appendix section that only lists leftover images."""
        cleaned = text or ""
        marker = re.search(r"(?m)^##\s+补充图示\s*$", cleaned)
        if not marker:
            return cleaned
        trailing = cleaned[marker.end() :]
        if re.search(r"(?m)^#{1,6}\s+", trailing):
            return cleaned
        return cleaned[: marker.start()].rstrip()

    def _clean_model_output(self, text: str) -> str:
        """Normalize model output for user-facing markdown."""
        cleaned = self._strip_reasoning_blocks(text)
        cleaned = self._strip_supplementary_images_section(cleaned)
        cleaned = repair_markdown(cleaned)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        return cleaned.strip()

    def _clean_chunk_artifacts(self, text: str) -> str:
        """Remove visible chunk labels from merged long-video notes."""
        lines = []
        chunk_heading = re.compile(
            r"^#{1,6}\s*.*("
            r"分段摘要|中间汇总|"
            r"第\s*\d+\s*/\s*\d+\s*段|"
            r"第\s*\d+\s*段|"
            r"图文第\s*\d+\s*/\s*\d+\s*段|"
            r"segment\s*\d+"
            r").*$",
            re.IGNORECASE,
        )
        chunk_quote = re.compile(
            r"^>\s*.*(本段|当前分段|第\s*\d+\s*/\s*\d+\s*段|第\s*\d+\s*段).*$",
            re.IGNORECASE,
        )
        for line in (text or "").splitlines():
            stripped = line.strip()
            if chunk_heading.match(stripped):
                continue
            if chunk_quote.match(stripped):
                continue
            lines.append(line)
        cleaned = "\n".join(lines)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        return cleaned.strip()

    def _needs_structure_completion(self, text: str, is_chunked: bool = False) -> bool:
        """Detect missing top-level sections in a seemingly finished note.

        For chunked notes, skip section checks — each chunk is a partial segment,
        not a full structured note. Only check for obvious truncation signs.
        """
        s = text or ""
        if not s.strip():
            return False
        # For chunked notes, only check for obvious truncation
        if is_chunked:
            return self._looks_truncated(s)
        if self._looks_truncated(s):
            return True
        h2_titles = re.findall(r"^##\s+(.+?)\s*$", s, flags=re.MULTILINE)
        if len(h2_titles) >= 2:
            return False
        finalish = re.search(
            r"^#{2,3}\s*(?:.*(?:总结|结论|建议|复盘|清单|重点|判断|收束|展望).*)$",
            s,
            flags=re.MULTILINE,
        )
        if h2_titles and finalish:
            return False
        if not h2_titles:
            return True
        # If ends with an incomplete Q entry
        if re.search(r"- \*\*Q:\*\*.+?$", s.splitlines()[-1] if s.splitlines() else ""):
            return True
        return False

    def _sanitize_note_component(self, value: str, fallback: str = "note") -> str:
        """Sanitize filenames/folder names for filesystem and markdown paths."""
        cleaned = (value or "").strip()
        cleaned = re.sub(r'[\\/:*?"<>|]', "_", cleaned)
        cleaned = re.sub(r"[\[\](){}#`!%&+=]", "_", cleaned)
        cleaned = re.sub(r"\s+", "_", cleaned)
        cleaned = re.sub(r"_+", "_", cleaned).strip("._ ")
        return cleaned or fallback

    def _build_safe_markdown_rel_path(self, *parts: str) -> str:
        """Build markdown-safe relative paths for local images."""
        cleaned_parts = [str(p).replace("\\", "/").strip("/ ") for p in parts if p]
        return "/".join(quote(p, safe="-_.~/") for p in cleaned_parts)

    def _dedupe_markdown_images(self, text: str) -> str:
        """Remove duplicate markdown image lines while preserving order."""
        seen = set()
        kept = []
        for line in (text or "").splitlines():
            stripped = line.strip()
            if stripped.startswith("![") and "](" in stripped:
                if stripped in seen:
                    continue
                seen.add(stripped)
            kept.append(line)
        return "\n".join(kept)

    def _ensure_image_refs_present(self, text: str, image_markdowns: List[str]) -> str:
        """Append any missing image references so screenshots are not lost."""
        content = text or ""
        missing = [img for img in image_markdowns if img and img not in content]
        if not missing:
            return content
        appendix = [
            "",
            "## 关键图示",
            "",
            "> 以下截图来自视频关键帧，已保留供复习对照。",
            "",
        ] + missing
        return content.rstrip() + "\n\n" + "\n".join(appendix)

    def _finalize_image_note_markdown(
        self, text: str, image_markdowns: List[str]
    ) -> str:
        """Post-process image notes to remove artifacts and duplicate images."""
        finalized = self._clean_model_output(text)
        finalized = self._ensure_image_refs_present(finalized, image_markdowns)
        finalized = self._dedupe_markdown_images(finalized)
        return finalized

    def _complete_missing_structure(
        self,
        existing_summary: str,
        title: str = "",
        stop_callback=None,
        log_callback=None,
    ) -> Dict[str, Any]:
        """Ask model to complete missing high-level sections instead of only continuing tail text."""
        result = {
            "success": False,
            "summary": "",
            "error": None,
            "tokens_used": 0,
            "cached": False,
            "processing_time": 0,
            "stopped": False,
            "finish_reason": None,
            "truncated": False,
        }
        start_time = time.time()
        if not self.client and not self._init_client():
            result["error"] = "Failed to initialize API client"
            return result
        try:
            if stop_callback and stop_callback():
                raise SummaryStoppedError()
            prompt = (
                "下面是一篇已经生成但结构不完整的学习笔记。请不要重写前文，"
                "只补齐缺失的后续结构模块，例如未完成的小节、Q&A 的回答、总结、关键见解、收尾部分。"
                "保持 Markdown 风格一致。\n\n"
                f"标题：{title or '未命名'}\n\n已有内容：\n{existing_summary}"
            )
            response = self._chat_completion_with_retry(
                "结构补写",
                stop_callback=stop_callback,
                log_callback=log_callback,
                model=self.settings.model,
                messages=[
                    {
                        "role": "system",
                        "content": "你是一个学习笔记结构补全助手。只补齐缺失章节，不要重复已有内容。",
                    },
                    {"role": "user", "content": prompt},
                ],
                max_tokens=min(
                    3500, self._get_model_default_output_budget(image_mode=True)
                ),
                temperature=self.settings.temperature,
            )
            if stop_callback and stop_callback():
                raise SummaryStoppedError()
            if response.choices:
                finish_reason = getattr(response.choices[0], "finish_reason", None)
                result["success"] = True
                result["summary"] = self._clean_model_output(
                    response.choices[0].message.content
                )
                result["tokens_used"] = (
                    response.usage.total_tokens if response.usage else 0
                )
                result["finish_reason"] = finish_reason
                result["truncated"] = self._finish_reason_indicates_truncation(
                    finish_reason
                )
            else:
                result["error"] = "Empty response from API"
        except SummaryStoppedError:
            result["stopped"] = True
            result["error"] = "用户已停止"
        except Exception as e:
            result["error"] = f"结构补写失败: {e}"
            self.logger.error(f"结构补写失败: {e}")
        result["processing_time"] = time.time() - start_time
        return result

    def _merge_partial_summaries(
        self,
        partial_summaries: List[str],
        title: str,
        chunk_size: int,
        stop_callback=None,
        log_callback=None,
    ) -> Dict[str, Any]:
        """Hierarchically merge long partial summaries to avoid a huge final merge prompt."""

        def _log(msg: str):
            if log_callback:
                log_callback(msg)
            self.logger.info(msg)

        current_level = [
            f"## 分段摘要 {i + 1}\n{summary}"
            for i, summary in enumerate(partial_summaries)
        ]
        merge_round = 1

        while True:
            combined = "\n\n".join(current_level)
            if len(combined) <= chunk_size:
                return {"success": True, "merged_text": combined}

            grouped_inputs = self._split_text_into_chunks(combined, chunk_size)
            if len(grouped_inputs) <= 1:
                return {"success": True, "merged_text": combined}

            _log(
                f"最终汇总内容较长，开始第 {merge_round} 轮中间汇总：{len(grouped_inputs)} 组"
            )
            next_level: List[str] = []
            for idx, group_text in enumerate(grouped_inputs, start=1):
                if stop_callback and stop_callback():
                    return {
                        "success": False,
                        "error": "用户已停止",
                        "stopped": True,
                    }
                group_title = f"{title}（中间汇总 第{merge_round}轮 {idx}/{len(grouped_inputs)}组）"
                merged = self._summarize_once(
                    group_text,
                    title=group_title,
                    stop_callback=stop_callback,
                    log_callback=log_callback,
                    max_tokens_override=min(
                        self._get_safe_max_tokens(group_text), 2600
                    ),
                    prompt_override=self._build_merge_note_template(
                        group_text,
                        title=group_title,
                        intermediate=True,
                    ),
                )
                if not merged.get("success"):
                    return merged
                group_summary = merged.get("summary", "")
                if self.settings.get("auto_continue_summary", True):
                    finish_reason = merged.get("finish_reason")
                    rounds = max(
                        0, int(self.settings.get("continuation_rounds", 1) or 1)
                    )
                    for _ in range(rounds):
                        if not self._should_request_continuation(
                            group_summary, finish_reason
                        ):
                            break
                        _log("检测到中间汇总可能被截断，正在续写补全...")
                        cont = self._continue_summary(
                            group_summary,
                            title=group_title,
                            stop_callback=stop_callback,
                            log_callback=log_callback,
                        )
                        if not cont.get("success"):
                            if cont.get("stopped"):
                                return cont
                            break
                        addition = cont.get("summary", "").strip()
                        if not addition:
                            break
                        group_summary = self._merge_continuation_text(
                            group_summary, addition
                        )
                        finish_reason = cont.get("finish_reason")
                next_level.append(group_summary)

            current_level = [
                f"## 中间汇总 {i + 1}\n{summary}"
                for i, summary in enumerate(next_level)
            ]
            merge_round += 1

    def _summarize_once(
        self,
        text: str,
        title: str = "",
        stream_callback=None,
        stop_callback=None,
        log_callback=None,
        max_tokens_override: Optional[int] = None,
        prompt_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Single API call summarization without automatic chunk splitting."""
        result = {
            "success": False,
            "summary": "",
            "error": None,
            "tokens_used": 0,
            "cached": False,
            "processing_time": 0,
            "stopped": False,
            "finish_reason": None,
            "truncated": False,
        }

        start_time = time.time()

        prompt_fingerprint = hashlib.md5(
            (prompt_override or "").encode("utf-8")
        ).hexdigest()
        cache_key = self._get_cache_key(text + "||PROMPT||" + prompt_fingerprint)
        cached = self._get_cached(cache_key)
        if cached:
            result["success"] = True
            result["summary"] = cached
            result["cached"] = True
            result["processing_time"] = time.time() - start_time
            result["truncated"] = False
            return result

        if not self.client and not self._init_client():
            result["error"] = "Failed to initialize API client"
            return result

        try:
            if stop_callback and stop_callback():
                raise SummaryStoppedError()

            prompt = self._compose_prompt(
                prompt_override or self.settings.get_summary_prompt(),
                {"text": text},
            )

            if title:
                prompt = f"视频标题: {title}\n\n{prompt}"

            self.logger.info(f"Sending request to API (text length: {len(text)} chars)")

            messages = [
                {
                    "role": "system",
                    "content": "你是一个专业的学习笔记生成助手，能够将视频字幕转换为结构化的学习笔记。请直接输出笔记内容，不要有多余的开场白。",
                },
                {"role": "user", "content": prompt},
            ]

            try:
                max_tokens = max_tokens_override or self._get_safe_max_tokens(text)
                if stream_callback:
                    stream = self._chat_completion_with_retry(
                        "普通笔记生成",
                        stop_callback=stop_callback,
                        log_callback=log_callback,
                        model=self.settings.model,
                        messages=messages,
                        max_tokens=max_tokens,
                        temperature=self.settings.temperature,
                        stream=True,
                    )
                    chunks = []
                    finish_reason = None
                    for chunk in stream:
                        if stop_callback and stop_callback():
                            raise SummaryStoppedError()
                        if not chunk.choices:
                            continue
                        finish_reason = (
                            getattr(chunk.choices[0], "finish_reason", None)
                            or finish_reason
                        )
                        if chunk.choices[0].delta.content:
                            content = chunk.choices[0].delta.content
                            chunks.append(content)
                            stream_callback(content)

                    summary = "".join(chunks)
                    if summary.strip():
                        result["success"] = True
                        result["summary"] = self._clean_model_output(summary)
                        result["finish_reason"] = finish_reason
                        result["truncated"] = self._finish_reason_indicates_truncation(
                            finish_reason
                        )
                        self._save_cache(cache_key, result["summary"])
                    else:
                        result["error"] = "Empty response from API"
                else:
                    response = self._chat_completion_with_retry(
                        "普通笔记生成",
                        stop_callback=stop_callback,
                        log_callback=log_callback,
                        model=self.settings.model,
                        messages=messages,
                        max_tokens=max_tokens,
                        temperature=self.settings.temperature,
                    )

                    if stop_callback and stop_callback():
                        raise SummaryStoppedError()

                    if response.choices:
                        finish_reason = getattr(
                            response.choices[0], "finish_reason", None
                        )
                        summary = self._clean_model_output(
                            response.choices[0].message.content
                        )
                        result["success"] = True
                        result["summary"] = summary
                        result["tokens_used"] = (
                            response.usage.total_tokens if response.usage else 0
                        )
                        result["finish_reason"] = finish_reason
                        result["truncated"] = self._finish_reason_indicates_truncation(
                            finish_reason
                        )
                        self._save_cache(cache_key, summary)
                    else:
                        result["error"] = "Empty response from API"
                        self.logger.error("Empty response from API")

                elapsed = time.time() - start_time
                if result["success"]:
                    self.logger.info(
                        f"Summary generated successfully ({elapsed:.1f}s, cached={result['cached']})"
                    )
                    if elapsed > 60:
                        self.logger.info(
                            "提示：生成时间较长，可尝试简洁模式、较小 max_tokens 或自动分段总结"
                        )

            except SummaryStoppedError:
                result["stopped"] = True
                result["error"] = "用户已停止"
            except openai.APIConnectionError as e:
                result["error"] = f"API 连接失败: {e}"
                self.logger.error(f"API 连接失败: {e}")
            except openai.RateLimitError as e:
                result["error"] = f"API 请求频率受限: {e}"
                self.logger.error(f"API 请求频率受限: {e}")
            except openai.APIStatusError as e:
                detail = self._get_api_error_detail(e)
                result["error"] = f"API 返回错误状态: {e.status_code} - {detail}"
                self.logger.error(f"API 返回错误状态: {e.status_code} - {detail}")
            except Exception as e:
                result["error"] = f"API 调用失败: {e}"
                self.logger.error(f"API 调用失败: {e}")

        except SummaryStoppedError:
            result["stopped"] = True
            result["error"] = "用户已停止"
        except Exception as e:
            result["error"] = f"处理过程出错: {e}"
            self.logger.error(f"处理过程出错: {e}")

        result["processing_time"] = time.time() - start_time
        return result

    def summarize(
        self,
        text: str,
        title: str = "",
        stream_callback=None,
        stop_callback=None,
        log_callback=None,
    ) -> Dict[str, Any]:
        """
        Summarize text content.

        Args:
            text: The subtitle/transcript text to summarize
            title: Optional title for context
            stream_callback: Optional callable(chunk: str) for streaming output

        Returns:
            Dict with success status, summary, and metadata
        """
        text = (text or "").strip()
        plain_template = self._build_plain_note_template(text)
        effective_length = len(text) + len(plain_template)
        strategy = self._get_auto_strategy("x" * effective_length)
        chunk_size = int(strategy["chunk_size"])
        use_chunking = bool(strategy["auto_chunk"])
        auto_continue = bool(strategy["auto_continue"])
        continuation_rounds = int(strategy["continuation_rounds"])
        save_chunk_summaries = bool(self.settings.get("save_chunk_summaries", False))

        def _log(msg: str):
            if log_callback:
                log_callback(msg)
            self.logger.info(msg)

        if self.settings.get("auto_optimize_long_content", True):
            _log(
                f"已启用智能长内容优化：chunk_size={chunk_size}, max_tokens={strategy['max_tokens']}, 续写={continuation_rounds}轮"
            )

        if not use_chunking or len(text) <= chunk_size:
            single = self._summarize_once(
                text,
                title=title,
                stream_callback=stream_callback,
                stop_callback=stop_callback,
                log_callback=log_callback,
                max_tokens_override=strategy["max_tokens"],
                prompt_override=plain_template,
            )
            if single.get("success") and auto_continue:
                merged = single.get("summary", "")
                finish_reason = single.get("finish_reason")
                for _ in range(max(0, continuation_rounds)):
                    if not self._should_request_continuation(merged, finish_reason):
                        break
                    _log("检测到笔记可能被截断，正在自动续写补全...")
                    cont = self._continue_summary(
                        merged,
                        title=title,
                        stop_callback=stop_callback,
                        log_callback=log_callback,
                    )
                    if not cont.get("success"):
                        if cont.get("stopped"):
                            return cont
                        break
                    addition = cont.get("summary", "").strip()
                    if not addition:
                        break
                    merged = self._merge_continuation_text(merged, addition)
                    finish_reason = cont.get("finish_reason")
                single["summary"] = merged
                single["finish_reason"] = finish_reason
                single["truncated"] = self._should_request_continuation(
                    merged, finish_reason
                )
            return single

        start_time = time.time()
        chunks = self._split_text_into_chunks(text, chunk_size)
        _log(f"文本较长，启用自动分段总结：共 {len(chunks)} 段")

        partial_summaries: List[str] = []
        chunk_details: List[Dict[str, Any]] = []
        for idx, chunk in enumerate(chunks, start=1):
            if stop_callback and stop_callback():
                return {
                    "success": False,
                    "summary": "",
                    "error": "用户已停止",
                    "tokens_used": 0,
                    "cached": False,
                    "processing_time": time.time() - start_time,
                    "stopped": True,
                }

            chunk_title = (
                f"{title}（第{idx}/{len(chunks)}段）"
                if title
                else f"第{idx}/{len(chunks)}段"
            )
            _log(f"正在生成分段笔记 {idx}/{len(chunks)} ...")
            chunk_result = self._summarize_once(
                chunk,
                title=chunk_title,
                stream_callback=None,
                stop_callback=stop_callback,
                log_callback=log_callback,
                max_tokens_override=min(strategy["max_tokens"], 2800),
                prompt_override=self._build_plain_segment_template(
                    chunk,
                    idx,
                    len(chunks),
                ),
            )
            if not chunk_result.get("success"):
                return chunk_result
            chunk_summary = chunk_result.get("summary", "")
            if auto_continue:
                finish_reason = chunk_result.get("finish_reason")
                for _ in range(max(0, continuation_rounds)):
                    if not self._should_request_continuation(
                        chunk_summary, finish_reason
                    ):
                        break
                    _log(
                        f"检测到分段笔记 {idx}/{len(chunks)} 可能被截断，正在续写补全..."
                    )
                    cont = self._continue_summary(
                        chunk_summary,
                        title=chunk_title,
                        stop_callback=stop_callback,
                        log_callback=log_callback,
                    )
                    if not cont.get("success"):
                        if cont.get("stopped"):
                            return cont
                        break
                    addition = cont.get("summary", "").strip()
                    if not addition:
                        break
                    chunk_summary = self._merge_continuation_text(
                        chunk_summary, addition
                    )
                    finish_reason = cont.get("finish_reason")
            partial_summaries.append(chunk_summary)
            chunk_details.append(
                {
                    "index": idx,
                    "title": chunk_title,
                    "input_chars": len(chunk),
                    "summary_chars": len(chunk_summary),
                    "summary": chunk_summary,
                }
            )

        if save_chunk_summaries and title:
            try:
                safe_chunk_title = re.sub(r'[\\/:*?"<>|]', "_", title)
                chunk_dir = self.settings.output_dir / f"{safe_chunk_title}_chunks"
                chunk_dir.mkdir(parents=True, exist_ok=True)
                for detail in chunk_details:
                    chunk_file = chunk_dir / f"chunk_{detail['index']:02d}.md"
                    chunk_file.write_text(detail["summary"], encoding="utf-8")
                _log(f"已保存分段中间笔记：{chunk_dir.name}")
            except Exception as e:
                self.logger.warning(f"保存分段中间笔记失败: {e}")

        merge_result = self._merge_partial_summaries(
            partial_summaries,
            title=title or "自动汇总",
            chunk_size=chunk_size,
            stop_callback=stop_callback,
            log_callback=log_callback,
        )
        if not merge_result.get("success"):
            return merge_result

        merged_text = merge_result.get("merged_text", "")
        merge_title = f"{title}（自动汇总）" if title else "自动汇总"
        final_result = self._summarize_once(
            merged_text,
            title=merge_title,
            stream_callback=stream_callback,
            stop_callback=stop_callback,
            log_callback=log_callback,
            max_tokens_override=min(
                self._get_safe_max_tokens(merged_text), strategy["max_tokens"]
            ),
            prompt_override=self._build_merge_note_template(
                merged_text,
                title=merge_title,
            ),
        )
        if final_result.get("success") and auto_continue:
            merged = final_result.get("summary", "")
            finish_reason = final_result.get("finish_reason")
            for _ in range(max(0, continuation_rounds)):
                if not self._should_request_continuation(merged, finish_reason):
                    break
                _log("检测到最终汇总可能被截断，正在自动续写补全...")
                cont = self._continue_summary(
                    merged,
                    title=merge_title,
                    stop_callback=stop_callback,
                    log_callback=log_callback,
                )
                if not cont.get("success"):
                    if cont.get("stopped"):
                        return cont
                    break
                addition = cont.get("summary", "").strip()
                if not addition:
                    break
                merged = self._merge_continuation_text(merged, addition)
                finish_reason = cont.get("finish_reason")
            final_result["summary"] = merged
            final_result["finish_reason"] = finish_reason
            final_result["truncated"] = self._should_request_continuation(
                merged, finish_reason
            )
        if final_result.get("success"):
            final_result["summary"] = self._clean_chunk_artifacts(
                final_result.get("summary", "")
            )
            final_result["chunk_count"] = len(chunks)
            final_result["chunk_details"] = chunk_details
        final_result["processing_time"] = time.time() - start_time
        return final_result

    def summarize_file(
        self,
        file_path: Path,
        output_dir: Path = None,
        stop_callback=None,
        log_callback=None,
    ) -> Dict[str, Any]:
        """
        Summarize a subtitle file and save the result.

        Args:
            file_path: Path to the subtitle file (.srt, .txt, etc.)
            output_dir: Directory to save the summary (default: settings.output_dir)

        Returns:
            Dict with success status and output path
        """
        result = {
            "success": False,
            "output_path": None,
            "output_paths": [],
            "error": None,
        }

        if not file_path.exists():
            result["error"] = f"File not found: {file_path}"
            return result

        # Read file content
        try:
            text = self._read_subtitle_file(file_path)
        except Exception as e:
            result["error"] = f"Failed to read file: {e}"
            return result

        if not text.strip():
            result["error"] = "File is empty"
            return result

        # Get title from filename
        title = file_path.stem

        # Summarize
        summary_result = self.summarize(
            text,
            title,
            stop_callback=stop_callback,
            log_callback=log_callback,
        )

        if not summary_result["success"]:
            result["error"] = summary_result["error"]
            result["stopped"] = summary_result.get("stopped", False)
            return result

        # Save summary
        output_dir = output_dir or self.settings.output_dir
        output_dir.mkdir(parents=True, exist_ok=True)

        timestamp = time.strftime("%Y%m%d_%H%M%S")
        output_file = output_dir / f"{title}_summary_{timestamp}.md"

        try:
            saved = write_note_outputs(
                summary_result["summary"],
                output_file,
                self.settings.output_format,
                title=title,
            )

            result["success"] = True
            result["output_path"] = saved["primary_path"]
            result["output_paths"] = saved["output_paths"]
            result["chunk_count"] = summary_result.get("chunk_count", 1)
            self.logger.info(
                "Summary saved to: " + ", ".join(str(p) for p in result["output_paths"])
            )

        except Exception as e:
            result["error"] = f"Failed to save summary: {e}"

        return result

    def _read_subtitle_file(self, file_path: Path) -> str:
        """Read and clean subtitle file content."""
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()

        # If it's an SRT file, extract just the text
        if file_path.suffix.lower() == ".srt":
            return self._parse_srt(content)

        return content

    def _parse_srt(self, content: str) -> str:
        """Parse SRT format and extract text only."""
        lines = content.strip().split("\n")
        text_lines = []

        i = 0
        while i < len(lines):
            line = lines[i].strip()

            # Skip sequence numbers
            if line.isdigit():
                i += 1
                continue

            # Skip timestamp lines
            if "-->" in line:
                i += 1
                continue

            # Skip empty lines
            if not line:
                i += 1
                continue

            # This is actual subtitle text
            text_lines.append(line)
            i += 1

        return "\n".join(text_lines)

    def test_connection(self) -> bool:
        """Test API connection."""
        if not self._init_client():
            return False

        try:
            response = self._chat_completion_with_retry(
                "连接测试",
                model=self.settings.model,
                messages=[{"role": "user", "content": "Hi"}],
                max_tokens=5,
            )
            return bool(response.choices)
        except openai.APIConnectionError as e:
            self.logger.error(f"API 连接测试失败: {e}")
            return False
        except openai.RateLimitError as e:
            self.logger.error(f"API 请求频率受限: {e}")
            return False
        except openai.APIStatusError as e:
            detail = self._get_api_error_detail(e)
            self.logger.error(f"API 返回错误状态: {e.status_code} - {detail}")
            return False
        except Exception as e:
            self.logger.error(f"API 连接测试失败: {e}")
            return False

    def analyze_for_screenshots(
        self,
        srt_text: str,
        title: str = "",
        stop_callback=None,
        log_callback=None,
    ) -> Dict[str, Any]:
        """
        AI阶段1：分析SRT字幕，识别需要截图的关键时间戳。

        Args:
            srt_text: 完整的SRT字幕文本（包含时间戳）
            title: 视频标题

        Returns:
            Dict with:
            - success: bool
            - topic_name: str (AI生成的主题名)
            - screenshots: list of {"timestamp": "HH:MM:SS", "description": "..."}
            - error: str or None
        """
        result = {
            "success": False,
            "topic_name": "",
            "screenshots": [],
            "error": None,
        }

        if not self.client and not self._init_client():
            result["error"] = "Failed to initialize API client"
            return result

        if callable(stop_callback) and stop_callback():
            result["error"] = "Stopped"
            result["stopped"] = True
            return result

        try:
            prompt = self.settings.get_image_analysis_prompt().format(srt_text=srt_text)
            if title:
                prompt = f"视频标题: {title}\n\n{prompt}"

            self.logger.info(f"AI分析截图时间戳 (字幕长度: {len(srt_text)} chars)")

            response = self._chat_completion_with_retry(
                "截图分析",
                stop_callback=stop_callback,
                log_callback=log_callback,
                model=self.settings.model,
                messages=[
                    {
                        "role": "system",
                        "content": "你是一个视频内容分析助手，擅长识别视频中的关键视觉内容时刻。必须只返回完整、可解析的 JSON，不要输出解释、代码块外文本或不完整片段。",
                    },
                    {"role": "user", "content": prompt},
                ],
                max_tokens=3200,
                temperature=0.2,
            )

            if not response.choices:
                result["error"] = "Empty response from API"
                return result

            if callable(stop_callback) and stop_callback():
                result["error"] = "Stopped"
                result["stopped"] = True
                return result

            content = response.choices[0].message.content.strip()

            # Log raw response for debugging
            if len(content) > 500:
                self.logger.info(f"AI原始响应（前500字符）: {content[:500]}...")
            else:
                self.logger.info(f"AI原始响应: {content}")

            json_str = self._extract_json_string(content)

            if len(json_str) > 500:
                self.logger.info(f"提取的JSON字符串（前500字符）: {json_str[:500]}...")
            else:
                self.logger.info(f"提取的JSON字符串: {json_str}")

            try:
                data = json.loads(json_str)
            except json.JSONDecodeError as e:
                self.logger.warning(f"JSON解析失败，尝试修复: {e}")
                try:
                    data = self._repair_screenshot_json(json_str)
                    self.logger.info("JSON修复成功")
                except json.JSONDecodeError as repair_error:
                    result["error"] = f"AI返回的JSON格式无效: {repair_error}"
                    self.logger.error(
                        f"JSON解析和修复均失败: {repair_error}\n原始内容: {content[:500]}"
                    )
                    return result

            result["success"] = True
            result["topic_name"] = data.get("topic_name", title or "未命名主题")
            result["screenshots"] = self._normalize_screenshots(
                data.get("screenshots", [])
            )

            if not result["screenshots"]:
                result["error"] = "AI未返回有效的截图计划"
                self.logger.warning("截图分析返回成功，但没有有效截图点")
                return result

            # Sanitize topic_name for use as filename
            # Remove characters that are invalid in filenames
            safe_name = self._sanitize_note_component(
                result["topic_name"], fallback=title or "未命名主题"
            )
            if not safe_name:
                safe_name = title or "未命名主题"
            result["topic_name"] = safe_name

            self.logger.info(
                f"AI分析完成: 主题={result['topic_name']}, 截图点={len(result['screenshots'])}个"
            )
        except openai.APIConnectionError as e:
            result["error"] = f"API 连接失败: {e}"
            self.logger.error(f"API 连接失败: {e}")
        except openai.RateLimitError as e:
            result["error"] = f"API 请求频率受限: {e}"
            self.logger.error(f"API 请求频率受限: {e}")
        except openai.APIStatusError as e:
            detail = self._get_api_error_detail(e)
            result["error"] = f"API 返回错误状态: {e.status_code} - {detail}"
            self.logger.error(f"API 返回错误状态: {e.status_code} - {detail}")
        except Exception as e:
            result["error"] = f"分析过程出错: {e}"
            self.logger.error(f"分析过程出错: {e}", exc_info=True)

        return result

    def summarize_with_images(
        self,
        text: str,
        title: str,
        image_info: list,
        images_folder_name: str,
        video_url: str = "",
        stream_callback=None,
        stop_callback=None,
        log_callback=None,
    ) -> Dict[str, Any]:
        """
        AI阶段2：生成带图片引用的图文学习笔记。

        Args:
            text: 字幕纯文本
            title: 视频标题
            image_info: 截图信息列表 [{"timestamp": "...", "description": "...", "filename": "001_00-02-35.png"}, ...]
            images_folder_name: 图片文件夹名称（用于构建相对路径）
            video_url: 视频链接（用于生成时间戳跳转）
            stream_callback: Optional callable(chunk: str) for streaming output

        Returns:
            Dict with success, summary, error, tokens_used, cached, processing_time
        """
        result = {
            "success": False,
            "summary": "",
            "error": None,
            "tokens_used": 0,
            "cached": False,
            "processing_time": 0,
            "stopped": False,
            "finish_reason": None,
            "truncated": False,
        }

        start_time = time.time()

        # Build image references — indexed by time for per-chunk filtering
        def _ts_to_seconds(ts_str: str) -> float:
            """Convert HH:MM:SS or MM:SS to seconds."""
            try:
                parts = [int(x) for x in ts_str.strip().split(":")]
                if len(parts) == 3:
                    return parts[0] * 3600 + parts[1] * 60 + parts[2]
                if len(parts) == 2:
                    return parts[0] * 60 + parts[1]
            except Exception:
                pass
            return -1.0

        image_refs_indexed: List[tuple] = []  # (seconds, ref_line)
        image_refs_lines = []
        for img in image_info:
            ts = img.get("timestamp", "")
            desc = img.get("description", "")
            filename = img.get("filename", "")
            rel_path = self._build_safe_markdown_rel_path(images_folder_name, filename)
            ref_line = f"![{desc}]({rel_path}) — 时间: {ts}"
            image_refs_lines.append(ref_line)
            image_refs_indexed.append((_ts_to_seconds(ts), ref_line))

        image_markdowns = [line.split(" — 时间:", 1)[0] for line in image_refs_lines]

        image_refs = (
            "\n".join(image_refs_lines) if image_refs_lines else "（无可用截图）"
        )

        image_template = self._build_image_note_template(text)
        effective_length = len(text) + len(image_refs) + len(image_template)
        strategy = self._get_auto_strategy(
            "x" * effective_length,
            image_mode=True,
            image_count=len(image_info),
        )

        def _log(msg: str):
            if log_callback:
                log_callback(msg)
            self.logger.info(msg)

        # Check cache
        cache_text = text + "||IMAGES||" + image_refs + "||URL||" + video_url
        cache_key = self._get_cache_key(cache_text)
        cached = self._get_cached(cache_key)
        if cached:
            result["success"] = True
            result["summary"] = cached
            result["cached"] = True
            result["processing_time"] = time.time() - start_time
            return result

        if not self.client and not self._init_client():
            result["error"] = "Failed to initialize API client"
            return result

        try:
            _log(
                f"生成图文笔记 (文本长度: {len(text)}, 图片: {len(image_info)}张, 自定义Prompt: {'是' if self.settings.get('custom_prompt', '').strip() else '否'})"
            )

            if self.settings.get("auto_optimize_long_content", True):
                _log(
                    f"图文笔记已启用智能长内容优化：chunk_size={strategy['chunk_size']}, max_tokens={strategy['max_tokens']}, 续写={strategy['continuation_rounds']}轮"
                )

            def _generate_image_note_once(
                body_text: str, note_title: str, refs_override: str = ""
            ) -> Dict[str, Any]:
                refs_to_use = refs_override if refs_override else image_refs
                prompt = self._compose_prompt(
                    image_template,
                    {
                        "text": body_text,
                        "image_refs": refs_to_use,
                        "video_url": video_url if video_url else "（无视频链接）",
                    },
                )
                if note_title:
                    prompt = f"视频标题: {note_title}\n\n{prompt}"

                messages = [
                    {
                        "role": "system",
                        "content": "你是一个专业的学习笔记生成助手，能够将视频字幕转换为结构化的图文学习笔记。截图信息只是文本形式的时间点、描述和相对路径，不是真实上传给模型的图片。请基于这些文本信息在合适位置生成 Markdown 图片引用，使用 LaTeX 公式、对比表、流程梳理、类比解释和 Q&A 帮助读者仅看笔记就理解内容。请直接输出笔记内容，不要有多余的开场白。",
                    },
                    {"role": "user", "content": prompt},
                ]

                response = self._chat_completion_with_retry(
                    "图文笔记生成",
                    stop_callback=stop_callback,
                    log_callback=log_callback,
                    model=self.settings.model,
                    messages=messages,
                    max_tokens=int(strategy["max_tokens"]),
                    temperature=self.settings.temperature,
                )
                if stop_callback and stop_callback():
                    raise SummaryStoppedError()
                if not response.choices:
                    return {"success": False, "error": "Empty response from API"}

                merged_summary = self._clean_model_output(
                    response.choices[0].message.content
                )
                finish_reason = getattr(response.choices[0], "finish_reason", None)
                if self.settings.get("auto_continue_summary", True):
                    for _ in range(max(0, int(strategy["continuation_rounds"]))):
                        if not self._should_request_continuation(
                            merged_summary, finish_reason
                        ):
                            break
                        _log("检测到图文笔记可能被截断，正在自动续写补全...")
                        cont = self._continue_summary(
                            merged_summary,
                            title=note_title,
                            stop_callback=stop_callback,
                            log_callback=log_callback,
                        )
                        if not cont.get("success"):
                            if cont.get("stopped"):
                                return cont
                            break
                        addition = cont.get("summary", "").strip()
                        if not addition:
                            break
                        merged_summary = self._merge_continuation_text(
                            merged_summary, addition
                        )
                        finish_reason = cont.get("finish_reason")

                merged_summary = self._finalize_image_note_markdown(
                    merged_summary, image_markdowns
                )

                return {
                    "success": True,
                    "summary": merged_summary,
                    "tokens_used": response.usage.total_tokens if response.usage else 0,
                    "finish_reason": finish_reason,
                    "truncated": self._should_request_continuation(
                        merged_summary, finish_reason
                    ),
                }

            if (
                self.settings.get("auto_chunk_summary", True)
                and effective_length > strategy["chunk_size"]
            ):
                text_chunks = self._split_text_into_chunks(text, strategy["chunk_size"])
                _log(f"图文笔记文本较长，启用分段生成：共 {len(text_chunks)} 段")

                total_chars = max(len(text), 1)
                max_ts = max((ts for ts, _ in image_refs_indexed), default=0)
                char_cursor = 0
                chunk_payloads: List[Dict[str, Any]] = []

                for idx, text_chunk in enumerate(text_chunks, start=1):
                    char_start = char_cursor
                    char_end = char_start + len(text_chunk)
                    char_cursor = char_end

                    chunk_refs = image_refs
                    if image_refs_indexed and max_ts > 0:
                        frac_start = char_start / total_chars
                        frac_end = char_end / total_chars
                        ts_start = frac_start * max_ts
                        ts_end = frac_end * max_ts
                        margin = max_ts * 0.08
                        relevant = [
                            r
                            for ts, r in image_refs_indexed
                            if ts >= 0 and ts_start - margin <= ts <= ts_end + margin
                        ]
                        if relevant:
                            chunk_refs = "\n".join(relevant)

                    chunk_payloads.append(
                        {
                            "index": idx,
                            "text": text_chunk,
                            "title": f"{title}（图文第{idx}/{len(text_chunks)}段）",
                            "refs": chunk_refs,
                        }
                    )

                def _generate_image_segment(payload: Dict[str, Any]) -> Dict[str, Any]:
                    if stop_callback and stop_callback():
                        return {
                            "success": False,
                            "error": "用户已停止",
                            "stopped": True,
                        }

                    idx = payload["index"]
                    text_chunk = payload["text"]
                    chunk_title = payload["title"]
                    chunk_refs = payload["refs"]
                    chunk_markdowns = [
                        line.split(" — 时间:", 1)[0]
                        for line in chunk_refs.splitlines()
                        if line.strip()
                    ]

                    seg_prompt = self._build_image_segment_template(text_chunk)
                    seg_prompt = seg_prompt.replace("{segment_index}", str(idx))
                    seg_prompt = seg_prompt.replace(
                        "{segment_total}", str(len(text_chunks))
                    )
                    seg_prompt = seg_prompt.replace("{image_refs}", chunk_refs)
                    seg_prompt = seg_prompt.replace("{video_url}", video_url or "")
                    seg_prompt = seg_prompt.replace("{text}", text_chunk)
                    seg_max_tokens = self._get_safe_max_tokens(
                        text_chunk,
                        image_mode=True,
                        image_count=len(chunk_markdowns),
                    )

                    try:
                        seg_response = self._chat_completion_with_retry(
                            f"图文分段 {idx}/{len(text_chunks)}",
                            stop_callback=stop_callback,
                            log_callback=log_callback,
                            model=self.settings.model,
                            messages=[
                                {
                                    "role": "system",
                                    "content": "你是专业学习笔记助手，善于生成结构清晰、详细完整的图文笔记段落。",
                                },
                                {"role": "user", "content": seg_prompt},
                            ],
                            max_tokens=seg_max_tokens,
                            temperature=self.settings.temperature,
                        )
                        if stop_callback and stop_callback():
                            raise SummaryStoppedError()
                        if not seg_response.choices:
                            return {
                                "success": False,
                                "error": "Empty API response for segment",
                            }

                        seg_text = self._clean_model_output(
                            seg_response.choices[0].message.content
                        )
                        finish_reason = getattr(
                            seg_response.choices[0], "finish_reason", None
                        )
                        if self.settings.get("auto_continue_summary", True):
                            for _ in range(
                                max(0, int(strategy["continuation_rounds"]))
                            ):
                                if not self._should_request_continuation(
                                    seg_text, finish_reason
                                ):
                                    break
                                cont = self._continue_summary(
                                    seg_text,
                                    title=chunk_title,
                                    stop_callback=stop_callback,
                                    log_callback=log_callback,
                                )
                                if not cont.get("success"):
                                    if cont.get("stopped"):
                                        return cont
                                    break
                                addition = cont.get("summary", "").strip()
                                if not addition:
                                    break
                                seg_text = self._merge_continuation_text(
                                    seg_text, addition
                                )
                                finish_reason = cont.get("finish_reason")

                        seg_text = self._finalize_image_note_markdown(
                            seg_text, chunk_markdowns
                        )
                        return {
                            "success": True,
                            "summary": seg_text,
                            "index": idx,
                            "needs_completion": self._should_request_continuation(
                                seg_text, finish_reason
                            ),
                        }
                    except SummaryStoppedError:
                        return {
                            "success": False,
                            "error": "用户已停止",
                            "stopped": True,
                        }
                    except Exception as seg_error:
                        return {"success": False, "error": str(seg_error)}

                partial_notes = [""] * len(text_chunks)
                segments_need_completion = False
                parallelism = min(self._get_ai_parallelism(), len(chunk_payloads))
                if parallelism > 1:
                    _log(f"图文分段生成启用 {parallelism} 路并发")
                    with ThreadPoolExecutor(max_workers=parallelism) as executor:
                        future_map = {
                            executor.submit(_generate_image_segment, payload): payload[
                                "index"
                            ]
                            for payload in chunk_payloads
                        }
                        for future in as_completed(future_map):
                            idx = future_map[future]
                            chunk_result = future.result()
                            if not chunk_result.get("success"):
                                for pending in future_map:
                                    if pending is not future:
                                        pending.cancel()
                                result["error"] = chunk_result.get("error")
                                result["stopped"] = chunk_result.get("stopped", False)
                                return result
                            partial_notes[idx - 1] = chunk_result.get("summary", "")
                            segments_need_completion = (
                                segments_need_completion
                                or chunk_result.get("needs_completion", False)
                            )
                            _log(f"图文分段笔记 {idx}/{len(text_chunks)} 已完成")
                else:
                    for payload in chunk_payloads:
                        _log(
                            f"正在生成图文分段笔记 {payload['index']}/{len(text_chunks)} ..."
                        )
                        chunk_result = _generate_image_segment(payload)
                        if not chunk_result.get("success"):
                            result["error"] = chunk_result.get("error")
                            result["stopped"] = chunk_result.get("stopped", False)
                            return result
                        partial_notes[payload["index"] - 1] = chunk_result.get(
                            "summary", ""
                        )
                        segments_need_completion = (
                            segments_need_completion
                            or chunk_result.get("needs_completion", False)
                        )

                # Build clean single document: header + segments joined
                overview_lines = [
                    "# 📚 " + (title or "图文学习笔记"),
                    "",
                    "> [!NOTE]",
                    f"> 本图文笔记按视频主线自动整理，已保留 {len(image_markdowns)} 张关键截图。",
                    "",
                ]
                cleaned_notes = [
                    self._clean_chunk_artifacts(note.strip())
                    for note in partial_notes
                    if note.strip()
                ]
                combined_body = "\n\n".join(note for note in cleaned_notes if note)
                toc = self._build_markdown_toc(combined_body)
                result["success"] = True
                result["summary"] = (
                    "\n".join(overview_lines) + toc + "\n" + combined_body
                )
                result["summary"] = self._finalize_image_note_markdown(
                    result["summary"], image_markdowns
                )
                result["summary"] = self._clean_chunk_artifacts(result["summary"])
                result["chunk_count"] = len(text_chunks)
                if segments_need_completion or self._needs_structure_completion(
                    result["summary"], is_chunked=True
                ):
                    _log("检测到图文笔记整体结构仍不完整，正在补齐缺失章节...")
                    completion = self._complete_missing_structure(
                        result["summary"],
                        title=title,
                        stop_callback=stop_callback,
                        log_callback=log_callback,
                    )
                    if completion.get("success") and completion.get("summary"):
                        result["summary"] = (
                            result["summary"].rstrip()
                            + "\n\n"
                            + completion.get("summary", "")
                        )
                    result["summary"] = self._finalize_image_note_markdown(
                        result["summary"], image_markdowns
                    )
                    result["summary"] = self._clean_chunk_artifacts(result["summary"])
                self._save_cache(cache_key, result["summary"])
            else:
                single_result = _generate_image_note_once(text, title)
                if not single_result.get("success"):
                    result["error"] = single_result.get("error")
                    result["stopped"] = single_result.get("stopped", False)
                else:
                    result["success"] = True
                    result["summary"] = single_result.get("summary", "")
                    result["tokens_used"] = single_result.get("tokens_used", 0)
                    result["finish_reason"] = single_result.get("finish_reason")
                    result["truncated"] = single_result.get("truncated", False)
                    if result["truncated"] or self._needs_structure_completion(
                        result["summary"]
                    ):
                        _log("检测到图文笔记结构不完整，正在自动补齐后续章节...")
                        completion = self._complete_missing_structure(
                            result["summary"],
                            title=title,
                            stop_callback=stop_callback,
                            log_callback=log_callback,
                        )
                        if completion.get("success") and completion.get("summary"):
                            result["summary"] = (
                                result["summary"].rstrip()
                                + "\n\n"
                                + completion.get("summary", "")
                            )
                    result["summary"] = self._finalize_image_note_markdown(
                        result["summary"], image_markdowns
                    )
                    self._save_cache(cache_key, result["summary"])

        except SummaryStoppedError:
            result["error"] = "用户已停止"
            result["stopped"] = True
        except openai.APIConnectionError as e:
            result["error"] = f"API 连接失败: {e}"
            self.logger.error(f"API 连接失败: {e}")
        except openai.RateLimitError as e:
            result["error"] = f"API 请求频率受限: {e}"
            self.logger.error(f"API 请求频率受限: {e}")
        except openai.APIStatusError as e:
            detail = self._get_api_error_detail(e)
            result["error"] = f"API 返回错误状态: {e.status_code} - {detail}"
            self.logger.error(f"API 返回错误状态: {e.status_code} - {detail}")
        except Exception as e:
            result["error"] = f"图文笔记生成失败: {e}"
            self.logger.error(f"图文笔记生成失败: {e}")

        result["processing_time"] = time.time() - start_time
        return result

    def _get_next_note_number(self, output_dir: Path) -> int:
        """获取下一个笔记序号（基于输出目录中已有的笔记文件）"""
        max_num = 0
        if output_dir.exists():
            for pattern in ("*.md", "*.html"):
                for f in output_dir.glob(pattern):
                    match = re.match(r"^(\d+)_", f.name)
                    if match:
                        num = int(match.group(1))
                        if num > max_num:
                            max_num = num
        return max_num + 1

    def summarize_file_with_images(
        self,
        file_path: Path,
        video_path: Path,
        screenshotter,
        output_dir: Path = None,
        video_url: str = "",
        log_callback=None,
        stop_callback=None,
    ) -> Dict[str, Any]:
        """
        图文笔记完整流程：分析字幕 → 截图 → 生成图文Markdown。

        Args:
            file_path: 字幕文件路径
            video_path: 视频文件路径
            screenshotter: VideoScreenshotter 实例
            output_dir: 输出目录
            video_url: 视频跳转链接(B站等) 或 空
            log_callback: 日志回调函数 (可选)

        Returns:
            Dict with success, output_path, images_dir, topic_name, error
        """
        result = {
            "success": False,
            "output_path": None,
            "output_paths": [],
            "images_dir": None,
            "topic_name": "",
            "error": None,
        }

        def _log(msg):
            if log_callback:
                log_callback(msg)
            self.logger.info(msg)

        if not file_path.exists():
            result["error"] = f"字幕文件不存在: {file_path}"
            return result

        if not video_path.exists():
            result["error"] = f"视频文件不存在: {video_path}"
            return result

        output_dir = output_dir or self.settings.output_dir
        output_dir.mkdir(parents=True, exist_ok=True)

        # Read SRT content (with timestamps for Phase 1)
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                srt_content = f.read()
        except Exception as e:
            result["error"] = f"读取字幕文件失败: {e}"
            return result

        title = file_path.stem

        # Phase 1: AI analyzes SRT for screenshot timestamps
        if callable(stop_callback) and stop_callback():
            result["error"] = "Stopped"
            result["stopped"] = True
            return result

        _log("  AI分析关键截图时间点...")
        analysis = self.analyze_for_screenshots(
            srt_content,
            title,
            stop_callback=stop_callback,
            log_callback=log_callback,
        )

        if not analysis["success"]:
            result["error"] = f"AI分析失败: {analysis['error']}"
            return result

        topic_name = analysis["topic_name"]
        screenshots_plan = analysis["screenshots"]
        result["topic_name"] = topic_name

        _log(f"  主题: {topic_name}, 计划截取 {len(screenshots_plan)} 张图片")

        # Determine note number and create output paths
        note_num = self._get_next_note_number(output_dir)
        note_filename = f"{note_num:02d}_{topic_name}.md"
        images_folder_name = f"{note_num:02d}_{topic_name}_images"
        images_dir = output_dir / images_folder_name

        # Phase 2: ffmpeg screenshots
        _log("  正在截取视频画面...")
        captured = screenshotter.capture_screenshots(
            video_path=str(video_path),
            timestamps=screenshots_plan,
            output_dir=str(images_dir),
            format=self.settings.get("screenshot_format", "png"),
            stop_callback=stop_callback,
            log_callback=_log,
        )
        _log(f"  截图完成: {len(captured)}/{len(screenshots_plan)} 张成功")

        if screenshots_plan and not captured:
            errors = getattr(screenshotter, "last_errors", []) or []
            detail = errors[-1] if errors else "ffmpeg未生成任何截图文件"
            result["error"] = f"截图全部失败: {detail}"
            return result

        if callable(stop_callback) and stop_callback():
            result["error"] = "Stopped"
            result["stopped"] = True
            return result

        # Phase 3: AI generates markdown with image references
        _log("  AI生成图文笔记...")
        text = self._read_subtitle_file(file_path)

        # 如果没有提供video_url，说明是本地视频，不生成跳转链接
        final_video_url = video_url if video_url else ""

        summary_result = self.summarize_with_images(
            text=text,
            title=title,
            image_info=captured,
            images_folder_name=images_folder_name,
            video_url=final_video_url,
            stop_callback=stop_callback,
            log_callback=log_callback,
        )

        if not summary_result["success"]:
            result["error"] = f"图文笔记生成失败: {summary_result['error']}"
            return result

        # Save the selected note output format(s)
        output_path = output_dir / note_filename
        try:
            saved = write_note_outputs(
                summary_result["summary"],
                output_path,
                self.settings.output_format,
                title=topic_name or title,
            )

            result["success"] = True
            result["output_path"] = saved["primary_path"]
            result["output_paths"] = saved["output_paths"]
            result["images_dir"] = images_dir
            saved_names = ", ".join(p.name for p in result["output_paths"])
            _log(f"  ✓ 图文笔记已保存: {saved_names}")

        except Exception as e:
            result["error"] = f"保存笔记失败: {e}"

        return result
