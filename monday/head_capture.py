"""Camera side of the one-way pipe. Also runs via python3 - on the G1 development PC."""

import struct
import sys
import time
from pathlib import Path

HEADER = struct.Struct("!QI")  # wall time ns at capture, JPEG byte count
MAX_BYTES = 3_000_000


def video_device(device):
    import cv2

    cap = cv2.VideoCapture(int(device), cv2.CAP_V4L2)
    try:
        if not cap.isOpened():
            raise RuntimeError(
                "Cannot open /dev/video" + device + ". Check permissions and use the RGB device."
            )
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        while True:
            ok, image = cap.read()
            if not ok:
                raise RuntimeError("Cannot read video device")
            yield time.time_ns(), image
    finally:
        cap.release()


def realsense():
    import numpy as np
    import pyrealsense2 as rs

    devices = list(rs.context().query_devices())
    heads = [d for d in devices if "D435" in d.get_info(rs.camera_info.name)]
    if len(heads) != 1:
        raise RuntimeError(
            "Expected one D435-family device. Select the known head RGB device with --device N."
        )
    cfg = rs.config()
    cfg.enable_device(heads[0].get_info(rs.camera_info.serial_number))
    cfg.enable_stream(rs.stream.color, 640, 480, rs.format.bgr8, 30)
    pipe = rs.pipeline()
    pipe.start(cfg)
    try:
        while True:
            color = pipe.wait_for_frames(2500).get_color_frame()
            if color:
                yield time.time_ns(), np.asanyarray(color.get_data())
    finally:
        pipe.stop()


def choose_device():
    """Prefer the D435 color module. Never guess by opening a laptop webcam."""
    paths = Path("/sys/class/video4linux").glob("video*/name")
    matches = []
    for path in paths:
        name = path.read_text().strip().lower()
        if "d435" in name and ("rgb" in name or "color" in name):
            if (path.parent / "index").read_text().strip() == "0":
                matches.append(path.parent.name[5:])
    if len(matches) == 1:
        return matches[0]
    return "rs"


def send(device, output):
    import cv2

    if device == "auto":
        device = choose_device()
    if device == "rs":
        frames = realsense()
    elif str(device).isdigit():
        frames = video_device(str(device))
    else:
        raise ValueError("Use auto, rs or a numeric RGB device")
    last = 0
    try:
        for stamp, image in frames:
            if time.monotonic() - last < 0.09:
                continue
            last = time.monotonic()
            if image.ndim != 3 or image.shape[2] != 3 or image.dtype.name != "uint8":
                raise RuntimeError("Expected a color image")
            if image.shape[1] > 960:
                image = cv2.resize(image, (960, round(960 * image.shape[0] / image.shape[1])))
            ok, jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 88])
            if not ok or jpeg.size > MAX_BYTES:
                raise RuntimeError("Cannot encode RGB")
            output.write(HEADER.pack(stamp, jpeg.size))
            output.write(jpeg.tobytes())
            output.flush()
    finally:
        frames.close()


if __name__ == "__main__":
    try:
        send(sys.argv[1], sys.stdout.buffer)
    except BrokenPipeError:
        pass
    except ImportError as error:
        sys.exit(
            "Camera PC is missing "
            + str(error)
            + ". Use its OpenCV environment, an explicit RGB --device N, ROS or TeleImager."
        )
