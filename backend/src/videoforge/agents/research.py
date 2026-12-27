"""Research-stage agents: research, YouTube discovery, trends, structure.

Copyright safeguards (section F) are enforced here:

* YouTube discovery uses the official Data API only and never downloads media.
* Research sources store ``licence`` and ``retrieved_at``.
* Scripts are generated originally (see :mod:`videoforge.agents.production`).
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Any

from videoforge.agents.base import Agent, AgentResult, AgentTask
from videoforge.core.logging import get_logger
from videoforge.core.net import safe_get

logger = get_logger(__name__)


class _HTMLTextExtractor(HTMLParser):
    """Minimal HTML→text (drops scripts/styles/tags)."""

    _SKIP = {"script", "style", "noscript", "svg", "head"}

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self.chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in self._SKIP:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP and self._skip_depth:
            self._skip_depth -= 1
        if tag in {"p", "div", "br", "li", "h1", "h2", "h3"}:
            self.chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            text = data.strip()
            if text:
                self.chunks.append(text + " ")

    def text(self) -> str:
        return "".join(self.chunks)


def html_to_text(html: str) -> str:
    parser = _HTMLTextExtractor()
    try:
        parser.feed(html)
    except Exception:  # malformed HTML — best effort
        return re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", parser.text()).strip()


def extractive_summary(text: str, *, query: str, max_sentences: int = 6) -> str:
    """Rank sentences by query-keyword overlap; keep original order."""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    sentences = [s.strip() for s in sentences if len(s.split()) >= 4]
    if not sentences:
        return text[:1000]
    keywords = {w.lower() for w in re.findall(r"[a-zA-Z]{4,}", query)}

    def score(sentence: str) -> int:
        words = set(re.findall(r"[a-zA-Z]{4,}", sentence.lower()))
        return len(words & keywords)

    ranked = sorted(enumerate(sentences), key=lambda pair: score(pair[1]), reverse=True)
    chosen = sorted(idx for idx, _ in ranked[:max_sentences])
    return " ".join(sentences[i] for i in chosen)


class ResearchAgent(Agent):
    name = "research"
    display_name = "Research Agent"
    description = "Gathers and summarises original research from user-supplied URLs or pasted text."
    stage = "research"

    def execute(self, task: AgentTask) -> AgentResult:
        topic = str(task.inputs.get("topic") or task.instruction or "").strip()
        urls: list[str] = list(task.inputs.get("urls") or [])
        inline_sources: list[dict[str, Any]] = list(task.inputs.get("sources") or [])
        if not topic and not urls and not inline_sources:
            return AgentResult.failed(error="inputs.topic, inputs.urls or inputs.sources required",
                                      agent_name=self.name)

        saved: list[dict[str, Any]] = []
        errors: list[str] = []
        corpus: list[str] = []

        for url in urls[:10]:
            try:
                raw, headers = safe_get(str(url), timeout=self.config.request_timeout_seconds)
                content_type = headers.get("content-type", "")
                html = raw.decode("utf-8", errors="replace")
                text = html_to_text(html) if "html" in content_type or "<" in html[:500] else html
                saved_row = self._save_source(task.project_id, title=str(url), url=str(url),
                                              source_type="web", content=text, licence="unknown",
                                              snippet=text[:500])
                corpus.append(text)
                saved.append(saved_row)
            except Exception as exc:
                self.logger.warning("research fetch failed", url=str(url), error=str(exc))
                errors.append(f"{url}: {exc}")

        for src in inline_sources[:10]:
            content = str(src.get("content") or src.get("text") or "")
            row = self._save_source(
                task.project_id,
                title=str(src.get("title") or src.get("url") or "inline"),
                url=str(src.get("url") or ""),
                source_type=str(src.get("source_type") or "provided"),
                content=content,
                licence=str(src.get("licence") or "provided-by-user"),
                snippet=content[:500],
            )
            corpus.append(content)
            saved.append(row)

        full_text = "\n\n".join(corpus).strip()
        summary = extractive_summary(full_text, query=topic or "overview") if full_text else \
            f"No external sources could be gathered for {topic!r}; using topic knowledge only."

        # Optional LLM polish; falls back silently to the extractive summary.
        llm = self.registry.invoke(
            "llm.route",
            {"prompt": (
                "Summarise the following research notes into 5 crisp bullet points for a video "
                f"about {topic!r}. Do not invent facts.\n\n{full_text[:6000]}"
            ),
             "cloud_opt_in": bool(task.inputs.get("llm_cloud_opt_in") or False),
             "project_id": task.project_id},
        )
        if llm.success and llm.output.get("text"):
            summary = str(llm.output["text"]).strip()

        return AgentResult.ok(
            output={
                "topic": topic,
                "sources_saved": len(saved),
                "errors": errors,
                "summary": summary,
            },
            artifacts=[row["url"] for row in saved if row.get("url")],
            agent_name=self.name,
        )

    def _save_source(self, project_id: int, *, title: str, url: str, source_type: str,
                     content: str, licence: str, snippet: str) -> dict[str, Any]:
        payload = {"title": title, "url": url, "licence": licence, "source_type": source_type}
        if self.session_factory is None:
            return payload
        with self.session_factory.create() as session:
            from videoforge.db.repositories.research_repo import ResearchRepository

            repo = ResearchRepository(session)
            row = repo.add_source(
                project_id=project_id, title=title[:512], url=url,
                source_type=source_type, snippet=snippet, content=content[:200_000],
                licence=licence, metadata={"retrieved_via": "research-agent"},
            )
            session.commit()
            payload["id"] = row.id
        return payload


class YouTubeDiscoveryAgent(Agent):
    name = "youtube_discovery"
    display_name = "YouTube Discovery Agent"
    description = "Discovers videos via the YouTube Data API (metadata only; never downloads media)."
    stage = "research"

    def execute(self, task: AgentTask) -> AgentResult:
        query = str(task.inputs.get("query") or task.instruction or "").strip()
        max_results = int(task.inputs.get("max_results") or 10)
        if not query:
            return AgentResult.failed(error="inputs.query required", agent_name=self.name)

        result = self.registry.invoke(
            "youtube.search", {"query": query, "max_results": max_results}
        )
        if not result.success:
            # Fail closed with actionable guidance; nothing is fabricated.
            return AgentResult.skipped(
                reason=f"YouTube discovery unavailable: {result.error}",
                agent_name=self.name,
            )

        saved = 0
        if self.session_factory is not None:
            with self.session_factory.create() as session:
                from videoforge.db.repositories.research_repo import ResearchRepository

                repo = ResearchRepository(session)
                for item in result.output.get("results", []):
                    repo.add_source(
                        project_id=task.project_id,
                        title=str(item.get("title", ""))[:512],
                        url=str(item.get("url", "")),
                        source_type="youtube",
                        snippet=str(item.get("description", ""))[:1000],
                        licence="youtube-standard-licence",
                        metadata={
                            "video_id": item.get("video_id"),
                            "channel": item.get("channel"),
                            "published_at": item.get("published_at"),
                            "discovered_via": "youtube-data-api-v3",
                        },
                    )
                    saved += 1
                session.commit()
        return AgentResult.ok(
            output={"query": query, "results": result.output.get("results", []),
                    "total": result.output.get("total", 0), "sources_saved": saved},
            agent_name=self.name,
        )


class TrendAnalysisAgent(Agent):
    name = "trend_analysis"
    display_name = "Trend Analysis Agent"
    description = "Scores research volume and keyword velocity to rank topics (deterministic, local)."
    stage = "research"

    def execute(self, task: AgentTask) -> AgentResult:
        topic = str(task.inputs.get("topic") or task.instruction or "").strip()
        if not topic:
            return AgentResult.failed(error="inputs.topic required", agent_name=self.name)

        source_texts: list[str] = []
        if self.session_factory is not None:
            with self.session_factory.create() as session:
                from videoforge.db.repositories.research_repo import ResearchRepository

                repo = ResearchRepository(session)
                for src in repo.list_by_project(task.project_id, limit=50):
                    source_texts.append(f"{src.title} {src.snippet}")

        haystack = " ".join(source_texts).lower()
        keywords = [w for w in re.findall(r"[a-z]{4,}", topic.lower())] + [
            "documentary", "story", "why", "how", "explained",
        ]
        score = 0.0
        for kw in keywords:
            score += haystack.count(kw) * 2.0
        score += len(source_texts) * 5.0
        score = round(min(score, 100.0), 1)

        saved: dict[str, Any] | None = None
        if self.session_factory is not None:
            with self.session_factory.create() as session:
                from videoforge.db.repositories.research_repo import ResearchRepository

                repo = ResearchRepository(session)
                trend = repo.add_trend(
                    topic=topic,
                    project_id=task.project_id,
                    platform="global",
                    signal="research-volume",
                    score=score,
                    metadata={"source_count": len(source_texts),
                              "keyword_hits": {kw: haystack.count(kw) for kw in keywords}},
                )
                session.commit()
                saved = {"id": trend.id, "score": trend.score}

        return AgentResult.ok(
            output={
                "topic": topic,
                "score": score,
                "source_count": len(source_texts),
                "trend": saved,
                "verdict": "strong" if score >= 50 else "moderate" if score >= 20 else "weak",
            },
            agent_name=self.name,
        )


class VideoStructureAnalysisAgent(Agent):
    name = "video_structure_analysis"
    display_name = "Video Structure Analysis Agent"
    description = "Derives hook/section/pacing structure from a transcript or script (metadata-safe analysis)."
    stage = "research"

    def execute(self, task: AgentTask) -> AgentResult:
        text = str(task.inputs.get("text") or "").strip()
        script_id = task.inputs.get("script_id")
        if not text and script_id and self.session_factory is not None:
            with self.session_factory.create() as session:
                from videoforge.db.repositories.script_repo import ScriptRepository

                script = ScriptRepository(session).get(int(script_id))
                text = (script.content if script else "") or ""
        if not text:
            return AgentResult.failed(
                error="inputs.text or a resolvable inputs.script_id required",
                agent_name=self.name,
            )

        blocks = [b.strip() for b in re.split(r"\n\s*\n|\r?\n- ", text) if b.strip()]
        cta_words = ("subscribe", "like", "share", "comment", "follow", "link in the description")
        sections: list[dict[str, Any]] = []
        for idx, block in enumerate(blocks):
            words = len(block.split())
            lowered = block.lower()
            if idx == 0:
                kind = "hook"
            elif any(w in lowered for w in cta_words):
                kind = "call-to-action"
            elif any(w in lowered for w in ("because", "research", "evidence", "according to", "study")):
                kind = "evidence"
            elif any(w in lowered for w in ("how", "step", "first", "then", "finally")):
                kind = "how-to"
            else:
                kind = "body"
            sections.append({
                "index": idx,
                "kind": kind,
                "word_count": words,
                "estimated_seconds": round(words / 180.0 * 60.0, 1),
                "preview": block[:120],
            })

        total_words = sum(s["word_count"] for s in sections)
        hook = sections[0]["preview"] if sections else ""
        return AgentResult.ok(
            output={
                "sections": sections,
                "section_count": len(sections),
                "total_words": total_words,
                "estimated_minutes": round(total_words / 180.0, 1),
                "hook": hook,
                "cta_present": any(s["kind"] == "call-to-action" for s in sections),
                "pacing_wpm": 180,
            },
            agent_name=self.name,
        )
