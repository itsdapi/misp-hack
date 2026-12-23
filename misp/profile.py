"""Device / firmware profile constants for MISP Studio (MDZ-39-DB, JL701N v4).

This module holds model-level facts and the current editing policy only. It
never names node instances: which parameters belong to which node is derived
from descriptors, physical-block aliasing and graph membership.
"""
from __future__ import annotations

PROFILE_ID = "mdz-39-db.stock-v4"
MODEL_NAME = "Xiaomi Sound Party (MDZ-39-DB)"

# Media pipeline UUID and its parameter-group indices (see docs/stream-format.md).
MEDIA_PIPELINE_UUID = 0x1408
MODE_IDS = ("standard", "bass")
MODE_INDEX_TO_ID = {index: mode_id for index, mode_id in enumerate(MODE_IDS)}

# Policy: which config kinds are exposed for editing right now. Nodes in the
# Media pipeline whose physical parameter block matches one of these kinds get
# editable config references; everything else stays read-only in the graph.
ENABLED_EDIT_KINDS = ("eq", "vbass")

# Physical parameter-block codecs matched by descriptor facts, never by name.
PHYSICAL_CODECS = (
    {
        "kind": "eq",
        "codecId": "jl701n.eq200.v1",
        "descType": 1,
        "moduleUuid": 0x737B,
        "size": 200,
        "configIndex": 0,
    },
    {
        "kind": "vbass",
        "codecId": "jl701n.vbass48.v1",
        "descType": 3,
        "moduleUuid": 0xB0D5,
        "size": 48,
        "configIndex": 0,
    },
)
