import io

import pytest
from PIL import Image

from app.vision import VisualBuffer


def jpeg(color):
    buffer = io.BytesIO()
    Image.new("RGB", (640, 480), color).save(buffer, format="JPEG")
    return buffer.getvalue()


def test_repeats_filtered_changes_retained_refresh_bounded():
    vision = VisualBuffer()
    assert vision.consider(jpeg("red"), 0).reason == "initial"
    assert vision.consider(jpeg("red"), 1) is None
    assert vision.consider(jpeg("red"), 2) is None
    assert vision.consider(jpeg("blue"), 2.5).reason == "scene change"
    assert vision.consider(jpeg("green"), 2.6) is None
    assert vision.consider(jpeg("blue"), 5.5).reason == "refresh"
    assert vision.latest.color == "blue"
    assert vision.stats()["retained_frames"] == 1


def test_color_only_change_is_detected():
    vision = VisualBuffer()
    vision.consider(jpeg((200, 0, 0)), 0)
    assert vision.consider(jpeg((0, 100, 0)), 1) is not None


def test_untrusted_image_limits():
    vision = VisualBuffer()
    with pytest.raises(ValueError):
        vision.consider(bytes(150001))
    with pytest.raises(OSError):
        vision.consider(b"not a JPEG")


def test_rate_limited_change_is_reconsidered_later():
    vision = VisualBuffer()
    vision.consider(jpeg("red"), 0)
    assert vision.consider(jpeg("blue"), .1) is None
    assert vision.consider(jpeg("blue"), 1).color == "blue"
