"""One context per worker. The physics loop only hands off the newest exposure."""

import threading
import time
from queue import Empty, Full, Queue

import mujoco as mj
import numpy as np

from .record import CADENCE, camera_configs, restore


class Renderer:
    def __init__(self, model):
        self.model = model
        w, h = model.vis.global_.offwidth, model.vis.global_.offheight
        self.gl = mj.GLContext(w, h)
        self.gl.make_current()
        self.context = mj.MjrContext(model, mj.mjtFontScale.mjFONTSCALE_100)
        mj.mjr_setBuffer(mj.mjtFramebuffer.mjFB_OFFSCREEN, self.context)
        self.context.readDepthMap = mj.mjtDepthMap.mjDEPTH_ZEROFAR
        self.scene = mj.MjvScene(model, maxgeom=max(1000, model.ngeom * 2))
        self.options = mj.MjvOption()
        self.cam = mj.MjvCamera()
        self.cam.type = mj.mjtCamera.mjCAMERA_FIXED
        extent = model.stat.extent
        self.near = model.vis.map.znear * extent
        self.far = model.vis.map.zfar * extent

    def frame(self, data, *, camera, width, height, fps=CADENCE):
        self.cam.fixedcamid = self.model.camera(camera).id
        mj.mjv_updateScene(
            self.model, data, self.options, None, self.cam, mj.mjtCatBit.mjCAT_ALL, self.scene
        )
        rect = mj.MjrRect(0, 0, width, height)
        rgb = np.empty((height, width, 3), dtype=np.uint8)
        depth = np.empty((height, width), dtype="<f4")
        mj.mjr_render(rect, self.scene, self.context)
        mj.mjr_readPixels(rgb, depth, rect, self.context)
        # Reverse-Z projection. Depth is the optical-axis distance in metres.
        depth *= 1 / self.near - 1 / self.far
        depth += 1 / self.far
        np.reciprocal(depth, out=depth)
        return rgb[::-1], depth[::-1]

    def close(self):
        self.context.free()
        self.gl.free()


class CameraWorker:
    """Pixels are computed from a private MjData. No GL calls on the physics thread."""

    def __init__(self, world):
        self.model = world.model
        self.revision = world.revision
        self.configs = camera_configs(world)
        self.queue = Queue(maxsize=1)
        self.lock = threading.Lock()
        self.frames = {}
        self.lags = []
        self.skipped = 0
        self.error = None
        self.stopping = threading.Event()
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self.run, name="cameras", daemon=True)

    def start(self):
        self.thread.start()
        if not self.ready.wait(20) or self.error:
            self.close()
            raise RuntimeError("Could not initialise rendering") from self.error

    def push(self, sequence, state):
        item = (sequence, state, time.monotonic())
        try:
            self.queue.put_nowait(item)
        except Full:
            try:
                self.queue.get_nowait()
                self.skipped += 1
            except Empty:
                pass
            self.queue.put_nowait(item)

    def run(self):
        renderer = None
        try:
            data = mj.MjData(self.model)
            renderer = Renderer(self.model)
            self.ready.set()
            while not self.stopping.is_set():
                try:
                    sequence, state, submitted = self.queue.get(timeout=0.1)
                except Empty:
                    continue
                restore(self.model, data, state)
                batch = {}
                for name, config in self.configs.items():
                    rgb, depth = renderer.frame(data, **config)
                    batch[name] = {
                        "width": rgb.shape[1],
                        "height": rgb.shape[0],
                        "rgb": rgb.tobytes(),
                        "depth": depth.tobytes(),
                        "sequence": sequence,
                        "timestamp": data.time,
                        "revision": self.revision,
                    }
                with self.lock:
                    self.frames = batch
                    self.lags.append(time.monotonic() - submitted)
        except Exception as err:
            self.error = err
            self.ready.set()
        finally:
            if renderer is not None:
                renderer.close()

    def publish(self, world):
        if self.error:
            raise RuntimeError("Camera worker failed") from self.error
        with self.lock:
            for name, frame in self.frames.items():
                world.devices[name].frame = frame

    def timings(self):
        with self.lock:
            lags, self.lags = self.lags, []
        skipped, self.skipped = self.skipped, 0
        return lags, skipped

    def close(self):
        self.stopping.set()
        self.thread.join(timeout=5)
