"""Turning text into vectors, so passages can be found by meaning.

Copied from The Disease Division (github.com/OGobidike/disease-division, src/disease_division/
embed.py at f928442), with its settings unchanged, so both projects turn a text into the same
vector. The model is BAAI/bge-small-en-v1.5, run by FastEmbed on ONNX Runtime (no PyTorch). It
lives in the same cache folder both projects use, so a machine that already has it downloads
nothing.

Five things are added. The model is never downloaded on its own: `topdeck search model --yes`
downloads it, after saying its size, and every other command reads only what is already cached.
FastEmbed and numpy are loaded only when the model is used, so every other command runs without
the search extra installed. The model reads 16 texts at a time, not FastEmbed's 256, which is
quicker on a processor and gives the same vectors.

Every file FastEmbed reads for the model is pinned by its SHA-256, as the card files are: its
weights, and the small files that say how a text is cut into the pieces it reads. A damaged file,
or another version of one, would give other vectors, so it is refused before anything is embedded.

And Ctrl+C is held back while FastEmbed is imported: one of its compiled parts, stopped halfway,
would call itself broken.
"""

from __future__ import annotations

import hashlib
import os
import signal
import threading
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    import numpy as np

MODEL = "BAAI/bge-small-en-v1.5"
DIMENSIONS = 384
# BGE was trained to see short questions with this prefix when searching longer passages.
QUESTION_PREFIX = "Represent this sentence for searching relevant passages: "
# FastEmbed's own figure for the download, in its model list.
DOWNLOAD_MB = 67
READ_AT_ONCE = 16  # texts the model reads together; it changes the time, never a vector
# The files FastEmbed reads for this model, inside its cache folder: the weights, and what cuts a
# text into tokens. None of them has changed on Hugging Face since the weights were last changed,
# on 2024-01-15.
MODEL_FILE = "model_optimized.onnx"
MODEL_SHA256 = "51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431"
OTHER_FILES = {
    "config.json": "13582bcf2effc85b7bf3d3f5532e686bc1c9ce86bb009d10f0ec33cbe92299dd",
    "special_tokens_map.json": "5d5b662e421ea9fac075174bb0688ee0d9431699900b90662acd44b2a350503a",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "tokenizer_config.json": "0b29c7bfc889e53b36d9dd3e686dd4300f6525110eaa98c76a5dafceb2029f53",
}
# The folder Hugging Face's library keeps this model in, inside the cache. Older versions of
# FastEmbed wrote it in small letters.
KEPT_IN = "models--Qdrant--bge-small-en-v1.5-onnx-Q"


class Embedder(Protocol):
    model: str

    def passages(self, texts: Iterable[str]) -> list[np.ndarray]: ...

    def question(self, text: str) -> np.ndarray: ...


class ModelNotReady(Exception):
    """The model can't be loaded here. The message says why and what to do."""


class SearchNotInstalled(ModelNotReady):
    """FastEmbed, from the search extra, isn't installed."""


class ModelNotCached(ModelNotReady):
    """The model isn't in the cache, and nothing may download it without --yes."""


class ModelRefused(ModelNotReady):
    """The cache holds a model that can't be used: not the pinned file, or one that won't load."""


def cache_dir() -> str:
    # Set to nothing isn't set: it would name whichever folder a command is run from.
    return os.environ.get("FASTEMBED_CACHE_PATH") or str(Path.home() / ".cache" / "fastembed")


def _first_line(error: BaseException) -> str:
    return (str(error).strip().splitlines() or [type(error).__name__])[0]


def _open_whole(folder: Path) -> None:
    """Open everything in a folder, or raise the PermissionError of the first part this user may
    not open. A link that leads nowhere is left for whoever looks for what it named."""

    def refuse(error: OSError) -> None:
        raise error

    for inside, folders, names in os.walk(folder, onerror=refuse):
        folders.sort()
        for name in sorted(names):
            try:
                Path(inside, name).open("rb").close()
            except FileNotFoundError:
                continue


@contextmanager
def ctrl_c_held_back(say: Callable[[], None] | None = None) -> Iterator[list[bool]]:
    """Let this block end before Ctrl+C is heard. What it gives holds something once Ctrl+C was
    pressed, and whoever uses it says what that means; `say` is called at the first press. Nothing
    changes where Ctrl+C wouldn't stop the block: off Python's main thread, or in a command that
    was started to ignore it."""
    pressed: list[bool] = []
    before = signal.getsignal(signal.SIGINT)
    if threading.current_thread() is not threading.main_thread() or not callable(before):
        yield pressed
        return

    def press(*_) -> None:
        pressed.append(True)
        if say and len(pressed) == 1:
            say()

    signal.signal(signal.SIGINT, press)
    try:
        yield pressed
    finally:
        signal.signal(signal.SIGINT, before)


def fingerprint(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for piece in iter(lambda: file.read(1 << 20), b""):
            digest.update(piece)
    return digest.hexdigest()


class FastEmbedder:
    """The real model. Loaded on first use, because loading it takes a second or two.

    With `download=False` (the default) it reads only the cache, and raises ModelNotCached
    when the model isn't there."""

    model = MODEL

    def __init__(self, download: bool = False) -> None:
        self._engine = None
        self._download = download

    def _load(self):
        if self._engine is None:
            try:
                with ctrl_c_held_back() as pressed:
                    from fastembed import TextEmbedding
                    from loguru import logger
                if pressed:
                    raise KeyboardInterrupt
            except ImportError as error:
                # Only these two missing means the extra is. Anything else is an installed
                # FastEmbed that can't start, such as one whose ONNX Runtime lacks a system library.
                if isinstance(error, ModuleNotFoundError) and error.name in ("fastembed", "loguru"):
                    raise SearchNotInstalled(
                        "The search needs FastEmbed, from the search extra. "
                        "Install every extra with: uv sync --locked --all-extras"
                    ) from error
                raise ModelNotReady(
                    f"FastEmbed is installed, but it can't be loaded: {_first_line(error)}"
                ) from error

            if not self._download:
                # A cache-only load that misses logs two errors before it raises. The
                # message below says what to do instead, so those two stay quiet, and only
                # those: a download that fails must be able to say why.
                logger.disable("fastembed")
            try:
                # Lazy: the file is found, or downloaded, and then checked before it is loaded.
                engine = TextEmbedding(
                    self.model,
                    cache_dir=cache_dir(),
                    local_files_only=not self._download,
                    lazy_load=True,
                )
            except OSError as error:
                # A download that fails can raise one of these too, and says why by itself.
                if self._download:
                    raise
                raise self._closed(error) from error
            except ValueError as error:
                if self._download:
                    raise
                try:
                    damaged = self._whole_once()
                except OSError as closed:
                    raise self._closed(closed) from closed
                if damaged:
                    raise ModelRefused(
                        self._refusal(damaged, "a file of it is missing or damaged")
                    ) from error
                raise ModelNotCached(
                    f"The embedding model isn't in {cache_dir()}. "
                    "See its size and download it with: topdeck search model --yes"
                ) from error
            finally:
                logger.enable("fastembed")
            path = self._file(engine)
            for name, pinned in {**OTHER_FILES, MODEL_FILE: MODEL_SHA256}.items():
                self._check(path.with_name(name), pinned)
            try:
                engine.model.load_onnx_model()
            except Exception as error:
                # Every file is the pinned one, so it is this machine, such as too little memory,
                # and each library that takes part raises errors of its own.
                raise ModelNotReady(
                    f"The embedding model in {path.parent} is whole, but it can't be loaded: "
                    f"{_first_line(error)}"
                ) from error
            self._engine = engine
        return self._engine

    @classmethod
    def _check(cls, path: Path, pinned: str) -> None:
        """Refuse a file of the model that isn't the pinned one, or that can't be read."""
        try:
            digest = fingerprint(path)
        except FileNotFoundError as error:
            raise ModelRefused(cls._refusal(path, f"its {path.name} is missing")) from error
        except PermissionError as error:
            raise cls._closed(error) from error
        except OSError as error:
            why = f"its {path.name} can't be read ({error.strerror or _first_line(error)})"
            raise ModelRefused(cls._refusal(path, why)) from error
        if digest != pinned:
            why = f"its {path.name} has the SHA-256 {digest}, not the pinned {pinned}"
            raise ModelRefused(
                cls._refusal(path, why) + " If a fresh copy differs too, the model has changed "
                "on Hugging Face since it was pinned."
            )

    @staticmethod
    def _closed(error: OSError) -> ModelNotReady:
        """What to say of a folder, or of a file in it, that this user may not open: another's
        copy may be whole, so it is never one to delete."""
        what = f" ({error.filename})" if error.filename else ""
        return ModelNotReady(
            f"The folder for the embedding model, {cache_dir()}, can't be used: "
            f"{error.strerror or _first_line(error)}{what}. "
            "FASTEMBED_CACHE_PATH can name another."
        )

    @staticmethod
    def _whole_once() -> Path | None:
        """A file of this model that is in the cache although FastEmbed can't use the copy: the
        weights, or the list FastEmbed writes when a download has ended well. A download that was
        cut off leaves neither, and carries on where it stopped when it is asked for again. A
        folder or a file on the way that this user may not open raises, as a copy that can't be
        looked at is neither missing nor damaged."""
        try:
            names = sorted(os.listdir(cache_dir()))
        except FileNotFoundError:
            return None
        for name in names:
            if name.lower() == KEPT_IN.lower():
                folder = Path(cache_dir(), name)
                _open_whole(folder)
                for path in [
                    *folder.glob(f"snapshots/*/{MODEL_FILE}"),
                    folder / "files_metadata.json",
                ]:
                    if path.is_file():
                        return path
        return None

    @staticmethod
    def _file(engine) -> Path:
        return Path(engine.model._model_dir) / MODEL_FILE

    @staticmethod
    def _refusal(path: Path, why: str) -> str:
        # The folder to delete is the model's own, never the cache around it, which other
        # projects share. FastEmbed keeps a model in <cache>/models--<name>/snapshots/<version>/,
        # and its list of the files beside `snapshots`, or all of it in a folder of its own
        # straight inside the cache.
        folder = path.parent
        if folder.parent.parent.name.startswith("models--"):
            folder = folder.parent.parent
        return (
            f"The embedding model in {folder} can't be used: {why}. Delete that folder, "
            "then run topdeck search model --yes to download it again."
        )

    def file(self) -> Path:
        """The model file FastEmbed loaded: the one whose fingerprint a build records."""
        return self._file(self._load())

    def _embed(self, texts: list[str]) -> list[np.ndarray]:
        import numpy as np

        engine = self._load()
        try:
            vectors = list(engine.embed(texts, batch_size=READ_AT_ONCE))
        except Exception as error:
            # As when it won't load: this machine, such as too little memory for a long text.
            raise ModelNotReady(
                f"The embedding model stopped while it was reading: {_first_line(error)}"
            ) from error
        return [np.asarray(vector, dtype=np.float32) for vector in vectors]

    def passages(self, texts: Iterable[str]) -> list[np.ndarray]:
        return self._embed(list(texts))

    def question(self, text: str) -> np.ndarray:
        (vector,) = self._embed([QUESTION_PREFIX + text])
        return vector
