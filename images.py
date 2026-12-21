"""Product image storage: full-size PNG plus a small WebP thumbnail, with cleanup of unused files."""
import re
import uuid
import warnings
from pathlib import Path

from flask import current_app, url_for
from PIL import Image, UnidentifiedImageError
from sqlalchemy import func, select

from models import Product, db

Image.MAX_IMAGE_PIXELS = 16_000_000
THUMB_WIDTH = 480
UPLOAD_NAME = re.compile(r"^uploads/[0-9a-f]{32}\.png$")


def uploads_folder():
    return Path(current_app.static_folder) / "uploads"


def thumb_relative(image_path):
    """Relative static path of the thumbnail for an uploaded image, or None for bundled artwork."""
    if not UPLOAD_NAME.match(image_path or ""):
        return None
    return f"uploads/thumbs/{Path(image_path).stem}.webp"


def save_image(file):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(file.stream) as image:
                if image.format not in {"JPEG", "PNG", "WEBP"}:
                    raise ValueError("圖片內容格式不受支援。")
                image.load()
                image.thumbnail((2000, 2000))
                image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("圖片無效、損毀或尺寸過大。") from exc
    name = uuid.uuid4().hex
    folder = uploads_folder()
    (folder / "thumbs").mkdir(parents=True, exist_ok=True)
    image.save(folder / f"{name}.png", "PNG", optimize=True)
    thumb = image.copy()
    thumb.thumbnail((THUMB_WIDTH, THUMB_WIDTH))
    thumb.save(folder / "thumbs" / f"{name}.webp", "WEBP", quality=82)
    return f"uploads/{name}.png"


def delete_image_if_unused(image_path):
    """Remove an uploaded image (and its thumbnail) when no product references it any more."""
    if not UPLOAD_NAME.match(image_path or ""):
        return False
    if db.session.scalar(select(func.count(Product.id)).where(Product.image_path == image_path)):
        return False
    static = Path(current_app.static_folder)
    for relative in (image_path, thumb_relative(image_path)):
        (static / relative).unlink(missing_ok=True)
    return True


def prune_orphans():
    """Delete uploaded files that no product references. Returns the number of removed images."""
    folder = uploads_folder()
    if not folder.is_dir():
        return 0
    used = set(db.session.scalars(select(Product.image_path)).all())
    removed = 0
    for path in folder.glob("*.png"):
        relative = f"uploads/{path.name}"
        if UPLOAD_NAME.match(relative) and relative not in used:
            path.unlink(missing_ok=True)
            (folder / "thumbs" / f"{path.stem}.webp").unlink(missing_ok=True)
            removed += 1
    thumbs = folder / "thumbs"
    if thumbs.is_dir():
        for path in thumbs.glob("*.webp"):
            if f"uploads/{path.stem}.png" not in used:
                path.unlink(missing_ok=True)
    return removed


def image_url(product, thumb=False):
    relative = product.image_path
    if thumb:
        candidate = thumb_relative(relative)
        if candidate and (Path(current_app.static_folder) / candidate).is_file():
            relative = candidate
    return url_for("static", filename=relative)


def register_image_helpers(app):
    # A Jinja global (not a context processor) so imported macros can use it too.
    app.jinja_env.globals["image_url"] = image_url
