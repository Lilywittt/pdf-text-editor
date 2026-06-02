from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    host: str = Field(default="127.0.0.1", alias="PDF_TEXT_EDITOR_HOST")
    port: int = Field(default=8768, alias="PDF_TEXT_EDITOR_PORT")

    workspace_dir: Path = Field(default_factory=Path.cwd, alias="WORKSPACE_DIR")
    original_dir: Path | None = Field(default=None, alias="PDF_ORIGINAL_DIR")
    working_dir: Path | None = Field(default=None, alias="PDF_WORKING_DIR")
    final_dir: Path | None = Field(default=None, alias="PDF_FINAL_DIR")
    tmp_dir: Path | None = Field(default=None, alias="TMP_DIR")

    @property
    def pdf_original_dir(self) -> Path:
        return self.original_dir or self.workspace_dir / "documents" / "original"

    @property
    def pdf_working_dir(self) -> Path:
        return self.working_dir or self.workspace_dir / "outputs" / "working"

    @property
    def pdf_final_dir(self) -> Path:
        return self.final_dir or self.workspace_dir / "outputs" / "final"

    @property
    def runtime_tmp_dir(self) -> Path:
        return self.tmp_dir or self.workspace_dir / "tmp"

    def ensure_dirs(self) -> None:
        for path in (
            self.pdf_original_dir,
            self.pdf_working_dir,
            self.pdf_final_dir,
            self.runtime_tmp_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
