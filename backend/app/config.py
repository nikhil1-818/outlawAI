"""Runtime configuration loaded from environment variables."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """Application settings shared across backend services."""

    database_path: str = os.getenv("DATABASE_PATH", "/data/control_room.db")
    api_host: str = os.getenv("API_HOST", "0.0.0.0")
    api_port: int = int(os.getenv("API_PORT", "8000"))
    processor_host: str = os.getenv("PROCESSOR_HOST", "0.0.0.0")
    processor_port: int = int(os.getenv("PROCESSOR_PORT", "8001"))
    processor_url: str = os.getenv("PROCESSOR_URL", "http://location-processor:8001")

    gps_interval_seconds: float = float(os.getenv("GPS_INTERVAL_SECONDS", "1.0"))
    normal_process_interval_seconds: float = float(os.getenv("NORMAL_PROCESS_INTERVAL_SECONDS", "0.04"))
    slow_process_delay_seconds: float = float(os.getenv("SLOW_PROCESS_DELAY_SECONDS", "1.25"))
    stale_threshold_seconds: float = float(os.getenv("STALE_THRESHOLD_SECONDS", "6.0"))
    processor_heartbeat_timeout_seconds: float = float(
        os.getenv("PROCESSOR_HEARTBEAT_TIMEOUT_SECONDS", "5.0")
    )
    route_cycle_seconds: float = float(os.getenv("ROUTE_CYCLE_SECONDS", "120.0"))

    demo_control_token: str = os.getenv("DEMO_CONTROL_TOKEN", "").strip()
    cors_origins: str = os.getenv("CORS_ORIGINS", "*")


settings = Settings()
