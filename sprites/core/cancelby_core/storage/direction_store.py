"""Owner money-direction overrides (Money Out / Money In / No Cost) keyed by item id; they outlive recomputes."""

from ..pricing.direction import VALUES


class DirectionStore:
    """Rows in `direction_overrides`: at most one per item; absent means auto-detection applies."""

    def __init__(self, db, clock):
        self.db = db
        self.clock = clock

    def all(self):
        """{item_id: direction} for every stored override."""
        rows = self.db.query("SELECT item_id, direction FROM direction_overrides")
        return {r["item_id"]: r["direction"] for r in rows if r["direction"] in VALUES}

    def get(self, item_id):
        """The override for one item, or None."""
        return self.all().get(item_id)

    def put(self, item_id, direction):
        """Store (or replace) an owner override; only the three known values are accepted."""
        if direction not in VALUES:
            raise ValueError("unknown direction")
        self.db.execute(
            "INSERT INTO direction_overrides(item_id, direction, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(item_id) DO UPDATE SET direction=excluded.direction, updated_at=excluded.updated_at",
            (item_id, direction, self.clock.stamp()))

    def clear(self, item_id):
        """Drop an override so auto-detection applies again."""
        self.db.execute("DELETE FROM direction_overrides WHERE item_id=?", (item_id,))
