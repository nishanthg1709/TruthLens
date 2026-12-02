"""Temporal continuity, frame-to-frame visual differences, and scene change detection."""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

from app.models.schemas import TemporalAnalysis, TemporalTransition, VideoFrameAnalysis

logger = logging.getLogger(__name__)

SCENE_CUT_MAD_THRESHOLD = 24.0
SCENE_CUT_MSE_THRESHOLD = 1200.0
ELEVATED_MAD_THRESHOLD = 12.0
FROZEN_MAD_THRESHOLD = 0.6


def analyze_temporal_continuity(
    frames: list[VideoFrameAnalysis],
    arrays: list[np.ndarray],
) -> TemporalAnalysis:
    """Analyze temporal consistency, scene transitions, and frozen frame intervals."""
    if len(frames) < 2 or len(arrays) < 2:
        return TemporalAnalysis(
            total_transitions_evaluated=0,
            scene_cuts_detected=0,
            frozen_intervals_detected=0,
            average_frame_delta=0.0,
            max_frame_delta=0.0,
            max_frame_delta_timestamp=None,
            transitions=[],
            summary="Insufficient frames extracted to evaluate temporal continuity.",
        )

    transitions: list[TemporalTransition] = []
    scene_cuts = 0
    frozen_intervals = 0
    mads: list[float] = []
    max_mad = 0.0
    max_mad_ts: str | None = None

    for i in range(len(frames) - 1):
        f_a = frames[i]
        f_b = frames[i + 1]
        arr_a = arrays[i]
        arr_b = arrays[i + 1]

        # Ensure matching shapes
        if arr_a.shape != arr_b.shape:
            continue

        abs_diff = np.abs(arr_a - arr_b)
        # Normalized mean absolute difference (0.0 to 100.0%)
        mad = float(np.mean(abs_diff) / 255.0 * 100.0)
        mse = float(np.mean((arr_a - arr_b) ** 2))
        lum_delta = abs(f_b.mean_luminance - f_a.mean_luminance)
        time_delta = round(f_b.timestamp_seconds - f_a.timestamp_seconds, 3)

        mads.append(mad)
        if mad > max_mad:
            max_mad = mad
            max_mad_ts = f"{f_a.timestamp_formatted} -> {f_b.timestamp_formatted}"

        is_frozen = mad < FROZEN_MAD_THRESHOLD and time_delta > 0.05
        is_scene = mad >= SCENE_CUT_MAD_THRESHOLD or mse >= SCENE_CUT_MSE_THRESHOLD

        if is_frozen:
            frozen_intervals += 1
            t_type = "FROZEN"
            desc = (
                f"Minimal visual variation between {f_a.timestamp_formatted} and {f_b.timestamp_formatted} "
                f"(MAD: {mad:.2f}%). Potential static scene or frozen video segment."
            )
        elif is_scene:
            scene_cuts += 1
            t_type = "SCENE_CUT"
            desc = (
                f"Abrupt visual change detected between {f_a.timestamp_formatted} and {f_b.timestamp_formatted} "
                f"(MAD: {mad:.1f}%, MSE: {mse:.0f}). Typical of a scene cut or edit boundary."
            )
        elif mad >= ELEVATED_MAD_THRESHOLD:
            t_type = "ELEVATED_CHANGE"
            desc = (
                f"Elevated visual delta between {f_a.timestamp_formatted} and {f_b.timestamp_formatted} "
                f"(MAD: {mad:.1f}%). Consistent with camera movement or high scene motion."
            )
        else:
            t_type = "CONTINUOUS"
            desc = (
                f"Continuous visual progression between {f_a.timestamp_formatted} and {f_b.timestamp_formatted} "
                f"(MAD: {mad:.1f}%). Smooth motion profile."
            )

        transitions.append(
            TemporalTransition(
                from_frame_index=f_a.frame_index,
                to_frame_index=f_b.frame_index,
                from_timestamp=f_a.timestamp_formatted,
                to_timestamp=f_b.timestamp_formatted,
                time_delta_seconds=time_delta,
                mean_absolute_difference=round(mad, 2),
                mean_squared_error=round(mse, 2),
                luminance_delta=round(lum_delta, 2),
                is_scene_transition=is_scene,
                is_frozen_frame=is_frozen,
                transition_type=t_type,
                description=desc,
            )
        )

    avg_mad = float(np.mean(mads)) if mads else 0.0

    summary_parts = [
        f"Evaluated {len(transitions)} temporal transition(s) across sampled frames.",
        f"Average frame-to-frame delta: {avg_mad:.1f}%.",
    ]
    if scene_cuts > 0:
        summary_parts.append(f"Identified {scene_cuts} abrupt scene cut(s).")
    if frozen_intervals > 0:
        summary_parts.append(f"Identified {frozen_intervals} static or frozen frame interval(s).")
    if scene_cuts == 0 and frozen_intervals == 0:
        summary_parts.append("Visual transitions remained within continuous motion bounds.")

    return TemporalAnalysis(
        total_transitions_evaluated=len(transitions),
        scene_cuts_detected=scene_cuts,
        frozen_intervals_detected=frozen_intervals,
        average_frame_delta=round(avg_mad, 2),
        max_frame_delta=round(max_mad, 2),
        max_frame_delta_timestamp=max_mad_ts,
        transitions=transitions,
        summary=" ".join(summary_parts),
    )
