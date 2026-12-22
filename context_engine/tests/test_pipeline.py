import json
import numpy as np
import pytest
from context_engine.config import MODELS, SEQ, SR, WIN
from context_engine.perception import PROSODY
from context_engine.pipeline import Net, Stream, memory, perceive


@pytest.fixture(scope="module")
def stream():
    return Stream()


def tone(f, sec=1.0, amp=.2):
    t = np.arange(int(sec * SR)) / SR
    return sum(amp / k * np.sin(2 * np.pi * f * k * t) for k in (1, 2, 3)).astype("f")


@pytest.mark.parametrize("f", [110, 180, 260, 400])
def test_pitch_is_measured(stream, f):
    p = dict(zip(PROSODY, stream.p(tone(f)[:WIN])[15]))
    # A steady tone has no quiet floor, so gate it on and off like syllables.
    y = tone(f)[:WIN] * (np.sin(2 * np.pi * 4 * np.arange(WIN) / SR) > 0)
    p = dict(zip(PROSODY, stream.p(y)[15]))
    assert abs(100 * 2 ** p["log_f0"] - f) < f * .06


def test_louder_is_louder(stream):
    r = [stream.p(tone(200, amp=a)[:WIN])[15][0] for a in (.02, .2)]
    assert (r[1] - r[0]) * 20 == pytest.approx(20, abs=1.5)


def test_digital_silence_is_finite(stream):
    for v in stream.p(np.zeros(WIN, "f")).values():
        assert np.isfinite(v).all()


def test_memory_pads_the_past():
    m = memory(np.ones((3, 2)))
    assert m.shape == (SEQ, 2) and m[:SEQ - 3].sum() == 0 and m[-3:].sum() == 6


def test_silence_is_not_an_emergency(stream):
    y = np.random.default_rng(0).normal(0, 3e-4, SR * 6).astype("f")
    assert all(u < 3 for _, u, _, _ in stream.run(y))


def test_outputs_are_probabilities(stream):
    for _, _, s, u in stream.run(tone(300, 3)):
        assert s.sum() == pytest.approx(1, abs=.01) and u.sum() == pytest.approx(1, abs=.01)


def test_app_and_training_agree():
    meta = json.loads((MODELS / "bundle.json").read_text(encoding="utf8"))
    assert len(meta["audioset"]) == 521 and len(meta["situations"]) == 8 and len(meta["urgency"]) == 4
    app = MODELS.parents[1] / "deaf_sound_alert_app" / "assets" / "models"
    for f in list(MODELS.glob("*.tflite")) + [MODELS / "bundle.json"]:
        assert (app / f.name).read_bytes() == f.read_bytes(), f.name


def test_server():
    from fastapi.testclient import TestClient
    from server.main import app
    c = TestClient(app)
    assert c.get("/health").json()["ensemble"] >= 1
    r = c.post("/analyse", content=(tone(300, 5) * 32767).astype("<i2").tobytes()).json()
    assert len(r["situation"]) == 8 and sum(r["urgency"]) == pytest.approx(1, abs=.01)
    assert c.post("/analyse", content=b"123").status_code == 422
