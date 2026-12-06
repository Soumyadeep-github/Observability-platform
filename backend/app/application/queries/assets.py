from ...domain.errors import NotFound


class ListAssets:
    def __init__(self, get_state):
        self.get_state = get_state

    def __call__(self, q, status):
        return [a for a in self.get_state()["assets"] if (status == "all" or a["health"] == status)
                and q.strip().lower() in (a["name"] + " " + a["namespace"] + " " + a["owner"]).lower()]


class GetAsset:
    def __init__(self, get_state):
        self.get_state = get_state

    def __call__(self, asset_id):
        asset = next((a for a in self.get_state()["assets"] if a["id"] == asset_id), None)
        if not asset:
            raise NotFound("Asset not found")
        return asset
