"""CPU checkpoint residency only. Model forward methods are untouched."""
import os
from threading import Lock
import torch


class MappedNetwork:
    def __init__(self, factory, path, serial=None):
        self.path = path
        self.lock = Lock()
        self.serial = (
            os.getenv("SEQUENTIAL_MODELS", "0") == "1"
            if serial is None
            else serial
        )
        with torch.device("meta"):
            self.module = factory()
        self.module.eval().requires_grad_(False)
        self._map()  # Strict state validation before accepting traffic.
        if self.serial:
            self.module.to("meta")

    def _map(self):
        state = torch.load(self.path, map_location="cpu", weights_only=True, mmap=True)
        self.module.load_state_dict(state, strict=True, assign=True)

    @torch.inference_mode()
    def __call__(self, inputs):
        with self.lock:
            if not self.serial:
                return self.module(inputs)
            try:
                self._map()
                return self.module(inputs)
            finally:
                self.module.to("meta")

