"""The VietOCR model lookup: the installed app finds its models inside itself and never downloads."""
import os
import sys
import types
from pathlib import Path

import pytest

from app import ocr_engine

URL = "https://vocr.vn/data/vietocr/vgg_transformer.pth"


@pytest.fixture
def fake_vietocr(monkeypatch):
    """Stand-ins for the vietocr package (and torch behind it), recording what the engine asks of them."""
    seen = {"from_file": [], "from_name": 0, "predictor_cfg": None}

    class Cfg(dict):
        @classmethod
        def _base(cls):
            return cls(weights=URL, cnn={"pretrained": True}, predictor={"beamsearch": True})

        @classmethod
        def load_config_from_file(cls, path):
            seen["from_file"].append(Path(path))
            return cls._base()

        @classmethod
        def load_config_from_name(cls, name):
            seen["from_name"] += 1
            return cls._base()

        def save(self, path):
            Path(path).write_text("saved config")

    class Predictor:
        def __init__(self, cfg):
            seen["predictor_cfg"] = cfg

    modules = {
        "vietocr": types.ModuleType("vietocr"),
        "vietocr.tool": types.ModuleType("vietocr.tool"),
        "vietocr.tool.config": types.ModuleType("vietocr.tool.config"),
        "vietocr.tool.predictor": types.ModuleType("vietocr.tool.predictor"),
    }
    modules["vietocr.tool.config"].Cfg = Cfg
    modules["vietocr.tool.predictor"].Predictor = Predictor
    for name, mod in modules.items():
        monkeypatch.setitem(sys.modules, name, mod)

    downloads = []

    def fake_download(url, dest):
        downloads.append((url, Path(dest)))
        Path(dest).write_bytes(b"weights")

    monkeypatch.setattr(ocr_engine, "_download", fake_download)
    seen["downloads"] = downloads
    return seen


def populate(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "vgg_transformer.yml").write_text("config")
    (folder / "vgg_transformer.pth").write_bytes(b"weights")


def test_models_inside_the_app_are_used_without_any_download(tmp_path, monkeypatch, fake_vietocr):
    bundle = tmp_path / "resources" / "models"
    populate(bundle / "vietocr")
    monkeypatch.setenv("FASTDOCS_BUNDLED_MODELS", str(bundle))
    engine = ocr_engine.VietPaddleOCR(models_dir=tmp_path / "userdata" / "models")  # empty, like a fresh install
    _ = engine.rec
    assert fake_vietocr["downloads"] == [] and fake_vietocr["from_name"] == 0
    cfg = fake_vietocr["predictor_cfg"]
    assert Path(cfg["weights"]) == bundle / "vietocr" / "vgg_transformer.pth"
    assert cfg["cnn"]["pretrained"] is False and cfg["predictor"]["beamsearch"] is False


def test_the_persons_own_models_win_over_the_bundled_ones(tmp_path, monkeypatch, fake_vietocr):
    bundle, own = tmp_path / "bundle", tmp_path / "own"
    populate(bundle / "vietocr")
    populate(own)
    monkeypatch.setenv("FASTDOCS_BUNDLED_MODELS", str(bundle))
    _ = ocr_engine.VietPaddleOCR(models_dir=own).rec
    assert Path(fake_vietocr["predictor_cfg"]["weights"]) == own / "vgg_transformer.pth"
    assert fake_vietocr["from_file"][0] == own / "vgg_transformer.yml"


def test_without_any_local_copy_it_downloads_once_then_works_offline(tmp_path, monkeypatch, fake_vietocr):
    monkeypatch.delenv("FASTDOCS_BUNDLED_MODELS", raising=False)
    own = tmp_path / "does" / "not" / "exist" / "yet"  # the installer build hands over a folder that is not there yet
    _ = ocr_engine.VietPaddleOCR(models_dir=own).rec
    assert fake_vietocr["from_name"] == 1
    assert fake_vietocr["downloads"] == [(URL, own / "vgg_transformer.pth")]
    assert (own / "vgg_transformer.yml").exists()  # saved for next time

    _ = ocr_engine.VietPaddleOCR(models_dir=own).rec  # a second start
    assert fake_vietocr["from_name"] == 1 and len(fake_vietocr["downloads"]) == 1


def test_a_partial_bundle_falls_back_to_downloading_only_what_is_missing(tmp_path, monkeypatch, fake_vietocr):
    bundle = tmp_path / "bundle"
    (bundle / "vietocr").mkdir(parents=True)
    (bundle / "vietocr" / "vgg_transformer.yml").write_text("config")  # config but no weights
    monkeypatch.setenv("FASTDOCS_BUNDLED_MODELS", str(bundle))
    own = tmp_path / "own"
    own.mkdir()
    _ = ocr_engine.VietPaddleOCR(models_dir=own).rec
    assert fake_vietocr["from_name"] == 0  # the bundled config was used
    assert [d[1] for d in fake_vietocr["downloads"]] == [own / "vgg_transformer.pth"]


def test_download_creates_its_folder_and_an_interrupted_one_never_counts_as_finished(tmp_path, monkeypatch):
    class Response:
        def __init__(self, fail): self.fail = fail
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def raise_for_status(self): pass
        def iter_content(self, chunk_size):
            yield b"first part"
            if self.fail:
                raise ConnectionError("the connection dropped")
            yield b" and the rest"

    fake = types.ModuleType("requests")
    monkeypatch.setitem(sys.modules, "requests", fake)
    dest = tmp_path / "a" / "b" / "weights.pth"  # folders that do not exist yet

    fake.get = lambda url, **kw: Response(fail=True)
    with pytest.raises(ConnectionError):
        ocr_engine._download("https://example.invalid/weights.pth", dest)
    assert not dest.exists()  # the engine would otherwise load a truncated file and fail in a confusing way

    fake.get = lambda url, **kw: Response(fail=False)
    ocr_engine._download("https://example.invalid/weights.pth", dest)
    assert dest.read_bytes() == b"first part and the rest"
    assert not dest.with_suffix(".pth.part").exists()


# ---------- PaddleOCR and folder names on Windows ----------

on_windows = pytest.mark.skipif(os.name != "nt", reason="only Windows has this problem")


@pytest.fixture
def app_of_phuong(tmp_path):
    """The folders of an app installed for someone with a Vietnamese user name."""
    resources = tmp_path / "a rather long folder name" / "Người dùng Phương" / "resources"
    for part in ("backend", "models/paddlex"):
        (resources / part).mkdir(parents=True)
    return resources


def short(folder: Path) -> str:
    name = ocr_engine._short_name(str(folder))
    if not name.isascii():
        pytest.skip("this drive keeps no short names")
    return name


@on_windows
def test_a_vietnamese_user_name_is_left_out_of_the_model_path(app_of_phuong, monkeypatch):
    monkeypatch.chdir(app_of_phuong / "backend")
    assert ocr_engine.paddle_safe_path(str(app_of_phuong / "models" / "paddlex")) == "..\\models\\paddlex"
    assert ocr_engine.paddle_safe_path(str(app_of_phuong / "models" / "new")) == "..\\models\\new"  # nothing downloaded yet


@on_windows
def test_the_same_when_the_current_folder_is_written_another_way(app_of_phuong, monkeypatch):
    """As on GitHub's computers: C:\\Users\\RUNNER~1 for one folder, C:\\Users\\runneradmin for the other."""
    monkeypatch.chdir(short(app_of_phuong / "backend"))
    assert ocr_engine.paddle_safe_path(str(app_of_phuong / "models" / "paddlex")) == "..\\models\\paddlex"


@on_windows
def test_from_somewhere_else_windows_short_name_is_used(app_of_phuong, monkeypatch):
    models = app_of_phuong / "models" / "paddlex"
    expected = short(models)
    monkeypatch.chdir(os.environ["SYSTEMROOT"])
    assert ocr_engine.paddle_safe_path(str(models)) == expected
    monkeypatch.setattr(ocr_engine, "_short_name", lambda path: path)  # a drive without short names
    assert ocr_engine.paddle_safe_path(str(models)) == str(models)  # then there is nothing better


def test_model_paths_that_already_work_are_not_touched():
    assert ocr_engine.paddle_safe_path("C:\\Users\\An\\models") == "C:\\Users\\An\\models"
    if os.name != "nt":
        assert ocr_engine.paddle_safe_path("/Users/Phương/models") == "/Users/Phương/models"
