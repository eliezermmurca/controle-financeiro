"""Filesystem locations. The project root holds the user's private input files."""

from dataclasses import dataclass
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = APP_DIR.parent


@dataclass(frozen=True)
class Paths:
    db: Path
    backups: Path
    master_sheet: Path
    rules_csv: Path
    seed_assets: Path | None = None


def default_paths() -> Paths:
    data = APP_DIR / "data"
    return Paths(
        db=data / "financas.db",
        backups=data / "backups",
        master_sheet=PROJECT_ROOT / "PlanilhaMestre.xlsx",
        rules_csv=PROJECT_ROOT / "sistema" / "regras_categorizacao.csv",
        seed_assets=data / "seed_ativos.csv",
    )
