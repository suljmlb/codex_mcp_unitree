"""Recover a tabletop can from one head JPEG and the measured green A4 rectangle.

Coordinates are forward, left and up in metres from the midpoint of the two
ankle roll joints projected onto the floor. The printed page is the scale.
No scene, depth, wrist, simulator or robot-control API is used here.
"""

import math

import cv2
import numpy as np
from targets import mask
from vision import check


def layout(forward, left, table, diameter=66, height=122):
    """Physical inputs, in mm. The A4 sheet's long edges run left to right."""
    for value, lo, hi, label in (
        (forward, 325, 395, "paper centre forward distance"),
        (left, -65, 0, "paper centre lateral offset"),
        (table, 720, 815, "table height"),
        (diameter, 64, 67, "can diameter"),
        (height, 112, 125, "can height"),
    ):
        check(lo <= value <= hi, f"Use {lo} to {hi} mm for {label}")
    return dict(
        page=[forward / 1000, left / 1000],
        z=table / 1000,
        radius=diameter / 2000,
        height=height / 1000,
    )


def transform(points, matrix):
    arr = np.array(points, np.float64).reshape(-1, 1, 2)
    return cv2.perspectiveTransform(arr, matrix).reshape(-1, 2)


def component(hsv, color, low, high):
    h, w = hsv.shape[:2]
    binary = mask(hsv, color)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    regions = sorted(contours, key=cv2.contourArea, reverse=True)
    check(regions, "Cannot see " + color)
    main = regions[0]
    area = cv2.contourArea(main)
    check(low * h * w < area < high * h * w, "Unexpected size for " + color)
    check(
        len(regions) == 1 or cv2.contourArea(regions[1]) < 0.15 * area,
        "Competing " + color + " objects",
    )
    x, y, a, b = cv2.boundingRect(main)
    check(x > 3 and y > 3 and x + a < w - 3 and y + b < h - 3, "Target cut off")
    return main[:, 0].astype(np.float64), binary


def quad(contour, green):
    outline = cv2.convexHull(contour.astype(np.float32))
    approximation = cv2.approxPolyDP(outline, 0.014 * cv2.arcLength(outline, True), True)
    check(len(approximation) == 4, "Need four clear green corners")
    by_y = sorted(approximation[:, 0], key=lambda p: p[1])
    p = sorted(by_y[:2], key=lambda p: p[0]) + sorted(by_y[2:], key=lambda p: -p[0])
    # Fit many pixels per edge. A corner-only homography amplifies JPEG jitter
    # when extrapolating onto the can just outside the left edge.
    lines = []
    for a, b in zip(p, p[1:] + p[:1]):
        edge = b - a
        length = np.linalg.norm(edge)
        check(length >= 62, "Move to a higher resolution or improve the view")
        axis = edge / length
        normal = np.array([-axis[1], axis[0]])
        delta = contour - a
        along = np.einsum("ij,j->i", delta, axis)
        picked = (
            delta[
                (abs(np.einsum("ij,j->i", delta, normal)) < 4)
                & (along > 0.07 * length)
                & (along < 0.93 * length)
            ]
            + a
        )
        check(len(picked) > 0.55 * length, "Page edge obscured")
        vx, vy, x, y = cv2.fitLine(picked.astype(np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        lines.append([-vy, vx, vy * x - vx * y])
    result = []
    for i, line in enumerate(lines):
        v = np.cross(lines[i - 1], line)
        check(abs(v[2]) > 0.72, "Extreme page perspective")
        result.append(v[:2] / v[2])
    corners = np.array(result, np.float32)
    check(np.max(np.linalg.norm(corners - p, axis=1)) < 6, "Unreliable page edges")
    inside = np.zeros_like(green)
    cv2.fillConvexPoly(inside, np.rint(corners).astype(np.int32), 255)
    inside = cv2.erode(inside, np.ones((5, 5), np.uint8))
    check(np.mean(green[inside > 0] > 0) > 0.985, "Paper occupied or obscured")
    return corners


def registration(image, bench, camera):
    """Return transforms and a consistency test against the nominal camera mount."""
    h, w = image.shape[:2]
    check(w >= 600 and h >= 340, "Use at least a 640 x 360 unmirrored color stream")
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    green, pixels = component(hsv, "green", 0.04, 0.34)
    corners = quad(green, pixels)
    world = np.array(bench["page"]) + np.array(
        [[0.097, 0.1405], [0.097, -0.1405], [-0.097, -0.1405], [-0.097, 0.1405]]
    )
    H = cv2.getPerspectiveTransform(corners, world.astype(np.float32))
    inverse = np.linalg.inv(H)
    origin, rotation = camera
    rays = (np.column_stack([world, np.full(4, bench["z"])]) - origin) @ rotation
    check(np.min(rays[:, 2]) > 0.25, "Page behind camera")
    ideal = rays[:, :2] / rays[:, 2:]
    real = corners - np.array([w / 2, h / 2])
    f = float(np.sum(real * ideal) / np.sum(ideal**2))
    pixel_err = float(np.max(np.linalg.norm(real - f * ideal, axis=1)))
    check(
        0.5 * w < f < 1.35 * w and pixel_err < 0.055 * w,
        "Page pose disagrees with feet or head camera. Check measurements, mounting and crop.",
    )
    return hsv, H, inverse, corners, pixel_err


def locate(image, bench, camera):
    hsv, H, inv, corners, pixel_err = registration(image, bench, camera)
    red, _ = component(hsv, "red", 0.003, 0.10)
    check(
        np.max(red[:, 0]) + 3 < np.min(corners[:, 0]), "Can must be separate and left of the page"
    )
    origin = np.asarray(camera[0])
    cam_height = origin[2] - bench["z"]
    check(0.35 < cam_height < 0.55, "Check camera mount and table height")
    # Project the visible red silhouette onto the paper plane. The two
    # tangents to a vertical cylinder give its azimuth. Only the nearest
    # red rim is close to table height. The box centre would overshoot it.
    rays = transform(red, H) - origin[:2]
    check(np.min(rays[:, 0]) > 0.12, "Invalid can geometry")
    angle = np.arctan2(rays[:, 1], rays[:, 0])
    lo, hi = np.percentile(angle, [1, 99])
    axis = (lo + hi) / 2
    radius = bench["radius"]
    nearest = float(np.percentile(np.linalg.norm(rays, axis=1), 1))
    distance = nearest * (1 - 0.004 / cam_height) + radius
    center = origin[:2] + distance * np.array([np.cos(axis), np.sin(axis)])
    est_radius = distance * math.sin((hi - lo) / 2)
    check(abs(est_radius - radius) < 0.005, "Can width or silhouette disagrees with setup")
    far = float(np.percentile(np.linalg.norm(rays, axis=1), 98))
    approx_height = cam_height * (1 - math.sqrt(distance**2 - radius**2) / far)
    check(abs(approx_height - bench["height"]) < 0.036, "Can height, tilt or visibility is wrong")
    check(center[1] - radius > bench["page"][1] + 0.1485 + 0.006, "Can too close to paper")
    check(
        0.309 <= center[0] <= 0.375 and 0.138 <= center[1] <= 0.215,
        "Can outside the left-hand pickup region",
    )
    # Project the cylinder's mid-height back to the JPEG for reviewing
    # the agent's chosen point. No raw agent coordinate becomes an arm target.
    middle = origin[:2] + (center - origin[:2]) / (1 - 0.5 * bench["height"] / cam_height)
    targets = transform([middle, bench["page"]], inv)
    wh = np.array(image.shape[1::-1])
    return dict(
        pick=center.tolist(),
        corners=corners.tolist(),
        pixel_error=pixel_err,
        radius_estimate=float(est_radius),
        height_estimate=float(approx_height),
        image_points=np.rint(1000 * targets / wh).astype(int).tolist(),
    )


def confirm(current, planned):
    check(
        np.linalg.norm(np.subtract(current["pick"], planned["pick"])) < 0.003,
        "Can moved relative to paper. Recheck the marked pickup spot",
    )
    check(
        np.max(np.linalg.norm(np.subtract(current["corners"], planned["corners"]), axis=1)) < 10,
        "Page or camera moved. Recheck registration",
    )


def select(image, bench, scene, can, paper):
    """Verify Codex's two image points and resolve a reachable landing region."""
    h, w = image.shape[:2]
    points = np.asarray([can, paper], dtype=float)
    check(
        points.shape == (2, 2) and np.all((points >= 0) & (points <= 1000)),
        "Expected two image points",
    )
    check(
        np.linalg.norm(points[0] - scene["image_points"][0]) < 65,
        "Codex selected a different object",
    )
    corners = np.array(scene["corners"], np.float32)
    world = np.array(bench["page"]) + np.array(
        [[0.097, 0.1405], [0.097, -0.1405], [-0.097, -0.1405], [-0.097, 0.1405]]
    )
    H = cv2.getPerspectiveTransform(corners, world.astype(np.float32))
    site = transform([points[1] * [w, h] / 1000], H)[0]
    offset = site - bench["page"]
    check(
        abs(offset[0]) <= 0.045 and -0.035 <= offset[1] <= 0.095,
        "Select a point well inside the green sheet",
    )
    return site.tolist()
