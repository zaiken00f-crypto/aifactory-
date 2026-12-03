"""Speech-to-text adapters. Each returns the provider-independent ``Transcript``.

Request and response shapes were checked against the providers' API references on
2026-12-03. Whisper-based services are deliberately absent: independent measurements put
Whisper large-v3 near 40% WER on Kazakh, which is unusable for word-level editing.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Protocol

import httpx

from clipforge_core.config import TaskModel
from clipforge_core.transcript.models import Transcript, Word


class STTError(RuntimeError):
    pass


class STTProvider(Protocol):
    name: str

    def transcribe(self, audio: Path, cfg: TaskModel) -> Transcript: ...


def _finish(words: list[Word], provider: str, model: str, language: str | None) -> Transcript:
    duration = words[-1].end if words else 0.0
    return Transcript(language=language, duration=duration, provider=provider, model=model, words=words)


class ElevenLabsSTT:
    """ElevenLabs Scribe (batch): POST /v1/speech-to-text, multipart."""

    name = "elevenlabs"
    url = "https://api.elevenlabs.io/v1/speech-to-text"

    def __init__(self, api_key: str, *, timeout: float = 3600.0) -> None:
        self._api_key = api_key
        self._timeout = timeout

    def transcribe(self, audio: Path, cfg: TaskModel) -> Transcript:
        data: list[tuple[str, str]] = [
            ("model_id", cfg.model),
            ("timestamps_granularity", "word"),
            ("diarize", "true" if cfg.diarize else "false"),
            ("tag_audio_events", "false"),
        ]
        if cfg.language:
            data.append(("language_code", cfg.language))
        # The list encoding of this field is not spelled out in the API reference;
        # repeated form fields is the conventional multipart form for arrays.
        data += [("secondary_language_codes", code) for code in cfg.secondary_languages]
        with audio.open("rb") as fh:
            response = httpx.post(
                self.url,
                headers={"xi-api-key": self._api_key},
                data=data,  # type: ignore[arg-type]
                files={"file": (audio.name, fh, "application/octet-stream")},
                timeout=self._timeout,
            )
        if response.status_code >= 400:
            raise STTError(f"ElevenLabs STT {response.status_code}: {response.text[:400]}")
        return parse_elevenlabs(response.json(), cfg.model)


def parse_elevenlabs(payload: dict[str, Any], model: str) -> Transcript:
    words: list[Word] = []
    for item in payload.get("words", []):
        if item.get("type") != "word":
            continue
        start, end = item.get("start"), item.get("end")
        text = (item.get("text") or "").strip()
        if start is None or end is None or not text:
            continue
        words.append(Word(text=text, start=float(start), end=float(end), speaker=item.get("speaker_id")))
    return _finish(words, "elevenlabs", model, payload.get("language_code"))


class SonioxSTT:
    """Soniox async transcription: upload -> create -> poll -> fetch tokens -> clean up."""

    name = "soniox"
    base = "https://api.soniox.com"

    def __init__(self, api_key: str, *, poll_seconds: float = 5.0, max_wait: float = 3600.0) -> None:
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._poll = poll_seconds
        self._max_wait = max_wait

    def transcribe(self, audio: Path, cfg: TaskModel) -> Transcript:
        with httpx.Client(base_url=self.base, headers=self._headers, timeout=600.0) as client:
            with audio.open("rb") as fh:
                uploaded = self._ok(client.post("/v1/files", files={"file": (audio.name, fh)}))
            file_id = uploaded["id"]
            hints = [code for code in [cfg.language, *cfg.secondary_languages] if code]
            job = self._ok(
                client.post(
                    "/v1/transcriptions",
                    json={
                        "model": cfg.model,
                        "file_id": file_id,
                        "language_hints": hints,
                        "enable_language_identification": True,
                        "enable_speaker_diarization": cfg.diarize,
                    },
                )
            )
            job_id = job["id"]
            try:
                deadline = time.monotonic() + self._max_wait
                while True:
                    status = self._ok(client.get(f"/v1/transcriptions/{job_id}"))
                    if status["status"] == "completed":
                        break
                    if status["status"] == "error":
                        raise STTError(f"Soniox job failed: {status.get('error_message')}")
                    if time.monotonic() > deadline:
                        raise STTError("Soniox job timed out")
                    time.sleep(self._poll)
                transcript = self._ok(client.get(f"/v1/transcriptions/{job_id}/transcript"))
            finally:
                client.delete(f"/v1/transcriptions/{job_id}")
                client.delete(f"/v1/files/{file_id}")
        return parse_soniox(transcript, cfg.model)

    @staticmethod
    def _ok(response: httpx.Response) -> dict[str, Any]:
        if response.status_code >= 400:
            raise STTError(f"Soniox {response.status_code}: {response.text[:400]}")
        data: dict[str, Any] = response.json()
        return data


def parse_soniox(payload: dict[str, Any], model: str) -> Transcript:
    """Join sub-word tokens into words: a leading space starts a new word."""
    words: list[Word] = []
    languages: dict[str, int] = {}
    for token in payload.get("tokens", []):
        text: str = token.get("text", "")
        if not text.strip():
            continue
        start = token.get("start_ms", 0) / 1000
        end = token.get("end_ms", 0) / 1000
        speaker = token.get("speaker")
        if lang := token.get("language"):
            languages[lang] = languages.get(lang, 0) + 1
        if words and not text.startswith(" "):
            last = words[-1]
            words[-1] = Word(text=last.text + text, start=last.start, end=end, speaker=last.speaker)
        else:
            words.append(
                Word(
                    text=text.strip(),
                    start=start,
                    end=end,
                    speaker=f"S{speaker}" if speaker is not None else None,
                )
            )
    language = max(languages, key=lambda k: languages[k]) if languages else None
    return _finish(words, "soniox", model, language)


class FakeSTT:
    """Offline fixture: evenly spaced words, alternating two speakers every ~25 seconds."""

    name = "fake"

    def __init__(self, duration: float = 120.0) -> None:
        self._duration = duration

    def transcribe(self, audio: Path, cfg: TaskModel) -> Transcript:
        vocab = [
            "бұл",
            "біздің",
            "сынақ",
            "сөйлесуіміз",
            "және",
            "мы",
            "проверяем",
            "как",
            "работает",
            "нарезка",
            "клипов",
            "сегодня",
            "поговорим",
            "о",
            "том",
            "почему",
            "это",
            "важно",
        ]
        words: list[Word] = []
        t, i = 0.4, 0
        while t < self._duration - 1.0:
            text = vocab[i % len(vocab)]
            sentence_end = i % 9 == 8
            words.append(
                Word(
                    text=text + ("." if sentence_end else ""),
                    start=round(t, 3),
                    end=round(t + 0.32, 3),
                    speaker="S1" if int(t // 25) % 2 == 0 else "S2",
                )
            )
            t += 0.42 + (0.9 if sentence_end else 0.0)
            i += 1
        return _finish(words, "fake", cfg.model, cfg.language)


def make_stt(name: str, *, env: dict[str, str]) -> STTProvider:
    if name == "elevenlabs":
        key = env.get("ELEVENLABS_API_KEY", "")
        if not key:
            raise STTError("ELEVENLABS_API_KEY is not set")
        return ElevenLabsSTT(key)
    if name == "soniox":
        key = env.get("SONIOX_API_KEY", "")
        if not key:
            raise STTError("SONIOX_API_KEY is not set")
        return SonioxSTT(key)
    if name == "fake":
        return FakeSTT(float(env.get("CLIPFORGE_FAKE_STT_SECONDS", "120")))
    raise STTError(f"unknown STT provider '{name}'")
