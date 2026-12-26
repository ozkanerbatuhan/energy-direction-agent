from app.config import Settings


def test_settings_reads_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv("EPIAS_USERNAME", raising=False)
    monkeypatch.delenv("EPIAS_PASSWORD", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "EPIAS_USERNAME=file-user\nEPIAS_PASSWORD=file-password\n",
        encoding="utf-8",
    )

    settings = Settings(_env_file=str(env_file))

    assert settings.EPIAS_USERNAME == "file-user"
    assert settings.EPIAS_PASSWORD == "file-password"


def test_environment_takes_precedence_over_env_file(tmp_path, monkeypatch):
    monkeypatch.setenv("EPIAS_USERNAME", "env-user")
    env_file = tmp_path / ".env"
    env_file.write_text("EPIAS_USERNAME=file-user\n", encoding="utf-8")

    settings = Settings(_env_file=str(env_file))

    assert settings.EPIAS_USERNAME == "env-user"
