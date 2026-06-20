import json

from app.services.content_service import ContentService


def make_service() -> ContentService:
    return ContentService(session=None)  # type: ignore[arg-type]


def test_h5p_library_inventory_detects_missing_dependencies():
    service = make_service()
    h5p_json = {
        "mainLibrary": "H5P.TrueFalse",
        "preloadedDependencies": [
            {"machineName": "H5P.TrueFalse", "majorVersion": "1", "minorVersion": "8"},
            {"machineName": "H5P.Image", "majorVersion": "1", "minorVersion": "1"},
        ],
    }

    available, missing = service._get_h5p_library_inventory(
        [
            "h5p.json",
            "content/content.json",
            "H5P.TrueFalse-1.8/library.json",
        ],
        h5p_json,
    )

    assert available == ["H5P.TrueFalse-1.8"]
    assert missing == ["H5P.Image"]


def test_h5p_fallback_wrapper_includes_audio_recorder_controls_and_notice():
    service = make_service()

    html = service._generate_h5p_fallback_wrapper(
        title="Audio Recorder",
        main_library="H5P.AudioRecorder",
        has_content_json=True,
        preloaded_dependencies=[{"machineName": "H5P.AudioRecorder", "majorVersion": "1", "minorVersion": "0"}],
        missing_libraries=["H5P.AudioRecorder"],
    )

    assert "H5P.AudioRecorder" in html
    assert "renderAudioRecorder" in html
    assert "MediaRecorder" in html
    assert "режим совместимости" in html
    assert "audio-recorder-actions" in html


def test_collect_h5p_runtime_assets_resolves_official_dependencies(tmp_path):
    service = make_service()
    extract_dir = tmp_path / "3"
    (extract_dir / "content").mkdir(parents=True)

    content_json = {
        "media": {
            "type": {
                "library": "H5P.Image 1.1",
                "params": {
                    "file": {
                        "path": "images/file.jpg",
                        "mime": "image/jpeg",
                    }
                },
            }
        },
        "correct": "true",
        "question": "<p>Oslo is the capital of Norway.</p>",
    }
    (extract_dir / "content" / "content.json").write_text(json.dumps(content_json), encoding="utf-8")

    styles, scripts, missing, main_library_id = service._collect_h5p_runtime_assets(
        3,
        extract_dir,
        {
            "mainLibrary": "H5P.TrueFalse",
            "preloadedDependencies": [
                {"machineName": "H5P.TrueFalse", "majorVersion": "1", "minorVersion": "8"},
            ],
        },
        content_json,
    )

    assert missing == []
    assert main_library_id == "H5P.TrueFalse-1.8"
    assert any("H5P.TrueFalse-1.8" in path for path in styles)
    assert any("H5P.TrueFalse-1.8" in path for path in scripts)
    assert any("H5P.Image-1.1" in path for path in styles)
    assert any("H5P.Question-1.5" in path for path in scripts)
