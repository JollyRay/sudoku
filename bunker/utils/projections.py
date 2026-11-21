"""Personal snapshots that never include another player's hidden values."""

from copy import deepcopy

from bunker.utils.enums import CharacterAttributeType
from bunker.utils.exceptions import RoomError
from bunker.utils.types import RoomState


def project_room(room: RoomState, viewer_id: str) -> dict:
    """Expose public cells and only the viewer's full private character."""
    viewer = room["players"].get(viewer_id)
    if viewer is None:
        raise RoomError("FORBIDDEN", "Вы не участник этой комнаты.")
    players = list(room["players"].values())
    return {
        "revision": room["revision"],
        "payload": {
            "room_id": room["room_id"],
            "instance_id": room["instance_id"],
            "round_id": room["round_id"],
            "host_player_id": room["host_player_id"],
            "attribute_types": [
                {"value": kind.value, "label": kind.label}
                for kind in CharacterAttributeType.generated_types()
            ],
            "ability_type": {
                "value": CharacterAttributeType.ABILITY.value,
                "label": CharacterAttributeType.ABILITY.label,
            },
            "scenario": (
                {"name": room["scenario"]["name"], "text": room["scenario"]["text"]}
                if room["scenario"] is not None
                else None
            ),
            "players": [
                {
                    "id": player["id"],
                    "nick": player["nick"],
                    "is_online": bool(player["connections"]),
                    "is_eliminated": player["is_eliminated"],
                }
                for player in players
            ],
            "board": [
                {
                    "player_id": player["id"],
                    "abilities": [
                        {"value": cell["value"] if cell["is_revealed"] else None, "is_revealed": cell["is_revealed"]}
                        for cell in player["abilities"]
                    ],
                    "attributes": {
                        kind: {
                            "value": cell["value"] if cell["is_revealed"] else None,
                            "is_revealed": cell["is_revealed"],
                        }
                        for kind, cell in player["attributes"].items()
                    },
                }
                for player in players
            ],
            "self": {
                "player_id": viewer_id,
                "is_host": room["host_player_id"] == viewer_id,
                "attributes": deepcopy(viewer["attributes"]),
                "abilities": deepcopy(viewer["abilities"]),
            },
        },
    }
