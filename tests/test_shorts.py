import math
import struct
import time
import wave

import imageio_ffmpeg
import pytest
from fastapi.testclient import TestClient

from shorts.captions import MAX_WORDS, build_captions, split_words
from shorts.render import FPS, HEIGHT, THEMES, WIDTH, FramePainter, RenderError, render_video
from shorts.web import app


@pytest.fixture
def client():
    with TestClient(app) as client:
        yield client


def wait_for(client, job_id):
    for _ in range(300):
        job = client.get(f"/videos/{job_id}").json()
        if job["status"] != "working":
            return job
        time.sleep(0.1)
    raise AssertionError("The video was not made in time")


def video_info(path):
    reader = imageio_ffmpeg.read_frames(str(path))
    info = next(reader)
    reader.close()
    return info


def make_wav(path, seconds=1):
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(8000)
        for i in range(8000 * seconds):
            file.writeframes(struct.pack("<h", int(8000 * math.sin(i / 3))))


def test_all_words_are_kept_in_order():
    text = "Перше речення. Друге речення, трохи довше за перше, щоб його довелося поділити!"
    captions = build_captions(text)
    assert " ".join(w.text for c in captions for w in c.words) == text
    assert all(len(c.words) <= MAX_WORDS for c in captions)


def test_words_follow_each_other_without_gaps():
    words = [w for c in build_captions("Один два три. Чотири п'ять шість сім") for w in c.words]
    assert words[0].start == 0
    assert all(a.end == b.start for a, b in zip(words, words[1:], strict=False))


def test_new_sentence_starts_new_caption():
    assert len(build_captions("Так. Ні.")) == 2


def test_emoji_and_separate_dash():
    assert split_words("Кіт 🐱 — це ❤️ друг") == ["Кіт —", "це", "друг"]
    assert split_words("🐱 — !") == []


@pytest.mark.parametrize("theme", THEMES.values(), ids=THEMES)
def test_frame_has_video_size(theme):
    painter = FramePainter(build_captions("Слово " + "дуже" * 40), theme)
    assert painter.paint(0).size == painter.paint(painter.duration).size == (WIDTH, HEIGHT)


def test_video_has_right_size_and_length(tmp_path):
    output = tmp_path / "video.mp4"
    progress = []
    render_video("Привіт, світ!", THEMES["ocean"], output, on_progress=progress.append)
    info = video_info(output)
    assert info["size"] == (WIDTH, HEIGHT)
    assert info["fps"] == FPS
    expected = build_captions("Привіт, світ!")[-1].end + 0.7
    assert info["duration"] == pytest.approx(expected, abs=0.1)
    assert progress[-1] == 1


def test_short_audio_does_not_cut_video(tmp_path):
    make_wav(tmp_path / "sound.wav")
    output = tmp_path / "video.mp4"
    text = "Це відео довше за одну секунду звуку"
    render_video(text, THEMES["night"], output, audio=tmp_path / "sound.wav")
    info = video_info(output)
    assert info["audio_codec"] == "aac"
    assert info["duration"] > 2


def test_broken_audio_is_reported(tmp_path):
    (tmp_path / "sound.mp3").write_bytes(b"not a sound")
    with pytest.raises(RenderError, match="звуковий файл"):
        render_video("Привіт", THEMES["night"], tmp_path / "v.mp4", audio=tmp_path / "sound.mp3")


def test_page_opens(client):
    assert "Відео з тексту" in client.get("/").text
    assert client.get("/themes").json().keys() == THEMES.keys()


def test_video_through_web(client):
    job_id = client.post("/videos", data={"text": "Привіт", "theme": "forest"}).json()["id"]
    assert wait_for(client, job_id) == {"status": "ready", "progress": 100, "error": ""}
    response = client.get(f"/videos/{job_id}/file")
    assert response.headers["content-type"] == "video/mp4"
    assert response.content[4:8] == b"ftyp"


@pytest.mark.parametrize(
    "data", [{"text": "🐱"}, {"text": "а" * 601}, {"text": "Привіт", "theme": "unknown"}]
)
def test_wrong_input_is_rejected(client, data):
    assert client.post("/videos", data=data).status_code == 400


def test_only_audio_files_are_accepted(client):
    files = {"audio": ("notes.txt", b"text")}
    assert client.post("/videos", data={"text": "Привіт"}, files=files).status_code == 400


def test_unknown_video(client):
    assert client.get("/videos/none").status_code == 404
    assert client.get("/videos/none/file").status_code == 404
