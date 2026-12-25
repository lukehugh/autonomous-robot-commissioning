"""Trusted station-specific change validation and migration, outside the public endpoint."""


def penetrations(world):
    """Compare the deepest pre-existing contact for each pair across rebuilds."""
    result = {}
    for c in world.data.contact:
        if c.dist < -0.0005:
            names = [
                world.model.geom(i).name or world.model.body(world.model.geom_bodyid[i]).name
                for i in c.geom
            ]
            pair = tuple(sorted(names))
            result[pair] = min(result.get(pair, 0.0), float(c.dist))
    return result


class Maintenance:
    def __init__(self, task, seed, layout):
        self.task, self.seed, self.layout = task, seed, layout

    def prepare(self, old, request):
        seed = self.seed
        if request == {"restock": True}:
            seed += 1
            layout = self.layout
            joints = {
                old.model.joint(i).name
                for i in range(old.model.njnt)
                if old.model.joint(i).name.startswith("order_")
            }
        else:
            layout, joints = self.task.revise(self.layout, request)
        candidate = self.task.build(seed, layout)
        candidate.inherit(old, joints)
        before = penetrations(old)
        for pair, distance in penetrations(candidate).items():
            if distance < before.get(pair, 0.0) - 1e-6:
                raise ValueError("Proposed change intersects existing geometry")
        return candidate, layout
