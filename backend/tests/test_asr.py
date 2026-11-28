import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.asr import AsrError, normalize_transcription, segments_to_lrc, transcribe_to_lrc
from backend.pipeline import parse_lrc_text


class FakeResponse:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self._body


class AsrTests(unittest.TestCase):
    def test_segments_convert_to_lrc(self):
        lrc = segments_to_lrc(
            [
                {"start": 1.254, "text": "  第一句 "},
                {"start": 62.0, "text": "第二句"},
            ]
        )
        self.assertEqual(lrc, "[00:01.25]第一句\n[01:02.00]第二句\n")
        parsed = parse_lrc_text(lrc, duration=90.0)
        self.assertEqual([line["text"] for line in parsed], ["第一句", "第二句"])
        self.assertEqual([line["start"] for line in parsed], [1.25, 62.0])

    def test_manual_lrc_still_uses_existing_parser(self):
        parsed = parse_lrc_text("[00:02.00]手动歌词\n[00:05.50]第二句\n", duration=12.0)
        self.assertEqual([line["text"] for line in parsed], ["手动歌词", "第二句"])

    def test_word_timestamps_are_grouped_when_segments_are_absent(self):
        payload = {
            "words": [
                {"word": "你好", "start": 0.1, "end": 0.6},
                {"word": "世界。", "start": 0.65, "end": 1.1},
                {"word": "下一句", "start": 2.2, "end": 2.8},
            ]
        }
        lines = normalize_transcription(payload)
        self.assertEqual([line["text"] for line in lines], ["你好世界。", "下一句"])
        self.assertEqual(segments_to_lrc(lines), "[00:00.10]你好世界。\n[00:02.20]下一句\n")

    def test_english_words_keep_spaces_when_grouped(self):
        lines = normalize_transcription(
            {
                "words": [
                    {"word": "hello", "start": 0.1, "end": 0.4},
                    {"word": "world.", "start": 0.45, "end": 0.9},
                ]
            }
        )
        self.assertEqual(lines[0]["text"], "hello world.")

    def test_missing_timestamps_is_an_error(self):
        with self.assertRaises(AsrError):
            normalize_transcription({"text": "only plain text"})

    def test_transcription_upload_uses_timestamped_verbose_json_and_converts_lrc(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio_path = Path(tmp) / "song.mp3"
            audio_path.write_bytes(b"ID3-fake-audio")
            captured = {}

            def fake_urlopen(request, timeout, context):
                captured["request"] = request
                captured["timeout"] = timeout
                captured["context"] = context
                return FakeResponse(
                    {
                        "language": "zh",
                        "segments": [
                            {"start": 0.5, "end": 2.4, "text": "第一句"},
                            {"start": 3.1, "end": 5.8, "text": "第二句"},
                        ],
                    }
                )

            with patch("backend.asr.urllib.request.urlopen", side_effect=fake_urlopen):
                lrc = transcribe_to_lrc(
                    audio_path,
                    api_key="unit-test-key",
                    base_url="https://asr.example/v1",
                    model="test-whisper",
                    timeout_sec=9,
                )

        self.assertEqual(lrc, "[00:00.50]第一句\n[00:03.10]第二句\n")
        request = captured["request"]
        self.assertEqual(request.full_url, "https://asr.example/v1/audio/transcriptions")
        self.assertEqual(request.get_header("Authorization"), "Bearer unit-test-key")
        self.assertIn(b'name="response_format"\r\n\r\nverbose_json', request.data)
        self.assertIn(b'name="timestamp_granularities[]"\r\n\r\nsegment', request.data)
        self.assertIn(b'name="model"\r\n\r\ntest-whisper', request.data)
        self.assertIn(b"ID3-fake-audio", request.data)
        self.assertEqual(captured["timeout"], 9)


if __name__ == "__main__":
    unittest.main()
