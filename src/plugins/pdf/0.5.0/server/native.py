"""Read isolated PDF snapshots with the same PDFium and OCR engines as Ash."""

import hashlib
import json
import os
import subprocess
import tempfile
import threading
from contextlib import contextmanager, ExitStack
from pathlib import Path

from structure import Invalid

_current = threading.local()
_MAX_IMAGE = 16 * 1024 * 1024


def check():
    if getattr(_current, "job", None) and _current.job.cancelled.is_set():
        raise Invalid("PDF operation cancelled.")


class Job:
    """Cancel only the helper processes owned by this request."""

    def __init__(self):
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        self.helpers = set()

    def __enter__(self):
        _current.job = self
        return self

    def __exit__(self, *exc):
        _current.job = None

    def cancel(self):
        self.cancelled.set()
        with self.lock:
            for helper in self.helpers:
                if helper.poll() is None:
                    helper.kill()


@contextmanager
def _helper(command):
    check()
    job = getattr(_current, "job", None) or Job()
    with subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        with job.lock:
            job.helpers.add(process)
        try:
            check()
            yield process
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            check()
            raise Invalid(
                "The local PDF helper did not return a complete result."
            ) from error
        finally:
            with job.lock:
                job.helpers.discard(process)
            if process.poll() is None:
                process.kill()
            process.wait()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def citation(sha, page, bounds=None):
    value = f"#page={page}&sha256={sha}"
    if bounds:
        x, y, w, h = (bounds[k] for k in ("x", "y", "width", "height"))
        left, top, right, bottom = [
            max(0, min(1_000_000, round(n * 1_000_000))) for n in (x, y, x + w, y + h)
        ]
        if left < right and top < bottom:
            value += f"&rect={left},{top},{right},{bottom}"
    return value


def _runtime(key):
    value = os.environ.get(key, "")
    if not value or not Path(value).is_absolute():
        raise Invalid("Update Ash and enable both managed PDF runtimes.")
    return value


def _exchange(process, chunks, limit, label):
    """Both private protocols have a bounded response line and a per-page deadline."""
    check()
    timeout = threading.Timer(30, process.kill)
    timeout.start()
    try:
        for chunk in chunks:
            process.stdin.write(chunk)
        process.stdin.flush()
        raw = process.stdout.readline(limit + 1)
        check()
        if len(raw) > limit:
            raise Invalid(f"The {label} response exceeds the page limit.")
        if not raw.endswith(b"\n"):
            raise Invalid(f"The {label} helper stopped or timed out on a page.")
        return json.loads(raw)
    except (OSError, ValueError) as error:
        check()
        raise Invalid(f"Could not read a page from {label}.") from error
    finally:
        timeout.cancel()


class Snapshot:
    """Keep one PDFium handle per immutable snapshot and reuse one image slot."""

    def __init__(self, data, sha):
        self.data = data
        self.sha = sha
        self.stack = ExitStack()

    def __enter__(self):
        try:
            base = Path(
                self.stack.enter_context(
                    tempfile.TemporaryDirectory(prefix="ash-pdf-read-")
                )
            )
            self.path = base / "source.pdf"
            self.path.write_bytes(self.data)
            self.image = base / "page.png"
            self.worker = self.stack.enter_context(
                _helper([_runtime("ASH_FILE_RUNTIME"), "--pdf-worker-protocol=2"])
            )
            return self
        except BaseException:
            self.stack.close()
            raise

    def __exit__(self, *exc):
        self.stack.close()

    def request(self, kind, payload):
        request = dict(
            source=str(self.path), source_sha256=self.sha, operation={kind: payload}
        )
        reply = _exchange(
            self.worker,
            (json.dumps(request).encode(), b"\n"),
            16 * 1024 * 1024,
            "PDFium",
        )
        result = reply.get("Ok", {}).get(kind)
        if not result or result.get("sha256") != self.sha:
            raise Invalid("PDFium could not verify this PDF snapshot.")
        return result

    def page(self, number, dimension=0, *, geometry=False):
        self.image.unlink(missing_ok=True)
        data = self.request(
            "Page",
            dict(
                image=str(self.image),
                modified=None,
                page=number,
                dimension=dimension or 256,
                area="PageImage" if dimension and not geometry else "Page",
                output="Image" if dimension else "Text",
                edit=None,
            ),
        )
        if data["page"] != number:
            raise Invalid("PDFium returned an unexpected page.")
        if dimension:
            if (
                not 0 < data["imageSize"] <= _MAX_IMAGE
                or self.image.stat().st_size != data["imageSize"]
            ):
                raise Invalid("Unexpected PDF page image size.")
            png = self.image.read_bytes()
            if digest(png) != data["imageSha256"]:
                raise Invalid("The rendered page changed.")
            data["png"] = png
        return data


class Recognizer(ExitStack):
    """Reuse one language model within an export. Recycle the WASM heap periodically."""

    def __init__(self, language):
        super().__init__()
        self.language = language
        self.remaining = 0

    def page(self, raster):
        if not self.remaining:
            self.close()
            runtime = _runtime("ASH_FILE_COMPANION_RUNTIME")
            entry = _runtime("ASH_FILE_COMPANION_ENTRY")
            self.process = self.enter_context(
                _helper(
                    [
                        runtime,
                        "--no-global-search-paths",
                        entry,
                        "--recognize",
                        self.language,
                    ]
                )
            )
            self.remaining = 20
        self.remaining -= 1
        png = raster["png"]
        result = _exchange(
            self.process, (len(png).to_bytes(4, "big"), png), 2 * 1024 * 1024, "OCR"
        )
        if result["text_truncated"] or result["words_truncated"]:
            raise Invalid(
                "A page exceeds the OCR text or word limit. No copy was produced."
            )
        return result
