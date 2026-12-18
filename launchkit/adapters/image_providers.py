import base64
import os
import textwrap
from pathlib import Path
from time import time

from random import random

from netra import Netra
from PIL import Image, ImageDraw, ImageFont

from launchkit import runtime_flags
from launchkit.adapters.gpu_images import gpu_image, image_provider


class ImageProviderError(RuntimeError):
    pass


def generation(provider: str):
    """One picture's span, with the provider on it. Session 8's fault, when set for this provider, fails some of them:
    the error leaves the span (which records it) and goes on up to the turn's root span, so the trace counts as failed."""
    span = Netra.start_span("generate_image", attributes={"image.provider": provider})
    fault = runtime_flags.read().get("fault", {}).get("image", {})
    if fault.get("provider") == provider and random() < fault.get("fail_rate", 0):
        with span:
            raise ImageProviderError(f"provider {provider}: upstream 503")
    return span


def accent_colour(colours: dict) -> str:
    """Session 8's code fault (`launchkit fault code`): a bug that looks like a feature. Picking the brand's third colour
    as the accent assumes every brand has three; Ember has two, so its pictures fail whatever the provider. It runs only
    while the fault is on, so the rest of LaunchKit is unchanged."""
    return list(colours.values())[2]


class FakeImages:
    def __init__(self, out_dir: Path):
        self.out_dir = Path(out_dir)
        self.calls: list[tuple[str, dict]] = []

    def generate(self, prompt: str, colours: dict, reference: Path | None = None) -> Path:
        with generation(image_provider()):
            return self.draw(prompt, colours)

    def draw(self, prompt: str, colours: dict) -> Path:
        self.calls.append((prompt, colours))
        self.out_dir.mkdir(parents=True, exist_ok=True)
        width, height = 768, 1024
        shades = list(colours.values())
        if runtime_flags.read().get("fault", {}).get("code") == "accent_colour":
            accent_colour(colours)
        image = Image.new("RGB", (width, height), shades[0] if shades else "#2f3b45")
        draw = ImageDraw.Draw(image)
        ink = shades[-1] if len(shades) > 1 else "#f2f2f2"
        font = ImageFont.load_default(size=26)
        draw.text((40, 40), "FAKE PICTURE", fill=ink, font=ImageFont.load_default(size=40))
        y = 140
        for line in textwrap.wrap(prompt, 44):
            draw.text((40, y), line, fill=ink, font=font)
            y += 36
        path = self.out_dir / f"poster-{int(time() * 1000)}-{len(self.calls)}.png"
        image.save(path)
        return path


class RealImages:
    def __init__(self, settings, out_dir: Path):
        self.settings = settings
        self.out_dir = Path(out_dir)
        self.calls: list[tuple[str, dict]] = []

    def client(self):
        from openai import OpenAI

        if self.via_proxy():
            key, url = os.environ.get("LITELLM_API_KEY"), os.environ.get("LITELLM_BASE_URL")
            return OpenAI(api_key=key, base_url=url, timeout=self.settings.timeout, max_retries=1)
        return OpenAI(timeout=self.settings.timeout, max_retries=1)

    @staticmethod
    def via_proxy() -> bool:
        return bool(os.environ.get("LITELLM_API_KEY") and os.environ.get("LITELLM_BASE_URL"))

    def call(self, full_prompt: str, reference: Path | None = None):
        from openai import AuthenticationError

        client = self.client()
        tries = 3 if self.via_proxy() else 1
        for attempt in range(1, tries + 1):
            try:
                if reference:
                    with open(reference, "rb") as picture:
                        return client.images.edit(
                            model=self.settings.image_model, image=picture, prompt=full_prompt, size=self.settings.image_size, quality=self.settings.image_quality, n=1
                        )
                return client.images.generate(
                    model=self.settings.image_model, prompt=full_prompt, size=self.settings.image_size, quality=self.settings.image_quality, n=1
                )
            except AuthenticationError:
                if attempt == tries:
                    raise

    def generate(self, prompt: str, colours: dict, reference: Path | None = None) -> Path:
        provider = image_provider()
        with generation(provider):
            return self.draw(prompt, colours, reference, provider)

    def draw(self, prompt: str, colours: dict, reference: Path | None, provider: str) -> Path:
        self.calls.append((prompt, colours))
        self.out_dir.mkdir(parents=True, exist_ok=True)
        full_prompt = picture_prompt(prompt, colours)
        if provider == "gpu":
            data = gpu_image(full_prompt, self.settings.image_size, reference=str(reference) if reference else None)
        else:
            data = base64.b64decode(self.call(full_prompt, reference).data[0].b64_json)
        path = self.out_dir / f"poster-{int(time() * 1000)}.png"
        path.write_bytes(data)
        return path


def picture_prompt(prompt: str, colours: dict) -> str:
    """The full request to the image model. Brand colours go in as colours only: an image model reads a name like
    "sea glass" as the material and draws glass."""
    palette = ", ".join(f"{name.replace('_', ' ')} {value}" for name, value in colours.items())
    colour_line = f" Colour palette, as colours only, not materials or objects: {palette}." if palette else ""
    return f"{prompt}.{colour_line} The product is plain and unbranded, with a smooth blank surface and no label."


class FromPicture:
    """The same adapter, told to start from a picture the conversation already has, so the product and scene stay the same."""

    def __init__(self, images, reference: Path):
        self.images = images
        self.reference = reference
        self.calls = images.calls

    def generate(self, prompt: str, colours: dict) -> Path:
        return self.images.generate(prompt, colours, reference=self.reference)


def make_images(settings, out_dir: Path | None = None):
    """The picture maker, saving into out_dir: a conversation's outputs/ drawer, or data/outputs for a run with no conversation."""
    out_dir = out_dir if out_dir is not None else settings.data_dir / "outputs"
    has_key = (os.environ.get("LITELLM_API_KEY") and os.environ.get("LITELLM_BASE_URL")) or os.environ.get("OPENAI_API_KEY") or os.environ.get("IMAGESVC_URL")
    placeholder = settings.image_mode == "fake" or image_provider() == "placeholder"
    if placeholder or not has_key:
        return FakeImages(out_dir)
    return RealImages(settings, out_dir)
