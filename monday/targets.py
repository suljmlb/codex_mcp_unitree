"""Shared OpenCV color tests. These cannot determine brand, depth or contact."""


def mask(hsv, color):
    import cv2
    import numpy as np

    if color == "red":
        # Red wraps around hue zero. Bridge small gaps in the white lettering.
        mask = cv2.bitwise_or(
            cv2.inRange(hsv, (0, 117, 70), (8, 255, 255)),
            cv2.inRange(hsv, (171, 117, 70), (179, 255, 255)),
        )
        k = max(3, 2 * round(hsv.shape[1] / 320) + 1)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    elif color == "green":
        mask = cv2.inRange(hsv, (39, 84, 54), (86, 255, 255))
    elif color == "blue":
        mask = cv2.inRange(hsv, (96, 102, 65), (135, 255, 255))
    else:
        raise ValueError("Unknown target color")
    return mask


def regions(hsv, color, minimum):
    import cv2

    raw = cv2.connectedComponentsWithStats(mask(hsv, color))[2][1:]
    return sorted(
        [(int(n), int(x), int(y), int(w), int(h)) for x, y, w, h, n in raw if n >= minimum],
        reverse=True,
    )
