"""Shared product identity and navigation copy."""

PRODUCT_NAME = "HealthReach AI"
BRAND_NAME = "HealthReach"
TAGLINE = "Bring healthcare closer to everyone."

WORKSPACE_NAVIGATION_GROUPS = (
    (
        "WORKSPACE",
        (
            ("Overview", "space_dashboard", True),
            ("Health Map", "map", False),
        ),
    ),
    (
        "PLANNING",
        (
            ("Health Burden", "monitor_heart", False),
            ("Health Priority", "analytics", False),
            ("AI Assistant", "smart_toy", False),
            ("Accessibility", "route", False),
            ("Priority Areas", "location_searching", False),
            ("Resource Planning", "inventory_2", False),
            ("Scenarios", "tune", False),
        ),
    ),
    (
        "DATA",
        (
            ("Data Explorer", "database", False),
            ("Reports", "description", False),
        ),
    ),
    ("", (("Settings", "settings", False),)),
)
