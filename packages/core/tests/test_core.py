from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from clipforge_core.analysis import run_rank, run_understand
from clipforge_core.captions.ass import build_ass
from clipforge_core.captions.cues import build_cues
from clipforge_core.captions.presets import get_preset
from clipforge_core.config import load_config
from clipforge_core.edl.build import build_edl
from clipforge_core.edl.edit import ClipEdit, EditError, FramingChoice, apply_edit
from clipforge_core.edl.schema import Edl, EdlWord, FramingKey, Segment, Viewport, edl_hash
from clipforge_core.edl.timeline import TimeMap, build_segments
from clipforge_core.framing.manual import effective_keys
from clipforge_core.framing.track import Face, FaceSample, build_framing, crop_size
from clipforge_core.llm.base import Usage, strict_json_schema
from clipforge_core.llm.pricing import UnknownPrice, llm_cost, stt_cost
from clipforge_core.llm.router import BudgetExceeded, CallRecord, ModelRouter
from clipforge_core.preview import build_preview
from clipforge_core.render.ffmpeg import build_render_command, framing_on_clip_timeline
from clipforge_core.selection import (
    CriteriaScores,
    RankOutput,
    RawCandidate,
    resolve_boundaries,
    resolve_candidates,
    virality_score,
)
from clipforge_core.signals import Signals
from clipforge_core.stt.providers import FakeSTT, parse_elevenlabs, parse_soniox
from clipforge_core.transcript.compress import render_lines, window_lines
from clipforge_core.transcript.lines import build_lines
from clipforge_core.transcript.models import Word

ROOT = Path(__file__).resolve().parents[3]
CONFIG = load_config(str(ROOT / "config"))


def words_from(spec: list[tuple[str, float, float]], speaker: str = "S1") -> list[Word]:
    return [Word(text=t, start=s, end=e, speaker=speaker) for t, s, e in spec]


def test_lines_break_on_punctuation_pause_and_speaker() -> None:
    words = [
        Word(text="Бұл", start=0.0, end=0.3, speaker="S1"),
        Word(text="бірінші", start=0.4, end=0.8, speaker="S1"),
        Word(text="сөйлем.", start=0.9, end=1.3, speaker="S1"),
        Word(text="Да.", start=1.4, end=1.6, speaker="S1"),  # too short to stand alone
        Word(text="Второе", start=1.7, end=2.0, speaker="S1"),
        Word(text="предложение", start=2.1, end=2.6, speaker="S1"),
        Word(text="после", start=4.5, end=4.8, speaker="S1"),  # long pause forces a break
        Word(text="паузы", start=4.9, end=5.2, speaker="S2"),  # speaker change
    ]
    lines = build_lines(words)
    assert [line.text for line in lines] == [
        "Бұл бірінші сөйлем.",
        "Да. Второе предложение",
        "после",
        "паузы",
    ]
    assert lines[1].first_word == 3 and lines[1].last_word == 5


def test_render_lines_marks_pauses_speakers_and_loud_parts() -> None:
    words = [
        *words_from([("Сәлем.", 0.0, 0.5), ("Қалайсың?", 0.6, 1.0)]),
        Word(text="Жақсы.", start=4.0, end=4.5, speaker="S2"),
    ]
    lines = build_lines(words, min_words=1)
    signals = Signals(energy_hop=0.5, energy_db=[-40, -40, -40, -40, -40, -40, -40, -40, -10, -10])
    text = render_lines(lines, signals)
    assert text.splitlines() == [
        "L0000 [00:00] S1: Сәлем.",
        "L0001 [00:00] Қалайсың?",
        "<pause 3.0s>",
        "L0002 [00:04] S2: <loud> Жақсы.",
    ]


def test_window_lines_overlap_and_cover_everything() -> None:
    words = FakeSTT(200).transcribe(Path("x"), CONFIG.models.tasks["transcribe"]).words
    lines = build_lines(words)
    windows = window_lines(lines, max_tokens=400, overlap_lines=2)
    assert len(windows) > 2
    assert windows[0][0].id == 0 and windows[-1][-1].id == lines[-1].id
    for a, b in itertools.pairwise(windows):
        assert b[0].id <= a[-1].id  # overlap


def test_boundaries_pad_into_silence_but_never_into_speech() -> None:
    words = words_from(
        [("a", 0.0, 1.0), ("b.", 1.05, 2.0), ("c", 3.0, 4.0), ("d.", 4.1, 5.0), ("e", 5.02, 6.0)]
    )
    lines = build_lines(words, min_words=1)
    bounds = resolve_boundaries(1, 1, lines, words)
    assert bounds is not None
    assert bounds.start == pytest.approx(3.0 - 0.15)  # 1 s gap before: full lead
    assert bounds.end == pytest.approx(5.0 + 0.01)  # 20 ms gap after: half of it


def test_resolve_candidates_filters_length_and_dedupes() -> None:
    words = FakeSTT(300).transcribe(Path("x"), CONFIG.models.tasks["transcribe"]).words
    lines = build_lines(words)
    raw = [
        RawCandidate(start_line=0, end_line=6, title="a", reason="", score=80),
        RawCandidate(start_line=1, end_line=6, title="dup", reason="", score=60),
        RawCandidate(start_line=10, end_line=10, title="short", reason="", score=99),
        RawCandidate(start_line=20, end_line=27, title="b", reason="", score=90),
    ]
    resolved = resolve_candidates(raw, lines, words, min_seconds=15, max_seconds=90)
    assert [c.raw.title for c in resolved] == ["b", "a"]


def test_virality_score_is_weighted_and_bounded() -> None:
    top = CriteriaScores(
        hook=10, standalone=10, emotion=10, payoff=10, pace=10, length_fit=10, loop=10, debate=10
    )
    low = CriteriaScores(hook=0, standalone=0, emotion=0, payoff=0, pace=0, length_fit=0, loop=0, debate=0)
    hooky = low.model_copy(update={"hook": 10})
    assert virality_score(top) == 100 and virality_score(low) == 0
    assert virality_score(hooky, CONFIG.platforms.weights) == 24


def _edl_words() -> list[EdlWord]:
    spec = [
        ("one", 10.0, 10.4),
        ("two", 10.5, 10.9),
        ("three", 11.0, 11.4),
        ("four", 13.0, 13.4),
        ("five", 13.5, 13.9),
    ]
    return [EdlWord(index=i, text=t, start=s, end=e) for i, (t, s, e) in enumerate(spec)]


def test_segments_shorten_long_pauses() -> None:
    segs = build_segments(_edl_words(), clip_start=9.9, clip_end=14.1)
    assert [(round(s.src_start, 2), round(s.src_end, 2)) for s in segs] == [(9.9, 11.55), (12.85, 14.1)]


def test_deleting_a_word_removes_it_from_the_timeline() -> None:
    words = _edl_words()
    words[1].deleted = True
    segs = build_segments(words, clip_start=9.9, clip_end=14.1)
    timemap = TimeMap(segs)
    assert timemap.to_clip(10.7) is None  # "two" is gone
    assert timemap.to_clip(10.2) == pytest.approx(0.3)
    # "three" now follows "one" directly
    assert timemap.to_clip(11.0) == pytest.approx(0.54 + 0.04)
    assert len(timemap.joins()) == 2


def test_cues_and_ass_follow_the_edited_timeline() -> None:
    words = _edl_words()
    words[1].deleted = True
    segs = build_segments(words, clip_start=9.9, clip_end=14.1)
    timemap = TimeMap(segs)
    preset = get_preset("bold-pop")
    cues = build_cues(words, timemap, preset)
    flat = [w.text for cue in cues for w in cue.words]
    assert flat == ["ONE", "THREE", "FOUR", "FIVE"]
    assert all(c.start < c.end for c in cues)
    edl = build_edl(
        video_id="v",
        src_width=1920,
        src_height=1080,
        src_duration=100,
        first_word=0,
        last_word=4,
        words=[Word(text=w.text, start=w.start, end=w.end) for w in words],
        clip_start=9.9,
        clip_end=14.1,
        framing_keys=[],
        hook_text="Қазақша хук {x}",
        cta_text="",
    )
    ass = build_ass(cues, edl.overlays, preset, width=1080, height=1920, clip_duration=timemap.duration)
    assert "PlayResX: 1080" in ass and "Style: Caption,Inter" in ass
    assert ass.count("Dialogue: 1,") == 4
    assert "Қазақша хук (x)" in ass  # braces cannot inject ASS override tags
    assert "{\\c&H004AE1FF}ONE{\\c&H00FFFFFF}" in ass


def test_framing_follows_one_face_and_snaps_on_cuts() -> None:
    samples: list[FaceSample] = []
    for i in range(40):  # 10 s at 4 fps; cut at 5 s; face left then right
        t = i * 0.25
        cx = 0.3 + (0.002 if i % 2 else -0.002) if t < 5 else 0.7
        samples.append(FaceSample(t=t, faces=(Face(cx=cx, cy=0.4, w=0.15, h=0.25),)))
    keys = build_framing(samples, [5.0], start=0, end=10, src_w=1920, src_h=1080, out_w=1080, out_h=1920)
    cw, ch = crop_size(1920, 1080, 1080, 1920)
    assert ch == 1.0 and cw == pytest.approx(0.31640625)
    assert [k.t for k in keys] == [0, 5.0] and all(k.cut and k.mode == "single" for k in keys)
    assert keys[0].viewport is not None and keys[1].viewport is not None
    assert keys[0].viewport.x + cw / 2 == pytest.approx(0.3, abs=0.01)  # jitter is ignored
    assert keys[1].viewport.x + cw / 2 == pytest.approx(0.7, abs=0.01)


def test_framing_treats_a_large_jump_as_a_cut() -> None:
    samples = [
        FaceSample(t=i * 0.25, faces=(Face(cx=0.3 if i < 20 else 0.72, cy=0.4, w=0.15, h=0.25),))
        for i in range(40)
    ]
    keys = build_framing(samples, [], start=0, end=10, src_w=1920, src_h=1080, out_w=1080, out_h=1920)
    assert [(k.t, k.cut) for k in keys] == [(0, True), (5.0, True)]  # no slow pan between the two


def test_framing_falls_back_to_contain_without_faces_and_clamps_to_frame() -> None:
    empty = [FaceSample(t=i * 0.25) for i in range(20)]
    keys = build_framing(empty, [], start=0, end=5, src_w=1920, src_h=1080, out_w=1080, out_h=1920)
    assert [k.mode for k in keys] == ["contain"]
    edge = [FaceSample(t=i * 0.25, faces=(Face(cx=0.02, cy=0.5, w=0.1, h=0.2),)) for i in range(20)]
    keys = build_framing(edge, [], start=0, end=5, src_w=1920, src_h=1080, out_w=1080, out_h=1920)
    assert keys[0].viewport is not None and keys[0].viewport.x == 0.0


def test_render_command_structure() -> None:
    vp = Viewport(x=0.1, y=0.0, w=0.31640625, h=1.0)
    edl = build_edl(
        video_id="v",
        src_width=1920,
        src_height=1080,
        src_duration=100,
        first_word=0,
        last_word=4,
        words=[Word(text=w.text, start=w.start, end=w.end) for w in _edl_words()],
        clip_start=9.9,
        clip_end=14.1,
        hook_text="Hook",
        cta_text="",
        framing_keys=[
            FramingKey(t=9.9, mode="single", viewport=vp, cut=True),
            FramingKey(t=11.0, mode="single", viewport=vp.model_copy(update={"x": 0.2})),
            FramingKey(t=12.0, mode="contain", cut=True),
        ],
    )
    cmd = build_render_command(
        edl, source=Path("/in/src.mp4"), ass_file=Path("/t/c.ass"), output=Path("/o.mp4")
    )
    assert cmd.count("-i") == 2 and cmd[cmd.index("-ss") + 1] == "9.850"
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert "concat=n=2:v=1:a=1" in graph
    assert "crop=w=608:h=1080" in graph and "boxblur" in graph and "overlay=0:0:enable=" in graph
    assert "ass='/t/c.ass'" in graph and "loudnorm=I=-14.0" in graph
    keys = framing_on_clip_timeline(edl, TimeMap(edl.segments))
    # second segment starts inside the "contain" shot and is re-emitted as a cut
    assert keys[-1].mode == "contain" and keys[-1].cut and keys[-1].t == pytest.approx(1.65)
    with pytest.raises(ValueError):
        build_render_command(
            edl.model_copy(update={"segments": []}), source=Path("a"), ass_file=None, output=Path("b")
        )
    assert TimeMap([Segment(src_start=0, src_end=1)]).duration == 1


def test_strict_schema_is_closed_and_ref_free() -> None:
    schema = strict_json_schema(RankOutput)
    text = str(schema)
    assert "$ref" not in text and "title" not in schema
    clip = schema["properties"]["clips"]["items"]
    assert clip["additionalProperties"] is False
    assert set(clip["required"]) == set(clip["properties"])
    assert clip["properties"]["scores"]["properties"]["hook"] == {"type": "integer"}


def test_pricing_tiers_cache_and_unknown_models() -> None:
    p = CONFIG.pricing
    assert llm_cost(p, "claude-haiku-5-5", Usage(input_tokens=50_000, output_tokens=1_000)) == pytest.approx(
        0.0055
    )
    assert llm_cost(p, "claude-haiku-5-5", Usage(input_tokens=150_000, output_tokens=1_000)) == pytest.approx(
        0.0775
    )
    cached = Usage(input_tokens=1_000, output_tokens=0, cache_read_tokens=100_000)
    assert llm_cost(p, "claude-opus-5-5", cached) == pytest.approx(0.004 + 0.02)
    assert stt_cost(p, "scribe_v3", 5400) == pytest.approx(0.30)
    with pytest.raises(UnknownPrice):
        llm_cost(p, "no-such-model", Usage())


def test_stt_parsers_normalise_provider_payloads() -> None:
    el = parse_elevenlabs(
        {
            "language_code": "kk",
            "words": [
                {"text": "Сәлем", "start": 0.1, "end": 0.5, "type": "word", "speaker_id": "speaker_0"},
                {"text": " ", "start": 0.5, "end": 0.6, "type": "spacing"},
                {"text": "(күлкі)", "start": 0.6, "end": 0.9, "type": "audio_event"},
                {"text": "привет", "start": 1.0, "end": 1.4, "type": "word", "speaker_id": "speaker_1"},
                {"text": "x", "start": None, "end": None, "type": "word"},
            ],
        },
        "scribe_v3",
    )
    assert [(w.text, w.speaker) for w in el.words] == [("Сәлем", "speaker_0"), ("привет", "speaker_1")]
    assert el.language == "kk" and el.duration == 1.4
    so = parse_soniox(
        {
            "tokens": [
                {"text": "Gu", "start_ms": 0, "end_ms": 100, "speaker": "1", "language": "de"},
                {"text": "ten", "start_ms": 100, "end_ms": 200, "speaker": "1", "language": "de"},
                {"text": " Morgen", "start_ms": 300, "end_ms": 600, "speaker": "1", "language": "de"},
                {"text": "!", "start_ms": 600, "end_ms": 610, "speaker": "1", "language": "de"},
            ]
        },
        "stt-async-v6",
    )
    assert [(w.text, w.start, w.end, w.speaker) for w in so.words] == [
        ("Guten", 0.0, 0.2, "S1"),
        ("Morgen!", 0.3, 0.61, "S1"),
    ]


def _fake_config() -> object:
    cfg = CONFIG.model_copy(deep=True)
    for task in ("understand", "rank"):
        cfg.models.tasks[task].provider = "fake"
        cfg.models.tasks[task].model = "fake-llm"
    cfg.models.fallbacks = {}
    return cfg


def test_two_pass_analysis_end_to_end_with_fake_provider() -> None:
    cfg = _fake_config()
    assert isinstance(cfg, type(CONFIG))
    records: list[CallRecord] = []
    router = ModelRouter(cfg, record=records.append, check_budget=lambda _: None)
    words = FakeSTT(600).transcribe(Path("x"), cfg.models.tasks["transcribe"]).words
    lines = build_lines(words)
    episode = run_understand(router, cfg, ROOT / "prompts", lines, words, Signals())
    assert len(episode.candidates) >= 5
    policy = cfg.platforms.clip
    assert all(policy.min_seconds <= c.bounds.duration <= policy.max_seconds for c in episode.candidates)
    shortlist = [(f"c{i}", c) for i, c in enumerate(episode.candidates[:5])]
    ranked = run_rank(
        router, cfg, ROOT / "prompts", lines, Signals(), shortlist, language="kk", summary=episode.summary
    )
    assert set(ranked) == {cid for cid, _ in shortlist}
    assert [r.task for r in records] == ["understand", "rank"] and all(r.ok for r in records)


def test_router_enforces_budget_before_calling() -> None:
    cfg = _fake_config()
    assert isinstance(cfg, type(CONFIG))

    def deny(_: float) -> None:
        raise BudgetExceeded("video budget exhausted")

    records: list[CallRecord] = []
    router = ModelRouter(cfg, record=records.append, check_budget=deny)
    words = FakeSTT(120).transcribe(Path("x"), cfg.models.tasks["transcribe"]).words
    with pytest.raises(BudgetExceeded):
        run_understand(router, cfg, ROOT / "prompts", build_lines(words), words, None)
    assert records == []


# --- editing ---------------------------------------------------------------------------


def _editable_edl() -> Edl:
    words = [Word(text=f"w{i}", start=i * 0.5, end=i * 0.5 + 0.4) for i in range(120)]
    return build_edl(
        video_id="v",
        src_width=1920,
        src_height=1080,
        src_duration=60.0,
        words=words,
        first_word=40,
        last_word=79,
        clip_start=19.9,
        clip_end=40.0,
        framing_keys=[
            FramingKey(t=5.0, mode="single", viewport=Viewport(x=0.1, y=0, w=0.316, h=1), cut=True)
        ],
        hook_text="Hook",
        cta_text="CTA",
        context_seconds=10.0,
    )


def _edit(edl: Edl, **changes: object) -> ClipEdit:
    base = ClipEdit(
        deleted=[w.index for w in edl.words if w.deleted],
        hook_text="Hook",
        cta_text="CTA",
    )
    return base.model_copy(update=changes)


def test_context_words_are_stored_as_deleted() -> None:
    edl = _editable_edl()
    live = [w.index for w in edl.words if not w.deleted]
    assert (live[0], live[-1]) == (40, 79)
    assert edl.words[0].index == 20 and edl.words[-1].index == 99  # ten seconds each side


def test_edit_can_extend_trim_and_cut() -> None:
    edl = _editable_edl()
    before = TimeMap(edl.segments).duration
    deleted = {w.index for w in edl.words if w.deleted}

    extended = apply_edit(edl, _edit(edl, deleted=sorted(deleted - {38, 39})))
    assert extended.segments[0].src_start < edl.segments[0].src_start
    assert TimeMap(extended.segments).duration > before

    cut = apply_edit(edl, _edit(edl, deleted=sorted(deleted | {50, 51, 52})))
    assert len(cut.segments) == len(edl.segments) + 1
    assert TimeMap(cut.segments).duration < before
    assert edl.words[30].deleted == (edl.words[30].index in deleted)  # the input is untouched

    with pytest.raises(EditError):
        apply_edit(edl, _edit(edl, deleted=[w.index for w in edl.words]))


def test_edit_text_overlays_and_manual_framing() -> None:
    edl = _editable_edl()
    edited = apply_edit(
        edl,
        _edit(
            edl,
            texts={40: "  Сәлем\n"},
            hook_text="",
            caption_preset="clean",
            framing=FramingChoice(mode="single", x=0.95),
        ),
    )
    assert next(w.text for w in edited.words if w.index == 40) == "Сәлем"
    assert [o.kind for o in edited.overlays] == ["cta"]
    assert edited.framing.keys == edl.framing.keys  # analysis survives the override
    (key,) = effective_keys(edited)
    assert key.viewport is not None and key.viewport.x + key.viewport.w == pytest.approx(1.0, abs=1e-3)
    assert effective_keys(apply_edit(edited, _edit(edl))) == edl.framing.keys  # back to auto
    assert edl_hash(apply_edit(edl, _edit(edl))) == edl_hash(edl)  # a no-op edit is not a new revision

    preview = build_preview(edited)
    assert preview.cues and preview.cues[0].words[0].text == "Сәлем"  # "clean" keeps the case
    assert preview.overlays[0].end == pytest.approx(preview.duration)
    command = build_render_command(edited, source=Path("s.mp4"), ass_file=None, output=Path("o.mp4"))
    assert "crop=" in " ".join(command)
