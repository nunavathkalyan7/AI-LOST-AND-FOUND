import logging
import os
from functools import lru_cache

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def detector():
    from ultralytics import YOLO

    return YOLO(os.environ.get("YOLO_MODEL", "yolo11n.pt"), task="detect")


@lru_cache(maxsize=1)
def reader():
    from rapidocr import RapidOCR

    return RapidOCR()


@lru_cache(maxsize=1)
def clip_model():
    import open_clip
    model, _, preprocess = open_clip.create_model_and_transforms(
        "ViT-B-32", pretrained=os.getenv("CLIP_WEIGHTS", "openai"), device="cpu")
    return model.eval(), preprocess


def analyze(path):
    labels, lines, failures = {}, [], []
    try:
        result = detector().predict(str(path), device="cpu", conf=0.4, verbose=False)[0]
        for box in result.boxes:
            label = result.names[int(box.cls.item())]
            labels[label] = max(labels.get(label, 0), float(box.conf.item()))
    except Exception:
        logger.exception("YOLO analysis failed")
        failures.append("YOLO")

    try:
        result = reader()(str(path))
        lines = [
            line for line, score in zip(result.txts or (), result.scores or ())
            if score >= 0.65
        ]
    except Exception:
        logger.exception("OCR analysis failed")
        failures.append("OCR")

    embedding = []
    try:
        import torch
        from PIL import Image
        model, preprocess = clip_model()
        with Image.open(path) as image, torch.inference_mode():
            features = model.encode_image(preprocess(image.convert("RGB")).unsqueeze(0))
            embedding = torch.nn.functional.normalize(features.float()).flatten().tolist()
    except Exception:
        logger.exception("CLIP analysis failed")
        failures.append("CLIP")

    return labels, lines, embedding, failures
