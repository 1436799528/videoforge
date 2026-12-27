"""Scripting-stage agents: scriptwriting, scene planning, voice, subtitles."""

from __future__ import annotations

import math
import re
import wave
from pathlib import Path
from typing import Any

from videoforge.agents.base import Agent, AgentResult, AgentTask
from videoforge.agents.utils import chunk_text_into_scenes, estimate_duration_seconds

NARRATOR_WPM = 180


def _word_count(text: str) -> int:
    return len(text.split())


class ScriptwritingAgent(Agent):
    name = "scriptwriting"
    display_name = "Scriptwriting Agent"
    description = "Generates an original narration script (llm.route: local Ollama, or the opt-in free-tier cloud chain; deterministic fallback otherwise)."
    stage = "script"

    def execute(self, task: AgentTask) -> AgentResult:
        topic = str(task.inputs.get("topic") or task.instruction or "").strip()
        if not topic:
            return AgentResult.failed(error="inputs.topic required", agent_name=self.name)
        tone = str(task.inputs.get("tone") or "informative")
        language = str(task.inputs.get("language") or "en")
        target_words = int(task.inputs.get("word_count") or 700)
        research_summary = str(task.inputs.get("research_summary") or "").strip()
        outline_hints = list(task.inputs.get("outline") or [])

        prompt = (
            f"Write an original {target_words}-word {tone} narration script in {language} for a "
            f"video about: {topic}\n\n"
            "Use a strong cold-open hook, clearly titled sections, concrete examples, and a short "
            "call-to-action at the end. Do not quote other creators. Output only the script.\n"
        )
        if research_summary:
            prompt += f"\nResearch notes (use as facts, do not invent beyond them):\n{research_summary[:5000]}\n"
        if outline_hints:
            prompt += "\nRequired sections:\n" + "\n".join(f"- {h}" for h in outline_hints)

        model_used = "fallback:template"
        llm = self.registry.invoke(
            "llm.route",
            {"prompt": prompt,
             "cloud_opt_in": bool(task.inputs.get("llm_cloud_opt_in") or False),
             "project_id": task.project_id},
        )
        if llm.success and llm.output.get("text"):
            content = str(llm.output["text"]).strip()
            model_used = f"{llm.output.get('provider', '?')}:{llm.output.get('model', '?')}"
        else:
            self.logger.info("LLM unavailable; using deterministic template generator",
                             reason=llm.error)
            content = self._fallback_script(topic, tone, target_words, research_summary)

        words = _word_count(content)
        title = str(task.inputs.get("title") or topic.title())[:512]

        script_id = None
        if self.session_factory is not None:
            with self.session_factory.create() as session:
                from videoforge.db.repositories.script_repo import ScriptRepository

                repo = ScriptRepository(session)
                script = repo.create_script(
                    project_id=task.project_id,
                    title=title,
                    topic=topic,
                    tone=tone,
                    language=language,
                    content=content,
                    outline=[{"section": i + 1, "hint": h} for i, h in enumerate(outline_hints)],
                    word_count=words,
                    model_used=model_used,
                )
                session.commit()
                script_id = script.id

        return AgentResult.ok(
            output={
                "script_id": script_id,
                "title": title,
                "content": content,
                "word_count": words,
                "estimated_seconds": estimate_duration_seconds(words),
                "model_used": model_used,
            },
            agent_name=self.name,
        )

    # -- deterministic fallback ------------------------------------------------
    def _fallback_script(self, topic: str, tone: str, target_words: int, summary: str) -> str:
        """Original template generator used when no LLM is available.

        Produces coherent, original narration from the topic and any research
        summary. It never quotes external content.
        """
        facts = [line.lstrip("-• ").strip() for line in summary.splitlines() if line.strip()]
        facts = facts[:8]

        def section(title: str, body: list[str]) -> str:
            joined = "\n\n".join(body)
            return f"{title}\n\n{joined}"

        intro = [
            f"What if everything you thought you knew about {topic} was only half the story?",
            f"In the next few minutes, we unpack what actually matters, why it matters now, and what "
            f"it means for you.",
        ]
        body_sections = [
            section("Why it matters", [
                f"{topic.capitalize()} is not just a headline. It is a lens for understanding how the "
                "world around us works, and why the details that most people skip are the ones that "
                "change the outcome.",
                *(facts[:2] or [f"At its core, {topic} rewards the curious: those willing to look past "
                                 "the obvious pattern see the structure underneath it."]),
            ]),
            section("The evidence", [
                "Let's start with what is actually known.",
                *(facts[2:5] or [
                    "First, the fundamentals rarely change: the underlying mechanisms are stable even "
                    "when the surface headlines do.",
                    "Second, the people who get this right tend to ask better questions, not just "
                    "find better answers.",
                ]),
            ]),
            section("What most people miss", [
                "Popular accounts compress complexity into a single sentence. That is useful for "
                "headlines and useless for decisions.",
                *(facts[5:7] or [
                    "The nuance lives in the constraints: time, money, incentives and human behaviour. "
                    "Remove those from the picture and every explanation looks elegant.",
                ]),
            ]),
            section("The practical takeaway", [
                "Here is the short version you can use today:",
                f"Watch {topic} with three questions in mind — what is the incentive, what is the "
                "evidence, and what would have to be true for the popular story to be wrong?",
                "Do that consistently and you will make better calls than ninety percent of the "
                "conversation around you.",
            ]),
            section("Closing", [
                "If this breakdown helped, subscribe — it funds the research behind every video — and "
                "drop your questions in the comments. We read them all.",
            ]),
        ]
        full = ["# " + topic.title(), "\n\n".join(intro), *body_sections]
        content = "\n\n".join(full)
        # Rough word-count matching: repeat nothing; just report honestly.
        return content


class ScenePlanningAgent(Agent):
    name = "scene_planning"
    display_name = "Scene Planning Agent"
    description = "Breaks a script into timed scenes with narration and visual notes."
    stage = "script"

    def execute(self, task: AgentTask) -> AgentResult:
        script_id = task.inputs.get("script_id")
        text = str(task.inputs.get("text") or "").strip()
        project_id = task.project_id
        target_scenes = int(task.inputs.get("target_scenes") or 8)

        if script_id and self.session_factory is not None:
            with self.session_factory.create() as session:
                from videoforge.db.repositories.script_repo import ScriptRepository

                script = ScriptRepository(session).get(int(script_id))
                if script is None:
                    return AgentResult.failed(error=f"script {script_id} not found", agent_name=self.name)
                text = script.content
                project_id = script.project_id
        if not text:
            return AgentResult.failed(error="script text required (inputs.script_id or inputs.text)",
                                      agent_name=self.name)

        chunks = chunk_text_into_scenes(text, target_scenes)
        scenes: list[dict[str, Any]] = []
        if self.session_factory is not None:
            with self.session_factory.create() as session:
                from videoforge.db.models.script import Scene
                from videoforge.db.repositories.script_repo import SceneRepository, ScriptRepository

                repo = SceneRepository(session)
                script = ScriptRepository(session).get(int(script_id)) if script_id else None
                for idx, chunk in enumerate(chunks):
                    words = _word_count(chunk)
                    seconds = estimate_duration_seconds(words)
                    title = chunk.strip().split("\n", 1)[0][:80] or f"Scene {idx + 1}"
                    narration = chunk.strip()
                    scene = Scene(
                        script_id=int(script_id) if script_id else 0,
                        project_id=project_id,
                        index=idx,
                        title=title,
                        description=f"Scene {idx + 1} of {len(chunks)}",
                        narration=narration,
                        visual_notes=f"Cover visuals for: {title}",
                        duration_seconds=seconds,
                        status="planned",
                    )
                    session.add(scene)
                    session.flush()
                    scenes.append({"id": scene.id, "index": idx, "title": title,
                                   "narration": narration, "duration_seconds": seconds,
                                   "word_count": words})
                session.commit()
        else:
            for idx, chunk in enumerate(chunks):
                words = _word_count(chunk)
                scenes.append({"index": idx, "title": chunk.strip().split("\n", 1)[0][:80],
                               "narration": chunk.strip(),
                               "duration_seconds": estimate_duration_seconds(words),
                               "word_count": words})

        return AgentResult.ok(
            output={
                "scenes": scenes,
                "scene_count": len(scenes),
                "total_seconds": round(sum(s["duration_seconds"] for s in scenes), 1),
            },
            agent_name=self.name,
        )


class VoiceGenerationAgent(Agent):
    name = "voice_generation"
    display_name = "Voice Generation Agent"
    description = "Generates narration WAV files locally (Piper if installed; labelled fallback otherwise)."
    stage = "voice"

    def execute(self, task: AgentTask) -> AgentResult:
        text = str(task.inputs.get("text") or "").strip()
        script_id = task.inputs.get("script_id")
        voice = str(task.inputs.get("voice") or "piper:en_US-lessac-medium")
        chunks: list[tuple[str, int | None]] = []  # (text, scene_id|None)

        if not text and script_id and self.session_factory is not None:
            with self.session_factory.create() as session:
                from videoforge.db.repositories.script_repo import SceneRepository

                for scene in SceneRepository(session).list_by_script(int(script_id)):
                    if scene.narration.strip():
                        chunks.append((scene.narration.strip(), scene.id))
        if not chunks and text:
            chunks.append((text, None))
        if not chunks:
            return AgentResult.failed(
                error="text or narration scenes required (inputs.text / inputs.script_id)",
                agent_name=self.name,
            )

        out_dir = self._project_dir(task.project_id, "voiceovers")
        generated: list[dict[str, Any]] = []
        use_piper = self._piper_ready()

        for idx, (chunk, scene_id) in enumerate(chunks):
            out_path = out_dir / f"voice_{idx:03d}.wav"
            if use_piper:
                produced = self._piper_render(chunk, out_path, voice)
                engine = "piper"
            else:
                produced = self._fallback_render(chunk, out_path)
                engine = "fallback"
            duration = self._wav_duration(out_path) if produced else 0.0
            record_id = self._save_voiceover(task.project_id, script_id, scene_id, voice,
                                             out_path, chunk, engine, duration)
            generated.append({"scene_id": scene_id, "path": str(out_path) if produced else None,
                              "engine": engine, "duration_seconds": duration,
                              "voiceover_id": record_id, "words": _word_count(chunk)})

        succeeded = [g for g in generated if g["path"]]
        return AgentResult.ok(
            output={
                "voiceovers": generated,
                "generated": len(succeeded),
                "engine": "piper" if use_piper else "fallback",
                "total_seconds": round(sum(g["duration_seconds"] for g in succeeded), 1),
                "note": ("Piper not installed; generated clearly-labelled fallback synthesis. "
                         "Install Piper and a voice model for natural narration.")
                if not use_piper else "",
            },
            artifacts=[g["path"] for g in succeeded],
            agent_name=self.name,
        )

    # -- engines ---------------------------------------------------------------
    def _piper_ready(self) -> bool:
        from videoforge.skills.ffmpeg import resolve_binary

        if resolve_binary(self.config, "piper") is None:
            return False
        model_dir = self.config.piper_model_dir
        if not model_dir:
            return False
        return any(Path(model_dir).glob("*.onnx"))

    def _piper_render(self, text: str, out_path: Path, voice: str) -> bool:
        from videoforge.skills.ffmpeg import resolve_binary

        piper_bin = resolve_binary(self.config, "piper")
        model_dir = Path(self.config.piper_model_dir)  # type: ignore[arg-type]
        models = sorted(model_dir.glob("*.onnx"))
        model = models[0]
        # Piper reads the text on stdin; the executor has no stdin channel by
        # design, so Piper is invoked directly with a fixed argument list.
        import subprocess

        try:
            proc = subprocess.run(
                [piper_bin, "--model", str(model), "--output_file", str(out_path)],
                input=text, capture_output=True, text=True, timeout=180, check=False,
            )
            return proc.returncode == 0 and out_path.exists()
        except Exception as exc:
            self.logger.warning("piper rendering failed", error=str(exc))
            return False

    def _fallback_render(self, text: str, out_path: Path) -> bool:
        """Synthesize audible narration via deterministic formant-ish tones.

        Clearly labelled ``engine='fallback'`` in the database — it is not a
        human voice, but it is real, local, audible audio.
        """
        import math
        import struct

        sample_rate = 22050
        words = text.split()
        frames: list[bytes] = []
        vowels = "aeiouy"
        t = 0.0

        def tone(freq: float, seconds: float, amp: float = 0.25) -> bytes:
            n = int(sample_rate * seconds)
            buf = bytearray()
            for i in range(n):
                env = 0.5 * (1 - math.cos(2 * math.pi * i / n))  # smooth attack/release
                base = math.sin(2 * math.pi * freq * i / sample_rate)
                harm = 0.4 * math.sin(2 * math.pi * freq * 2 * i / sample_rate)
                harm += 0.2 * math.sin(2 * math.pi * freq * 3 * i / sample_rate)
                sample = int(32767 * amp * env * (base + harm) * 0.6)
                buf += struct.pack("<h", max(-32768, min(32767, sample)))
            return bytes(buf)

        silence = b"\x00\x00" * int(sample_rate * 0.06)
        for word in words:
            w = word.strip(".,;:!?\"'()").lower()
            if not w:
                continue
            # Frequency derived deterministically from the word's vowel profile.
            vowel_hits = [i for i, ch in enumerate(w) if ch in vowels]
            base_freq = 120 + (sum(ord(w[i]) for i in vowel_hits) % 80) if vowel_hits else 170.0
            syllables = max(1, sum(1 for i, ch in enumerate(w) if ch in vowels and
                                   (i == 0 or w[i - 1] not in vowels)))
            dur = min(0.9, 0.14 + 0.09 * syllables)
            frames.append(tone(base_freq, dur))
            frames.append(silence)
            t += dur + 0.06

        with wave.open(str(out_path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(sample_rate)
            wav.writeframes(b"".join(frames))
        return True

    # -- persistence -------------------------------------------------------------
    @staticmethod
    def _wav_duration(path: Path) -> float:
        try:
            with wave.open(str(path), "rb") as wav:
                return round(wav.getnframes() / float(wav.getframerate()), 2)
        except Exception:
            return 0.0

    def _save_voiceover(self, project_id: int, script_id, scene_id, voice: str,
                        out_path: Path, text: str, engine: str, duration: float) -> int | None:
        if self.session_factory is None:
            return None
        with self.session_factory.create() as session:
            from videoforge.db.repositories.media_repo import VoiceoverRepository

            row = VoiceoverRepository(session).add_voiceover(
                project_id=project_id,
                text=text[:5000],
                audio_path=str(out_path),
                voice=voice,
                engine=engine,
                script_id=int(script_id) if script_id else None,
                scene_id=scene_id,
                duration_seconds=duration,
            )
            session.commit()
            return row.id


class SubtitleAgent(Agent):
    name = "subtitle"
    display_name = "Subtitle Agent"
    description = "Generates SRT and WebVTT subtitle files from narration text with timed cues."
    stage = "subtitle"

    def execute(self, task: AgentTask) -> AgentResult:
        text = str(task.inputs.get("text") or "").strip()
        script_id = task.inputs.get("script_id")
        project_id = task.project_id

        if not text and script_id and self.session_factory is not None:
            with self.session_factory.create() as session:
                from videoforge.db.repositories.script_repo import ScriptRepository

                script = ScriptRepository(session).get(int(script_id))
                text = (script.content if script else "")
        if not text:
            return AgentResult.failed(error="inputs.text or inputs.script_id required",
                                      agent_name=self.name)

        cues = self._build_cues(text, float(task.inputs.get("total_seconds") or 0) or None)
        out_dir = self._project_dir(project_id, "subtitles")
        srt_path = out_dir / "subtitles.srt"
        vtt_path = out_dir / "subtitles.vtt"
        srt_path.write_text(self._render_srt(cues), encoding="utf-8")
        vtt_path.write_text(self._render_vtt(cues), encoding="utf-8")

        return AgentResult.ok(
            output={"srt_path": str(srt_path), "vtt_path": str(vtt_path),
                    "cue_count": len(cues),
                    "total_seconds": round(cues[-1][1], 1) if cues else 0.0},
            artifacts=[str(srt_path), str(vtt_path)],
            agent_name=self.name,
        )

    # -- cue building -----------------------------------------------------------
    @staticmethod
    def _split_sentences(text: str) -> list[str]:
        text = re.sub(r"^#+\s*", "", text, flags=re.MULTILINE)  # markdown headers
        parts = re.split(r"(?<=[.!?])\s+", text)
        return [p.strip() for p in parts if p.strip()]

    def _build_cues(self, text: str, total_seconds: float | None) -> list[tuple[float, float, str]]:
        words_total = _word_count(text)
        total = total_seconds or max(5.0, words_total / NARRATOR_WPM * 60.0)
        sentences = self._split_sentences(text)
        cues: list[tuple[float, float, str]] = []
        cursor = 0.0
        for sent in sentences:
            words = _word_count(sent)
            if words == 0:
                continue
            dur = total * words / max(1, words_total)
            # Wrap at ~42 chars per line, max two lines per cue.
            line = sent.strip()
            if len(line) > 84:
                mid = line.rfind(" ", 0, 84)
                if mid != -1:
                    line = line[:mid] + "\n" + line[mid:].strip()
            cues.append((cursor, cursor + dur, line))
            cursor += dur
        return cues

    @staticmethod
    def _ts(seconds: float, *, vtt: bool = False) -> str:
        seconds = max(0.0, seconds)
        ms = int(round((seconds - int(seconds)) * 1000))
        s = int(seconds) % 60
        m = (int(seconds) // 60) % 60
        h = int(seconds) // 3600
        sep = "." if vtt else ","
        return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"

    def _render_srt(self, cues: list[tuple[float, float, str]]) -> str:
        blocks = []
        for i, (start, end, text) in enumerate(cues, 1):
            blocks.append(f"{i}\n{self._ts(start)} --> {self._ts(end)}\n{text}")
        return "\n\n".join(blocks) + "\n"

    def _render_vtt(self, cues: list[tuple[float, float, str]]) -> str:
        blocks = ["WEBVTT\n"]
        for start, end, text in cues:
            blocks.append(f"{self._ts(start, vtt=True)} --> {self._ts(end, vtt=True)}\n{text}")
        return "\n\n".join(blocks) + "\n"
