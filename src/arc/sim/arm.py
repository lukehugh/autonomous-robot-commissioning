"""Joint drives and a damped Jacobian TCP controller for serial arms."""

import mujoco as mj
import numpy as np
from scipy.spatial.transform import Rotation

from .devices import Actuator, Rejected, number, vector


class Arm(Actuator):
    kind = "arm"

    def __init__(self, model, data, *, joints, drives, tcp, max_speed=2.0, max_linear=0.5):
        super().__init__(model, data)
        self.q = [model.joint(n).qposadr[0] for n in joints]
        self.v = [model.joint(n).dofadr[0] for n in joints]
        self.u = [model.actuator(n).id for n in drives]
        self.limits = np.array([model.joint(n).range for n in joints])
        self.site = model.site(tcp).id
        self.max_speed, self.max_linear = max_speed, max_linear
        self.scratch = mj.MjData(model)
        self.jac = np.empty((6, model.nv))
        self.mode = None
        self.hold()
        self.expose(
            self.get_joint_positions,
            self.get_joint_velocities,
            self.get_tcp_pose,
            self.move_joint,
            self.move_linear,
            self.servo_joint,
        )

    def get_info(self):
        return {
            **super().get_info(),
            "dof": len(self.q),
            "joint_limits": self.limits.tolist(),
            "max_speed": self.max_speed,
            "max_linear": self.max_linear,
        }

    def get_joint_positions(self):
        return self.data.qpos[self.q].tolist()

    def get_joint_velocities(self):
        return self.data.qvel[self.v].tolist()

    def _pose(self, data):
        return data.site_xpos[self.site], Rotation.from_matrix(
            data.site_xmat[self.site].reshape(3, 3)
        )

    def get_tcp_pose(self):
        p, rot = self._pose(self.data)
        return {"position": p.tolist(), "quaternion": rot.as_quat(scalar_first=True).tolist()}

    def _check_limits(self, q):
        if (q < self.limits[:, 0]).any() or (q > self.limits[:, 1]).any():
            raise Rejected("limit", "Target outside joint limits")

    def _joint_vector(self, target):
        q = vector(target, len(self.q), "target")
        self._check_limits(q)
        return q

    def move_joint(self, target, speed=1.0):
        self.available()
        q = self._joint_vector(target)
        speed = number(speed, 0.001, self.max_speed, "speed")
        self.mode = "joint"
        self.start = self.data.qpos[self.q]
        self.target = q
        return self.begin(1.5 * np.max(np.abs(q - self.start)) / speed)

    def servo_joint(self, target, duration=0.1):
        if self.mode != "servo":
            self.available()
        q = self._joint_vector(target)
        duration = number(duration, 0.01, 1.0, "duration")
        start = self.data.ctrl[self.u]
        if np.max(np.abs(q - start)) > duration * self.max_speed + 1e-8:
            raise Rejected("limit", "Servo move exceeds speed limit")
        self.finish("superseded", "Replaced by next servo command")
        self.mode = "servo"
        self.start, self.target = start, q
        return self.begin(duration)

    def move_linear(self, position, quaternion, speed=0.15):
        self.available()
        p = vector(position, 3, "position")
        q = vector(quaternion, 4, "quaternion")
        if np.max(np.abs(p)) > 100 or abs(np.linalg.norm(q) - 1) > 0.001:
            raise Rejected("invalid", "Expected a position within 100 m and a unit quaternion")
        speed = number(speed, 0.001, self.max_linear, "speed")
        start, self.rotation = self._pose(self.data)
        self.origin = start.copy()
        self.delta = p - self.origin
        end = Rotation.from_quat(q, scalar_first=True)
        self.rotvec = (end * self.rotation.inv()).as_rotvec()
        self.target = self.data.qpos[self.q]
        self.scratch.qpos[:] = self.data.qpos
        self.mode = "linear"
        return self.begin(
            1.5 * max(np.linalg.norm(self.delta) / speed, np.linalg.norm(self.rotvec) / 1.5)
        )

    def _solve(self, pos, rot):
        # The previous waypoint is a good seed at 500 Hz. Bounded work per control step.
        d = self.scratch
        q = self.target.copy()
        for _ in range(5):
            d.qpos[self.q] = q
            mj.mj_fwdPosition(self.model, d)
            p, r = self._pose(d)
            error = np.concatenate((pos - p, (rot * r.inv()).as_rotvec()))
            if np.max(np.abs(error)) < 2e-5:
                return q
            mj.mj_jacSite(self.model, d, self.jac[:3], self.jac[3:], self.site)
            jac = self.jac[:, self.v]
            dq = jac.T @ np.linalg.solve(jac @ jac.T + 1e-6 * np.eye(6), error)
            q += np.clip(dq, -0.05, 0.05)
            self._check_limits(q)
        raise Rejected("unreachable", "Cannot continue the requested TCP path")

    def hold(self):
        self.data.ctrl[self.u] = self.data.qpos[self.q]

    def update(self):
        d = self.data
        d.qfrc_applied[self.v] = d.qfrc_bias[self.v]
        if not self.motion:
            return
        elapsed = d.time - self.start_time
        t = min(1.0, elapsed / self.duration)
        s = t * t * (3 - 2 * t)
        if self.mode == "linear":
            try:
                point = self._solve(
                    self.origin + s * self.delta,
                    Rotation.from_rotvec(s * self.rotvec) * self.rotation,
                )
                self.target = point
            except Rejected as err:
                self.hold()
                self.finish(err.code, str(err))
                return
        else:
            alpha = t if self.mode == "servo" else s
            point = self.start + (self.target - self.start) * alpha
        # Also bound joint setpoint velocity along Cartesian paths.
        u = d.ctrl[self.u]
        step = self.max_speed * self.model.opt.timestep
        d.ctrl[self.u] = u + np.clip(point - u, -step, step)
        if t >= 1.0:
            if (
                np.max(np.abs(self.target - d.qpos[self.q])) < 0.0025
                and np.max(np.abs(d.qvel[self.v])) < 0.04
            ):
                self.finish()
            elif elapsed > self.duration + 1.5:
                self.hold()
                self.finish("tracking_error", "Joint target did not settle")
