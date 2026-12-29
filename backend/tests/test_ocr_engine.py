"""The VietOCR model lookup: the installed app finds its models inside itself and never downloads."""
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

def test_a_vietnamese_user_name_is_left_out_of_the_model_path():
    import ntpath

    resources = "C:\\Users\\Phương Ảnh\\AppData\\Local\\Programs\\WiWiPhotography\\resources"
    safe = ocr_engine.paddle_safe_path(
        resources + "\\models\\paddlex", cwd=resources + "\\backend", paths=ntpath, windows=True
    )
    assert safe == "..\\models\\paddlex" and safe.isascii()


def test_model_paths_that_already_work_are_not_touched():
    import ntpath

    plain = "C:\\Users\\An\\AppData\\models"
    accented = "D:\\Ảnh\\models"
    assert ocr_engine.paddle_safe_path(plain, cwd="C:\\x", paths=ntpath, windows=True) == plain
    assert ocr_engine.paddle_safe_path(accented, cwd="C:\\x", paths=ntpath, windows=True) == accented  # another drive
    assert ocr_engine.paddle_safe_path("/Users/Phương/models", windows=False) == "/Users/Phương/models"
