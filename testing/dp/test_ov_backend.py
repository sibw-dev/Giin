# -*- coding: utf-8 -*-
"""Unit tests for pipeline/ov_backend.py device detection and Fail-Fast guards."""

import argparse
import sys
import types
import unittest
from unittest.mock import patch

from pipeline import ov_backend


class _FakeOvCore:
    def __init__(self, devices, names=None):
        self.available_devices = list(devices)
        self._names = dict(names or {})

    def get_property(self, dev, key):
        if key == "FULL_DEVICE_NAME":
            return self._names.get(dev, "")
        raise KeyError(key)


def _fake_ov_module(devices, names=None):
    mod = types.ModuleType("openvino")
    mod.Core = lambda: _FakeOvCore(devices, names)
    return mod


def _fake_ort_module(providers):
    mod = types.ModuleType("onnxruntime")
    mod.get_available_providers = lambda: list(providers)
    return mod


def _dummy_ns():
    return argparse.Namespace(
        rec_classes="dummy.yaml",
        det_weights="det.onnx",
        det_classes="det.yaml",
        det_score_threshold=0.2,
        det_conf_threshold=0.25,
        det_iou_threshold=0.2,
        det_overlap_threshold=0.9,
        rec_weights30="r30.onnx",
        rec_weights50="r50.onnx",
        rec_weights="r100.onnx",
    )


class TestOvBackend(unittest.TestCase):
    def test_is_openvino_npu_available(self):
        with patch.dict(sys.modules, {"openvino": _fake_ov_module(["CPU", "NPU"])}):
            self.assertTrue(ov_backend.is_openvino_npu_available())
        with patch.dict(sys.modules, {"openvino": _fake_ov_module(["CPU", "GPU.0"])}):
            self.assertFalse(ov_backend.is_openvino_npu_available())
        with patch.dict(sys.modules, {"openvino": None}):
            self.assertFalse(ov_backend.is_openvino_npu_available())

    def test_is_openvino_gpu_available(self):
        with patch.dict(
            sys.modules,
            {"openvino": _fake_ov_module(["CPU", "GPU.0"], {"GPU.0": "Intel(R) Graphics"})},
        ):
            self.assertTrue(ov_backend.is_openvino_gpu_available())
        with patch.dict(
            sys.modules,
            {"openvino": _fake_ov_module(["CPU", "GPU"], {"GPU": "NVIDIA GeForce GT 1030"})},
        ):
            self.assertFalse(ov_backend.is_openvino_gpu_available())
        with patch.dict(sys.modules, {"openvino": _fake_ov_module(["CPU"])}):
            self.assertFalse(ov_backend.is_openvino_gpu_available())

    def test_detect_dgpu_ort_provider_and_is_dgpu_available(self):
        with patch.dict(
            sys.modules,
            {"onnxruntime": _fake_ort_module(["CUDAExecutionProvider", "DmlExecutionProvider", "CPUExecutionProvider"])},
        ):
            self.assertEqual(ov_backend.detect_dgpu_ort_provider(), ("CUDAExecutionProvider", {"device_id": 0}))
            self.assertTrue(ov_backend.is_dgpu_available())

        with patch.dict(
            sys.modules,
            {
                "onnxruntime": _fake_ort_module(["DmlExecutionProvider", "CPUExecutionProvider"]),
                "openvino": _fake_ov_module(
                    ["CPU", "GPU.0", "GPU.1"],
                    {"GPU.0": "Intel(R) Graphics", "GPU.1": "NVIDIA GeForce GT 1030"},
                ),
            },
        ):
            self.assertEqual(ov_backend.detect_dgpu_ort_provider(), ("DmlExecutionProvider", {"device_id": 1}))
            self.assertTrue(ov_backend.is_dgpu_available())

        with patch.dict(
            sys.modules,
            {
                "onnxruntime": _fake_ort_module(["DmlExecutionProvider", "CPUExecutionProvider"]),
                "openvino": _fake_ov_module(["CPU", "GPU.0"], {"GPU.0": "Intel(R) Graphics"}),
            },
        ):
            self.assertIsNone(ov_backend.detect_dgpu_ort_provider())
            self.assertFalse(ov_backend.is_dgpu_available())

        with patch.dict(sys.modules, {"onnxruntime": None}):
            self.assertIsNone(ov_backend.detect_dgpu_ort_provider())
            self.assertFalse(ov_backend.is_dgpu_available())

    def test_build_hybrid_models_fail_fast_when_unavailable(self):
        with patch.object(ov_backend, "is_openvino_npu_available", return_value=False):
            with self.assertRaises(RuntimeError):
                ov_backend.build_hybrid_npu_models(_dummy_ns())
        with patch.object(ov_backend, "is_openvino_gpu_available", return_value=False):
            with self.assertRaises(RuntimeError):
                ov_backend.build_hybrid_gpu_models(_dummy_ns())


if __name__ == "__main__":
    unittest.main()
