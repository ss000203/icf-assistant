"""Private, single-model inference service. Only the page image enters this process."""

import logging
from contextlib import asynccontextmanager
from threading import Lock

import cv2
import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from paddleocr import PaddleOCRVL

from model_cache import streaming_loader

lock = Lock()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app):
    with streaming_loader():
        app.state.model = PaddleOCRVL(
            pipeline_version="v1.5",
            device="cpu",
            cpu_threads=4,
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
        )
    yield


app = FastAPI(lifespan=lifespan)


@app.get("/health")
def health():
    return {"model": "PaddleOCR-VL-1.5", "device": "cpu"}


def predict(raw):
    image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise HTTPException(400, "Invalid image")
    with lock:
        try:
            page = next(iter(app.state.model.predict(image)))
            blocks = page.json["res"]["parsing_res_list"]
            return {
                "blocks": [
                    {
                        key: b[key]
                        for key in ("block_label", "block_content", "block_bbox")
                    }
                    for b in blocks
                ]
            }
        except Exception as exc:
            logger.error("PaddleOCR-VL inference failed (%s)", type(exc).__name__)
            raise HTTPException(503, "Inference failed") from None


@app.post("/recognize")
async def recognize(request: Request):
    return await run_in_threadpool(predict, await request.body())
